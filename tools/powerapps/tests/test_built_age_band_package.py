"""Tests for the BuiltAgeBand solution package builder/verifier (offline)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from xml.etree import ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from tools.powerapps import built_age_band_package as pkg  # noqa: E402


def _rewrite(src: Path, dst: Path, edit) -> None:
    with zipfile.ZipFile(src) as zi, zipfile.ZipFile(dst, "w") as zo:
        for n in zi.namelist():
            zo.writestr(n, edit(n, zi.read(n)))


class PackageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)
        cls.zip = pkg.build(cls.dir / "p.zip")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def codes(self, edit):
        d = self.dir / "m.zip"
        _rewrite(self.zip, d, edit)
        return {x["code"] for x in pkg.verify_package(d)}

    def test_fresh_build_passes(self):
        self.assertEqual(pkg.verify_package(self.zip), [])

    def test_current_canonical_package_is_the_only_deployable_filename(self):
        with tempfile.TemporaryDirectory() as directory:
            current = pkg.build(Path(directory) / pkg.ZIP_PATH.name)
            self.assertEqual(pkg.verify_deployment(current), [])
            old_name = Path(directory) / "NojimaBuiltAgeBandRemediation_1_0_0_1.zip"
            old_name.write_bytes(current.read_bytes())
            self.assertIn("DEPLOY_FILENAME", {v["code"] for v in pkg.verify_deployment(old_name)})

    def test_retained_historical_archives_are_rejected_without_modification(self):
        for version in ("1_0_0_1", "1_0_0_2"):
            old = ROOT / "dist" / "flows" / f"NojimaBuiltAgeBandRemediation_{version}.zip"
            before = old.read_bytes()
            codes = {v["code"] for v in pkg.verify_deployment(old)}
            self.assertIn("DEPLOY_FILENAME", codes)
            self.assertIn("SOL_VERSION", codes)
            self.assertEqual(old.read_bytes(), before)

    def test_renaming_old_archive_to_current_name_does_not_allow_deployment(self):
        with tempfile.TemporaryDirectory() as directory:
            renamed = Path(directory) / pkg.ZIP_PATH.name
            renamed.write_bytes((ROOT / "dist/flows/NojimaBuiltAgeBandRemediation_1_0_0_2.zip").read_bytes())
            self.assertIn("SOL_VERSION", {v["code"] for v in pkg.verify_deployment(renamed)})

    def test_same_version_with_different_source_parts_cannot_deploy(self):
        with tempfile.TemporaryDirectory() as directory:
            altered = Path(directory) / pkg.ZIP_PATH.name
            _rewrite(self.zip, altered, lambda n, b: b.replace(b'"templateName": null', b'"templateName": "unreviewed"') if n.startswith("Workflows/") else b)
            self.assertEqual(pkg.verify_package(altered), [])
            self.assertEqual({v["code"] for v in pkg.verify_deployment(altered)}, {"DEPLOY_SOURCE_MISMATCH"})

    def test_build_is_deterministic(self):
        b = pkg.build(self.dir / "q.zip")
        self.assertEqual(hashlib.sha256(b.read_bytes()).hexdigest(), hashlib.sha256(self.zip.read_bytes()).hexdigest())

    def test_committed_artifact_passes_and_matches_sources(self):
        self.assertEqual(pkg.verify_package(pkg.ZIP_PATH), [])
        with zipfile.ZipFile(pkg.ZIP_PATH) as z:
            self.assertEqual({n: z.read(n) for n in z.namelist()}, pkg.build_files())

    def test_flows_off_unmanaged_two_workflows_and_version(self):
        with zipfile.ZipFile(self.zip) as z:
            c = z.read("customizations.xml").decode()
            s = z.read("solution.xml").decode()
        self.assertEqual(c.count("<StateCode>0</StateCode>"), 2)
        self.assertNotIn("<StateCode>1</StateCode>", c)
        self.assertIn("<Managed>0</Managed>", s)
        self.assertIn(f"<Version>{pkg.VERSION}</Version>", s)

    def test_mutation_enabled_state(self):
        self.assertIn("WF_NOT_OFF", self.codes(lambda n, b: b.replace(b"<StateCode>0</StateCode>", b"<StateCode>1</StateCode>") if n == "customizations.xml" else b))

    def test_mutation_managed(self):
        self.assertIn("SOL_MANAGED", self.codes(lambda n, b: b.replace(b"<Managed>0", b"<Managed>1") if n == "solution.xml" else b))

    def test_mutation_version_mismatch_rejected(self):
        self.assertIn("SOL_VERSION", self.codes(lambda n, b: b.replace(f"<Version>{pkg.VERSION}</Version>".encode(), b"<Version>1.0.0.0</Version>") if n == "solution.xml" else b))

    def test_mutation_other_site(self):
        self.assertIn("WF_SITE_BINDING", self.codes(lambda n, b: b.replace(pkg.SANDBOX_SITE.encode(), b"https://nojimak.sharepoint.com/sites/nojima-crm") if n.startswith("Workflows/") else b))

    def test_mutation_other_list(self):
        self.assertIn("WF_LIST_BINDING", self.codes(lambda n, b: b.replace(pkg.PROPERTIES_LIST_GUID.encode(), b"00000000-0000-0000-0000-000000000000") if n.startswith("Workflows/") else b))

    def test_mutation_dryrun_default(self):
        def e(n, b):
            if not n.startswith("Workflows/"):
                return b
            d = json.loads(b)
            d["properties"]["definition"]["parameters"]["dryRun"]["defaultValue"] = False
            return json.dumps(d, ensure_ascii=False).encode()
        self.assertIn("WF_DRYRUN_DEFAULT", self.codes(e))

    def test_mutation_embedded_connection_id(self):
        self.assertIn("WF_EMBEDDED_CONNECTION_ID", self.codes(lambda n, b: b.replace(b'"templateName": null', b'"templateName": "da13587112b84606911abfd361a96fe4"') if n.startswith("Workflows/") else b))

    def test_mutation_missing_workflow_file(self):
        d = self.dir / "n.zip"
        with zipfile.ZipFile(self.zip) as zi, zipfile.ZipFile(d, "w") as zo:
            for n in zi.namelist():
                if not n.startswith("Workflows/"):
                    zo.writestr(n, zi.read(n))
        self.assertTrue({x["code"] for x in pkg.verify_package(d)} & {"WF_JSON_MISSING", "WF_FILE_MISSING"})

    def test_mutation_ssot_choice_removed(self):
        self.assertIn("REUSED_FLOW09_FORBIDDEN_TOKEN", self.codes(lambda n, b: b.replace("1年点検".encode(), "築5年未満".encode()) if "flow09" in n or "09_" in n else b))

    def test_lists_json_not_touched_by_builder(self):
        before = (ROOT / "provisioning" / "schema" / "lists.json").read_bytes()
        pkg.build(self.dir / "r.zip")
        self.assertEqual(before, (ROOT / "provisioning" / "schema" / "lists.json").read_bytes())

    def test_all_part_uris_are_ascii_opc_valid_and_display_names_preserved(self):
        with zipfile.ZipFile(self.zip) as z:
            names = set(z.namelist())
            for zi in z.infolist():
                if zi.filename == "[Content_Types].xml":
                    continue
                self.assertEqual(zi.flag_bits & 0x800, 0, f"UTF-8 filename flag set on {zi.filename}")
                self.assertIsNone(pkg.validate_opc_part_uri("/" + zi.filename))
            cust = ET.fromstring(z.read("customizations.xml"))
            wf_nodes = cust.findall(".//Workflows/Workflow")
            self.assertEqual(len(wf_nodes), 2)
            display_names = {w.get("Name") for w in wf_nodes}
            self.assertIn("CRM自動連携_09_物件築年帯自動振り分け（安全版）", display_names)
            self.assertIn("CRM自動連携_10_物件築年帯年次更新（差分限定・安全版）", display_names)
            for w in wf_nodes:
                jf = w.findtext("JsonFileName") or ""
                self.assertTrue(jf.startswith("/Workflows/"))
                self.assertIsNone(pkg.validate_opc_part_uri(jf))
                self.assertIn(jf.lstrip("/"), names)
                loc = w.find("./LocalizedNames/LocalizedName")
                self.assertIsNotNone(loc)
                self.assertEqual(loc.get("description"), w.get("Name"))

    def test_validate_opc_part_uri_rejects_invalid_uris(self):
        bad_uris = [
            "",
            "Workflows/flow09.json",
            "/Workflows/",
            "/Workflows//flow09.json",
            "/Workflows/../flow09.json",
            "/Workflows/flow09./a.json",
            "/Workflows\\flow09.json",
            "/Workflows/flow 09.json",
            "/Workflows/flow%2009.json",
            "/Workflows/flow#09.json",
            "/Workflows/CRM自動連携_09_物件築年帯自動振り分け（安全版）-A7C1D2E3-0901-4B5A-9C11-6F0A5D3E0901.json",
        ]
        for uri in bad_uris:
            self.assertIsNotNone(pkg.validate_opc_part_uri(uri), f"expected invalid OPC URI: {uri!r}")

    def test_mutation_non_ascii_workflow_uri_rejected(self):
        old_rel = pkg._wf_file(*pkg.FLOWS[0])
        bad_rel = f"Workflows/CRM自動連携_09_物件築年帯自動振り分け（安全版）-{pkg.FLOWS[0][1]}.json"
        d = self.dir / "non_ascii.zip"
        with zipfile.ZipFile(self.zip) as zi, zipfile.ZipFile(d, "w") as zo:
            for n in zi.namelist():
                data = zi.read(n)
                if n == old_rel:
                    zo.writestr(bad_rel, data)
                elif n == "customizations.xml":
                    zo.writestr(n, data.decode("utf-8").replace(f"/{old_rel}", f"/{bad_rel}").encode("utf-8"))
                else:
                    zo.writestr(n, data)
        codes = {x["code"] for x in pkg.verify_package(d)}
        self.assertIn("PKG_OPC_URI_INVALID", codes)
        self.assertIn("WF_JSON_URI_INVALID", codes)

    def test_mutation_swapped_workflow_json_uri_rejected(self):
        rel0 = "/" + pkg._wf_file(*pkg.FLOWS[0])
        rel1 = "/" + pkg._wf_file(*pkg.FLOWS[1])
        def swap(n, b):
            if n != "customizations.xml":
                return b
            s = b.decode("utf-8")
            s = s.replace(rel0, "__TMP_REL__").replace(rel1, rel0).replace("__TMP_REL__", rel1)
            return s.encode("utf-8")
        self.assertIn("WF_JSON_URI_MISMATCH", self.codes(swap))

    def test_mutation_missing_content_type_rejected(self):
        codes = self.codes(
            lambda n, b: b.replace(b'<Default Extension="json" ContentType="application/octet-stream" />', b"")
            if n == "[Content_Types].xml"
            else b
        )
        self.assertIn("PKG_OPC_CONTENT_TYPE_MISSING", codes)

    def test_mutation_case_insensitive_duplicate_entry_rejected(self):
        first_rel = pkg._wf_file(*pkg.FLOWS[0])
        d = self.dir / "dup_ci.zip"
        with zipfile.ZipFile(self.zip) as zi, zipfile.ZipFile(d, "w") as zo:
            for n in zi.namelist():
                zo.writestr(n, zi.read(n))
            zo.writestr(first_rel.lower(), zi.read(first_rel))
        self.assertIn("PKG_OPC_DUPLICATE_PART", {x["code"] for x in pkg.verify_package(d)})


if __name__ == "__main__":
    unittest.main()
