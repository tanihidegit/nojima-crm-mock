"""Policy regressions for the configured Windows NTFS operator lock."""
import contextlib
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
sys.path.insert(0, str(PKG))
import operator_lock  # noqa: E402
import run_sandbox as rs  # noqa: E402
class OperatorLockPolicyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.pin = Path(self.tmp.name) / "pin.json"
        self.pin.write_text(json.dumps({"url": "https://nojimak.sharepoint.com/sites/CRM",
                                        "site_guid": "11111111-1111-1111-1111-111111111111",
                                        "web_guid": "22222222-2222-2222-2222-222222222222"}), encoding="utf-8")
        self.sha = hashlib.sha256(self.pin.read_bytes()).hexdigest()

    def _argv(self, execute=True):
        args = ["load", "--pin", str(self.pin), "--approval", "approved-ref"]
        if execute:
            args += ["--execute", "--pin-sha256", self.sha]
        return args

    def test_live_run_without_explicit_lock_configuration_fails_before_transport(self):
        gate = {"CRM_SANDBOX_LIVE": "I_UNDERSTAND_THIS_CONTACTS_THE_SANDBOX"}
        with mock.patch.object(rs.g, "arm", return_value=True), \
             mock.patch.object(rs.g, "UrllibTransport") as transport, \
             mock.patch.dict(os.environ, {}, clear=True):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = rs.main(self._argv(), gate)
        self.assertEqual(1, rc)
        self.assertEqual("FAIL: CONFIG_INVALID\n", out.getvalue())
        transport.assert_not_called()

    def test_discover_without_explicit_lock_configuration_fails_before_transport(self):
        gate = {"CRM_SANDBOX_LIVE": "I_UNDERSTAND_THIS_CONTACTS_THE_SANDBOX"}
        with mock.patch.object(rs.g, "arm", return_value=True), \
             mock.patch.object(rs.g, "UrllibTransport") as transport, \
             mock.patch.dict(os.environ, {}, clear=True):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = rs.main(["discover"], gate)
        self.assertEqual(1, rc)
        self.assertEqual("FAIL: CONFIG_INVALID\n", out.getvalue())
        transport.assert_not_called()

    def test_checkout_lock_path_is_rejected_but_external_absolute_path_is_accepted(self):
        checkout = Path(rs.__file__).resolve().parents[2] / "tools" / "sandbox_client" / ".sandbox_run.lock"
        self.assertIsNone(rs._external_lock_path(checkout))
        self.assertEqual(os.path.abspath(str(Path(self.tmp.name) / ".sandbox_run.lock")),
                         rs._external_lock_path(Path(self.tmp.name) / ".sandbox_run.lock"))
        self.assertIsNone(rs._external_lock_path("relative-lock"))
        self.assertIsNone(rs._external_lock_path(os.path.join(self.tmp.name, "..", "dot-lock")))

    def test_dry_run_does_not_require_or_acquire_operator_lock(self):
        out = io.StringIO()
        with mock.patch.object(rs.loader, "validate", return_value=([], {"rowCounts": {}})), \
             mock.patch.object(rs, "RunLock", side_effect=AssertionError("dry-run acquired lock")), \
             contextlib.redirect_stdout(out):
            rc = rs.main(self._argv(False), {})
        self.assertEqual(0, rc)
        self.assertIn("DRY-RUN OK", out.getvalue())

    @unittest.skipIf(os.name == "nt", "non-Windows fail-closed behavior only")
    def test_live_lock_implementation_fails_closed_off_windows(self):
        with self.assertRaises(operator_lock.LockError):
            operator_lock.RunLock(self.tmp.name).__enter__()


if __name__ == "__main__":
    unittest.main(verbosity=1)
