"""Offline tests for the Flow07/Flow08 in-place update solution packager."""
from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from tools.powerapps import auto_linkage_package as pkg  # noqa: E402

GUID07 = "c99aca1e-6d61-56d0-88e2-9f4821f41839"
GUID08 = "2600939b-4909-5543-92c8-24a07723eae5"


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

    def codes(self, edit, mode="default", deploy=False):
        d = self.dir / "m.zip"
        _rewrite(self.zip, d, edit)
        fn = pkg.verify_deployment if deploy else pkg.verify_package
        return {x["code"] for x in fn(d, mode)}

    def wf07(self):
        return "Workflows/" + next(n for n in zipfile.ZipFile(self.zip).namelist() if "flow07" in n)[len("Workflows/"):]

    def test_clean_package_passes_both_verifiers(self):
        self.assertEqual(pkg.verify_package(self.zip), [])
        self.assertEqual(pkg.verify_deployment(self.zip), [])

    def test_opc_part_uris_have_no_leading_slash_and_are_ascii(self):
        names = zipfile.ZipFile(self.zip).namelist()
        self.assertEqual(len(names), 5)
        for n in names:
            self.assertFalse(n.startswith("/"), n)
            self.assertTrue(n.isascii(), n)
            self.assertIsNone(pkg.validate_opc_part_uri("/" + n) if n != "[Content_Types].xml" else None)
        self.assertIn("[Content_Types].xml", names)

    def test_json_file_name_has_leading_slash_and_matches_part(self):
        z = zipfile.ZipFile(self.zip)
        cust = ET.fromstring(z.read("customizations.xml"))
        for w in cust.findall(".//Workflows/Workflow"):
            jf = w.findtext("JsonFileName")
            self.assertTrue(jf.startswith("/Workflows/"))
            self.assertIn(jf[1:], z.namelist())

    def test_solution_identity_matches_existing_dataverse_solution(self):
        sol = ET.fromstring(zipfile.ZipFile(self.zip).read("solution.xml"))
        m = sol.find(".//SolutionManifest")
        self.assertEqual(m.findtext("UniqueName"), "NojimaCRM_AutoLinkage_Sandbox")
        self.assertEqual(m.findtext("Managed"), "0")
        self.assertEqual(m.findtext("Publisher/UniqueName"), "DefaultPublisherorg6d54f206")
        self.assertEqual(m.findtext("Publisher/CustomizationPrefix"), "new")
        self.assertEqual(m.findtext("Publisher/CustomizationOptionValuePrefix"), "10000")

    def test_workflow_ids_are_existing_flow07_flow08(self):
        z = zipfile.ZipFile(self.zip)
        sol = ET.fromstring(z.read("solution.xml"))
        cust = ET.fromstring(z.read("customizations.xml"))
        roots = {r.get("id").strip("{}") for r in sol.findall(".//RootComponent")}
        self.assertEqual(roots, {GUID07, GUID08})
        self.assertEqual({w.get("WorkflowId").strip("{}") for w in cust.findall(".//Workflow")}, {GUID07, GUID08})

    def test_workflows_import_as_draft_off(self):
        cust = ET.fromstring(zipfile.ZipFile(self.zip).read("customizations.xml"))
        for w in cust.findall(".//Workflow"):
            self.assertEqual(w.findtext("StateCode"), "0")
        for n in zipfile.ZipFile(self.zip).namelist():
            if n.startswith("Workflows/"):
                self.assertNotIn("state", json.loads(zipfile.ZipFile(self.zip).read(n))["properties"])

    def test_connection_reference_bound_and_no_tenant_connection_id(self):
        z = zipfile.ZipFile(self.zip)
        cust = ET.fromstring(z.read("customizations.xml"))
        cr = cust.findall(".//connectionreferences/connectionreference")
        self.assertEqual([c.get("connectionreferencelogicalname") for c in cr], ["new_sharedsharepointonline_9c18c"])
        for n in z.namelist():
            if n.startswith("Workflows/"):
                raw = z.read(n).decode("utf-8")
                self.assertNotRegex(raw, r"[0-9a-f]{32}")
                refs = json.loads(raw)["properties"]["connectionReferences"]
                self.assertEqual(refs["shared_sharepointonline"]["connection"]["connectionReferenceLogicalName"], "new_sharedsharepointonline_9c18c")

    def test_default_parameters_are_dryrun_synthetic(self):
        z = zipfile.ZipFile(self.zip)
        for n in z.namelist():
            if n.startswith("Workflows/"):
                prm = json.loads(z.read(n))["properties"]["definition"]["parameters"]
                self.assertIs(prm["dryRun"]["defaultValue"], True)
                self.assertEqual(prm["dataScope"]["defaultValue"], "synthetic")

    def test_build_is_deterministic(self):
        a = pkg.build(self.dir / "a.zip")
        b = pkg.build(self.dir / "b.zip")
        self.assertEqual(pkg.sha256(a), pkg.sha256(b))

    def test_committed_default_zip_matches_source(self):
        self.assertTrue(pkg.ZIP_PATH.is_file(), "run: python tools/powerapps/auto_linkage_package.py --build")
        self.assertEqual(pkg.verify_deployment(pkg.ZIP_PATH), [])
        self.assertEqual(pkg.sha256(pkg.ZIP_PATH), pkg.sha256(self.zip))

    def test_source_drift_detected(self):
        src = self.dir / "flows"
        shutil.copytree(pkg.FLOWS_DIR, src)
        f = src / "flow07_contract_to_opportunity_won.json"
        f.write_text(f.read_text(encoding="utf-8").replace("Stopped", "Stopped ", 1), encoding="utf-8")
        codes = {x["code"] for x in pkg.verify_deployment(self.zip, "default", src)}
        self.assertIn("SOURCE_GENERATOR_DRIFT", codes)

    def test_part_tamper_detected_by_deployment_verify(self):
        n = self.wf07()
        codes = self.codes(lambda name, d: d.replace(b"GetOnUpdatedItems", b"GetOnNewItems") if name == n else d, deploy=True)
        self.assertIn("DEPLOY_SOURCE_DRIFT", codes)

    def test_extra_part_detected(self):
        d = self.dir / "x.zip"
        shutil.copy(self.zip, d)
        with zipfile.ZipFile(d, "a") as z:
            z.writestr("Workflows/extra-AAAA.json", "{}")
        codes = {x["code"] for x in pkg.verify_deployment(d)}
        self.assertIn("DEPLOY_PART_EXTRA", codes)

    def test_leading_slash_zip_entry_rejected(self):
        codes = self.codes(lambda n, d: d)
        self.assertEqual(codes, set())
        d = self.dir / "s.zip"
        with zipfile.ZipFile(self.zip) as zi, zipfile.ZipFile(d, "w") as zo:
            for n in zi.namelist():
                zo.writestr(n if n == "[Content_Types].xml" or not n.startswith("Workflows/") else "/" + n, zi.read(n))
        self.assertIn("PKG_OPC_URI_INVALID", {x["code"] for x in pkg.verify_package(d)})

    def test_non_ascii_part_name_rejected(self):
        d = self.dir / "u.zip"
        with zipfile.ZipFile(self.zip) as zi, zipfile.ZipFile(d, "w") as zo:
            for n in zi.namelist():
                zo.writestr(n.replace("flow07", "フロー07") if n.startswith("Workflows/") else n, zi.read(n))
        self.assertIn("PKG_OPC_URI_INVALID", {x["code"] for x in pkg.verify_package(d)})

    def test_rename_solution_or_publisher_rejected(self):
        self.assertIn("SOL_NAME", self.codes(lambda n, d: d.replace(b"<UniqueName>NojimaCRM_AutoLinkage_Sandbox", b"<UniqueName>NojimaCRM_AutoLinkage_Copy") if n == "solution.xml" else d))
        self.assertIn("SOL_PUBLISHER", self.codes(lambda n, d: d.replace(b"DefaultPublisherorg6d54f206", b"nojima") if n == "solution.xml" else d))

    def test_workflow_id_change_rejected(self):
        c = self.codes(lambda n, d: d.replace(GUID07.encode(), b"00000000-0000-0000-0000-000000000007") if n in ("solution.xml", "customizations.xml") else d)
        self.assertIn("SOL_WORKFLOW_SET", c)

    def test_connection_reference_rename_rejected(self):
        c = self.codes(lambda n, d: d.replace(b"new_sharedsharepointonline_9c18c", b"new_other_ref") if n == "customizations.xml" else d)
        self.assertIn("CONNREF_SET", c)
        c = self.codes(lambda n, d: d.replace(b"new_sharedsharepointonline_9c18c", b"new_other_ref") if n.startswith("Workflows/") else d)
        self.assertIn("WF_CONNREF_BINDING", c)

    def test_foreign_site_and_destructive_op_rejected(self):
        n = self.wf07()
        c = self.codes(lambda name, d: d.replace(b"nojima-crm-sandbox", b"nojima-crm-prod") if name == n else d)
        self.assertIn("WF_SITE_BINDING", c)
        c = self.codes(lambda name, d: d.replace(b'"GetItems"', b'"DeleteItem"', 1) if name == n else d)
        self.assertIn("WF_DESTRUCTIVE_OP", c)

    def test_active_state_and_embedded_connection_rejected(self):
        c = self.codes(lambda n, d: d.replace(b"<StateCode>0</StateCode>", b"<StateCode>1</StateCode>") if n == "customizations.xml" else d)
        self.assertIn("WF_NOT_OFF", c)
        n = self.wf07()
        c = self.codes(lambda name, d: d.replace(b'"templateName"', b'"x":"da13587112b84606911abfd361a96fe4","templateName"') if name == n else d)
        self.assertIn("WF_EMBEDDED_CONNECTION_ID", c)

    def test_wrong_mode_parameters_rejected(self):
        self.assertIn("WF_DRYRUN_DEFAULT", {x["code"] for x in pkg.verify_package(self.zip, "synthetic-live")})
        self.assertIn("WF_DATASCOPE_DEFAULT", {x["code"] for x in pkg.verify_package(self.zip, "business-dryrun")})


class ModeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_live_modes_build_outside_repo_with_correct_params(self):
        for mode, (dry, scope) in pkg.MODES.items():
            if mode == "default":
                continue
            z = pkg.build(self.dir / f"x_{mode.replace('-', '_')}.zip", mode, confirm_business_write=True)
            self.assertEqual(pkg.verify_deployment(z, mode), [], mode)
            with zipfile.ZipFile(z) as zf:
                for n in zf.namelist():
                    if n.startswith("Workflows/"):
                        prm = json.loads(zf.read(n))["properties"]["definition"]["parameters"]
                        self.assertEqual((prm["dryRun"]["defaultValue"], prm["dataScope"]["defaultValue"]), (dry, scope))
            self.assertNotEqual(pkg.verify_package(z, "default"), [])

    def test_non_default_mode_refused_inside_repo_and_without_confirmation(self):
        with self.assertRaises(SystemExit):
            pkg.build(ROOT / "dist" / "flows" / "x_synthetic_live.zip", "synthetic-live")
        with self.assertRaises(SystemExit):
            pkg.build(self.dir / "x_business_live.zip", "business-live")
        with self.assertRaises(SystemExit):
            pkg.build(self.dir / "plain.zip", "synthetic-live")

    def test_in_repo_non_default_package_fails_verification(self):
        self.assertIn("MODE_IN_REPO", {x["code"] for x in pkg.verify_package(ROOT / "dist" / "flows" / "NojimaCRM_AutoLinkage_Sandbox_1_0_0_1.zip", "business-dryrun")})

    def test_cli_refuses_non_default_without_out(self):
        self.assertEqual(pkg.main(["--build", "--mode", "business-live"]), 2)


if __name__ == "__main__":
    unittest.main()
