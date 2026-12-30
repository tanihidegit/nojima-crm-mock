"""Tests for the BuiltAgeBand solution package builder/verifier (offline)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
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

    def test_build_is_deterministic(self):
        b = pkg.build(self.dir / "q.zip")
        self.assertEqual(hashlib.sha256(b.read_bytes()).hexdigest(), hashlib.sha256(self.zip.read_bytes()).hexdigest())

    def test_committed_artifact_passes_and_matches_sources(self):
        self.assertEqual(pkg.verify_package(pkg.ZIP_PATH), [])
        with zipfile.ZipFile(pkg.ZIP_PATH) as z:
            self.assertEqual({n: z.read(n) for n in z.namelist()}, pkg.build_files())

    def test_flows_off_unmanaged_two_workflows(self):
        with zipfile.ZipFile(self.zip) as z:
            c = z.read("customizations.xml").decode()
            s = z.read("solution.xml").decode()
        self.assertEqual(c.count("<StateCode>0</StateCode>"), 2)
        self.assertNotIn("<StateCode>1</StateCode>", c)
        self.assertIn("<Managed>0</Managed>", s)

    def test_mutation_enabled_state(self):
        self.assertIn("WF_NOT_OFF", self.codes(lambda n, b: b.replace(b"<StateCode>0</StateCode>", b"<StateCode>1</StateCode>") if n == "customizations.xml" else b))

    def test_mutation_managed(self):
        self.assertIn("SOL_MANAGED", self.codes(lambda n, b: b.replace(b"<Managed>0", b"<Managed>1") if n == "solution.xml" else b))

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


if __name__ == "__main__":
    unittest.main()
