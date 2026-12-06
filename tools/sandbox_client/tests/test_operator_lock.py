"""Policy regressions for the configured Windows NTFS operator lock."""
import contextlib
import ctypes
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
import subprocess
from ctypes import wintypes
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
             mock.patch.object(rs, "read_pin", return_value={"url": "https://nojimak.sharepoint.com/sites/CRM",
                                                               "site_guid": "11111111-1111-1111-1111-111111111111",
                                                               "web_guid": "22222222-2222-2222-2222-222222222222"}), \
             mock.patch.object(rs.g, "SiteExpectation", return_value=None), \
             mock.patch.object(rs, "RunLock", side_effect=AssertionError("dry-run acquired lock")), \
             contextlib.redirect_stdout(out):
            rs.load(str(self.pin), "approved-ref", False)
        self.assertIn("DRY-RUN OK", out.getvalue())

    if os.name != "nt":
        def test_live_lock_implementation_fails_closed_off_windows(self):
            with self.assertRaises(operator_lock.LockError):
                operator_lock.RunLock(self.tmp.name).__enter__()


@unittest.skipUnless(os.name == "nt", "requires Windows Win32 file and security APIs")
class WindowsRunLockTests(unittest.TestCase):
    """Exercise the real handle-based lock on a disposable, owner-protected directory."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.parent = Path(self.tmp.name) / "operator"
        self.parent.mkdir()
        self._set_owner_only_acl(self.parent)
        self.lock_path = self.parent / "run.lock"

    @staticmethod
    def _set_owner_only_acl(path):
        adv = operator_lock.adv
        k32 = operator_lock.k32
        adv.InitializeAcl.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD]
        adv.InitializeAcl.restype = wintypes.BOOL
        adv.AddAccessAllowedAceEx.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD,
                                              wintypes.DWORD, ctypes.c_void_p]
        adv.AddAccessAllowedAceEx.restype = wintypes.BOOL
        _, user_sid = operator_lock._current_user_sid()
        acl = ctypes.create_string_buffer(1024)
        acl_ptr = ctypes.cast(acl, ctypes.c_void_p)
        if not adv.InitializeAcl(acl_ptr, len(acl), 2):
            raise ctypes.WinError(ctypes.get_last_error())
        # An explicit inheritable ACE for TokenUser works for elevated CI even
        # when the new directory's inherited default owner would be Administrators.
        if not adv.AddAccessAllowedAceEx(acl_ptr, 2, 0x1 | 0x2, 0x10000000, user_sid):
            raise ctypes.WinError(ctypes.get_last_error())
        h = operator_lock._open(str(path), operator_lock.FILE_READ_ATTRIBUTES | operator_lock.READ_CONTROL |
                                0x00040000 | operator_lock.WRITE_OWNER, directory=True)
        try:
            status = adv.SetSecurityInfo(h, 1, operator_lock.OWNER_SECURITY_INFORMATION,
                                         user_sid, None, None, None)
            if status != 0:
                raise ctypes.WinError(status)
            status = adv.SetSecurityInfo(h, 1, operator_lock.DACL_SECURITY_INFORMATION | 0x80000000,
                                         None, None, acl_ptr, None)
            if status != 0:
                raise ctypes.WinError(status)
        finally:
            k32.CloseHandle(h)

    def test_acquire_excludes_second_process_and_release_removes_nonce_owned_lock(self):
        with operator_lock.RunLock(self.lock_path):
            self.assertTrue(self.lock_path.exists())
            with self.assertRaises(operator_lock.LockError):
                with operator_lock.RunLock(self.lock_path):
                    self.fail("second lock acquisition succeeded")
        self.assertFalse(self.lock_path.exists())

    def test_parent_rename_is_denied_while_validated_handles_are_held(self):
        lock = operator_lock.RunLock(self.lock_path)
        lock.__enter__()
        self.addCleanup(lock.__exit__, None, None, None)
        with self.assertRaises(OSError):
            self.parent.rename(self.parent.with_name("operator-renamed"))

    def test_parent_delete_is_denied_while_validated_handles_are_held(self):
        lock = operator_lock.RunLock(self.lock_path)
        lock.__enter__()
        class Disposition(ctypes.Structure):
            _fields_ = [("delete", ctypes.c_ubyte)]
        disposition = Disposition(True)
        operator_lock._check(operator_lock.k32.SetFileInformationByHandle(
            lock.file, operator_lock.FILE_DISPOSITION_INFO_CLASS,
            ctypes.byref(disposition), ctypes.sizeof(disposition)))
        operator_lock.k32.CloseHandle(lock.file)
        lock.file = None
        self.assertFalse(self.lock_path.exists())
        try:
            with self.assertRaises(OSError):
                os.rmdir(self.parent)
        finally:
            lock._close()

    def test_nonce_mismatch_never_deletes_lock(self):
        lock = operator_lock.RunLock(self.lock_path)
        lock.__enter__()
        lock.payload = b"not-the-owned-payload\n"
        with self.assertRaises(operator_lock.LockError):
            lock.__exit__(None, None, None)
        self.assertTrue(self.lock_path.exists())
        self.lock_path.unlink()

    def test_owner_only_explicit_inheritable_acl_is_accepted(self):
        h = operator_lock._open(str(self.parent))
        try:
            operator_lock._security(h)
        finally:
            operator_lock.k32.CloseHandle(h)
        with operator_lock.RunLock(self.lock_path):
            # Acquisition validates the newly created lock file's inherited ACL.
            self.assertTrue(self.lock_path.exists())

    def test_junction_component_is_rejected(self):
        target = Path(self.tmp.name) / "target"
        target.mkdir()
        junction = Path(self.tmp.name) / "junction"
        result = subprocess.run(["cmd", "/c", "mklink", "/J", str(junction), str(target)],
                                capture_output=True, text=True)
        self.assertEqual(0, result.returncode, "Windows runner must support disposable directory junctions: " + result.stderr)
        self.addCleanup(lambda: subprocess.run(["cmd", "/c", "rmdir", str(junction)],
                                               capture_output=True))
        with self.assertRaises(operator_lock.LockError):
            with operator_lock.RunLock(junction / "run.lock"):
                self.fail("junction path was accepted")

    def test_removable_volume_classification_is_rejected(self):
        with mock.patch.object(operator_lock.k32, "GetDriveTypeW", return_value=2):
            with self.assertRaises(operator_lock.LockError):
                with operator_lock.RunLock(self.lock_path):
                    self.fail("removable volume was accepted")

    def test_non_ntfs_volume_is_rejected(self):
        with mock.patch.object(operator_lock.k32, "GetVolumeInformationByHandleW", return_value=1):
            with self.assertRaises(operator_lock.LockError):
                with operator_lock.RunLock(self.lock_path):
                    self.fail("non-NTFS volume was accepted")

    def test_unsafe_final_names_are_rejected_before_open(self):
        for name in ("bad.", "bad ", "CON", "lock:stream", ".."):
            with self.subTest(name=name), self.assertRaises(operator_lock.LockError):
                operator_lock._validate_parent(self.parent / name)

    def test_unc_path_is_rejected(self):
        with self.assertRaises(operator_lock.LockError):
            operator_lock._validate_parent(r"\\server\share\run.lock")


if __name__ == "__main__":
    unittest.main(verbosity=1)
