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
import textwrap
from types import SimpleNamespace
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
        if os.name == "nt":
            self.assertIsNone(rs._external_lock_path("\\rooted-without-drive\\lock"))

    def test_held_lock_blocks_discover_before_any_service_call(self):
        class HeldLock:
            def __init__(self, path): pass
            def __enter__(self): raise operator_lock.LockBusyError("RUN_LOCKED")
            def __exit__(self, *exc): return False
        with mock.patch.object(rs, "RunLock", HeldLock), \
             mock.patch.object(rs, "_discover_unlocked") as discover:
            with self.assertRaises(rs.ClientError) as ctx:
                rs.discover(object(), str(Path(self.tmp.name) / "operator" / "run.lock"))
        self.assertEqual("RUN_LOCKED", str(ctx.exception))
        discover.assert_not_called()

    def test_held_lock_blocks_load_before_any_service_call(self):
        class HeldLock:
            def __init__(self, path): pass
            def __enter__(self): raise operator_lock.LockBusyError("RUN_LOCKED")
            def __exit__(self, *exc): return False
        with mock.patch.object(rs, "read_pin", return_value={"url": "https://nojimak.sharepoint.com/sites/CRM",
                                                               "site_guid": "11111111-1111-1111-1111-111111111111",
                                                               "web_guid": "22222222-2222-2222-2222-222222222222"}), \
             mock.patch.object(rs.g, "SiteExpectation", return_value=SimpleNamespace(url="https://nojimak.sharepoint.com/sites/CRM")), \
             mock.patch.object(rs.loader, "load_schema", return_value=({},)), \
             mock.patch.object(rs, "RunLock", HeldLock), \
             mock.patch.object(rs.g, "GraphClient") as client, \
             mock.patch.object(rs.g, "UrllibTransport") as transport:
            with self.assertRaises(rs.ClientError) as ctx:
                rs.load(str(self.pin), "approval", True, self.sha, object(), str(Path(self.tmp.name) / "operator" / "run.lock"))
        self.assertEqual("RUN_LOCKED", str(ctx.exception))
        client.assert_not_called()
        transport.assert_not_called()

    def test_failed_load_releases_acquired_lock(self):
        events = []
        expected = SimpleNamespace(url="https://nojimak.sharepoint.com/sites/CRM")
        class TrackingLock:
            def __init__(self, path): events.append("constructed")
            def __enter__(self): events.append("acquired"); return self
            def __exit__(self, *exc): events.append("released"); return False
        with mock.patch.object(rs, "read_pin", return_value={"url": "https://nojimak.sharepoint.com/sites/CRM",
                                                               "site_guid": "11111111-1111-1111-1111-111111111111",
                                                               "web_guid": "22222222-2222-2222-2222-222222222222"}), \
             mock.patch.object(rs.g, "SiteExpectation", return_value=expected), \
             mock.patch.object(rs.loader, "load_schema", return_value=({},)), \
             mock.patch.object(rs, "RunLock", TrackingLock), \
             mock.patch.object(rs.g, "GraphClient", return_value=object()), \
             mock.patch.object(rs.loader, "execute", side_effect=rs.loader.LoaderError("failed")):
            with self.assertRaises(rs.loader.LoaderError):
                rs.load(str(self.pin), "approval", True, self.sha, object(), str(Path(self.tmp.name) / "operator" / "run.lock"))
        self.assertEqual(["constructed", "acquired", "released"], events)

    def test_lock_policy_failure_has_distinct_non_sensitive_code(self):
        class InvalidLock:
            def __init__(self, path): self.path = path
            def __enter__(self): raise operator_lock.LockPolicyError("invalid: " + self.path)
            def __exit__(self, *exc): return False
        gate = {"CRM_SANDBOX_LIVE": "I_UNDERSTAND_THIS_CONTACTS_THE_SANDBOX"}
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(rs.g, "arm", return_value=True), \
             mock.patch.object(rs, "RunLock", InvalidLock), \
             mock.patch.object(rs, "_discover_unlocked") as discover:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = rs.main(["discover"], gate, str(Path(self.tmp.name) / "operator" / "run.lock"))
        self.assertEqual(1, rc)
        self.assertEqual("FAIL: LOCK_POLICY_INVALID\n", out.getvalue())
        self.assertIn("owner-only ACL", err.getvalue())
        self.assertNotIn(self.tmp.name, out.getvalue() + err.getvalue())
        self.assertNotIn("RUN_LOCKED", out.getvalue())
        discover.assert_not_called()

    def test_invalid_lock_path_has_policy_code_and_missing_configuration_stays_config_invalid(self):
        with self.assertRaises(rs.ClientError) as invalid:
            rs.discover(object(), "relative-lock-path")
        self.assertEqual("LOCK_POLICY_INVALID", str(invalid.exception))
        with self.assertRaises(rs.ClientError) as missing:
            rs.discover(object())
        self.assertEqual("CONFIG_INVALID", str(missing.exception))

    def test_completed_load_with_lock_cleanup_failure_is_not_reported_as_run_locked(self):
        expected = SimpleNamespace(url="https://nojimak.sharepoint.com/sites/CRM")
        result = {"created": 1}
        class CleanupFailLock:
            def __init__(self, path): pass
            def __enter__(self): return self
            def __exit__(self, *exc):
                raise operator_lock.LockCleanupError("RUN_COMPLETED_LOCK_CLEANUP_FAILED")
        gate = {"CRM_SANDBOX_LIVE": "I_UNDERSTAND_THIS_CONTACTS_THE_SANDBOX"}
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(rs.g, "arm", return_value=True), \
             mock.patch.object(rs, "read_pin", return_value={"url": expected.url,
                                                               "site_guid": "11111111-1111-1111-1111-111111111111",
                                                               "web_guid": "22222222-2222-2222-2222-222222222222"}), \
             mock.patch.object(rs.g, "SiteExpectation", return_value=expected), \
             mock.patch.object(rs.loader, "load_schema", return_value=({},)), \
             mock.patch.object(rs, "RunLock", CleanupFailLock), \
             mock.patch.object(rs.g, "GraphClient", return_value=object()), \
             mock.patch.object(rs.g, "UrllibTransport", return_value=object()), \
             mock.patch.object(rs.loader, "execute", return_value=result) as execute, \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = rs.main(self._argv(), gate, str(Path(self.tmp.name) / "operator" / "run.lock"))
        self.assertEqual(0, rc)
        execute.assert_called_once()
        self.assertIn('"created": 1', out.getvalue())
        self.assertIn("COMPLETED: RUN_COMPLETED_LOCK_CLEANUP_FAILED", out.getvalue())
        self.assertNotIn("FAIL: RUN_LOCKED", out.getvalue())
        self.assertIn("Do not rerun", err.getvalue())
        self.assertNotIn(self.tmp.name, out.getvalue() + err.getvalue())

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
    def _set_owner_only_acl(path, set_owner=True, handle=None):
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
        access = operator_lock.READ_CONTROL | 0x00040000
        if set_owner:
            access |= operator_lock.WRITE_OWNER
        owns_handle = handle is None
        h = handle or operator_lock._open(str(path), access, directory=True)
        try:
            if set_owner:
                status = adv.SetSecurityInfo(h, 1, operator_lock.OWNER_SECURITY_INFORMATION,
                                             user_sid, None, None, None)
                if status != 0:
                    raise ctypes.WinError(status)
            status = adv.SetSecurityInfo(h, 1, operator_lock.DACL_SECURITY_INFORMATION | 0x80000000,
                                         None, None, acl_ptr, None)
            if status != 0:
                raise ctypes.WinError(status)
        finally:
            if owns_handle:
                k32.CloseHandle(h)

    def test_second_acquire_fails_while_held_and_release_removes_owned_lock(self):
        with operator_lock.RunLock(self.lock_path):
            self.assertTrue(self.lock_path.exists())
            with self.assertRaises(operator_lock.LockBusyError):
                with operator_lock.RunLock(self.lock_path):
                    self.fail("second lock acquisition succeeded")
        self.assertFalse(self.lock_path.exists())

    def test_owned_nonce_pid_utc_payload_is_removed_on_exit(self):
        lock = operator_lock.RunLock(self.lock_path)
        lock.__enter__()
        nonce, pid, stamp = lock.payload.decode("ascii").splitlines()
        self.assertEqual(lock.nonce, nonce)
        self.assertEqual(str(os.getpid()), pid)
        self.assertRegex(stamp, r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
        self.assertFalse(lock.__exit__(None, None, None))
        self.assertFalse(self.lock_path.exists())

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_dangling_symlink_is_not_replaced_by_an_empty_lock_file(self):
        """CREATE_NEW plus OPEN_REPARSE_POINT must leave a dangling link alone."""
        missing_target = self.parent / "missing-lock-target"
        try:
            os.symlink(str(missing_target), str(self.lock_path))
        except OSError as error:
            self.skipTest("creating a Windows symlink is unavailable: %s" % error)
        try:
            self.assertTrue(os.path.lexists(self.lock_path))
            self.assertFalse(self.lock_path.exists())
            with self.assertRaises(operator_lock.LockBusyError):
                operator_lock.RunLock(self.lock_path).__enter__()
            # The failed CREATE_NEW must neither follow the reparse point nor
            # replace it with the zero-byte lock file described in Issue #57.
            self.assertTrue(os.path.lexists(self.lock_path))
            self.assertFalse(self.lock_path.exists())
            self.assertFalse(missing_target.exists())
        finally:
            if os.path.lexists(self.lock_path):
                os.unlink(self.lock_path)

    def test_subprocess_cannot_acquire_lock_held_by_parent_process(self):
        code = textwrap.dedent("""
            import sys
            sys.path.insert(0, sys.argv[1])
            import operator_lock
            try:
                with operator_lock.RunLock(sys.argv[2]):
                    print("UNEXPECTED_ACQUIRED")
            except operator_lock.LockBusyError:
                print("LOCKED_AS_EXPECTED")
                raise SystemExit(23)
            raise SystemExit(0)
        """)
        env = dict(os.environ, PYTHONUTF8="1", PYTHONPATH=str(PKG))
        with operator_lock.RunLock(self.lock_path):
            proc = subprocess.run([sys.executable, "-c", code, str(PKG), str(self.lock_path)],
                                  capture_output=True, text=True, encoding="utf-8", env=env, timeout=30)
        self.assertEqual(23, proc.returncode, proc.stdout + proc.stderr)
        self.assertIn("LOCKED_AS_EXPECTED", proc.stdout)

    def test_parent_rename_is_denied_while_validated_handles_are_held(self):
        lock = operator_lock.RunLock(self.lock_path)
        lock.__enter__()
        self.addCleanup(lock.__exit__, None, None, None)
        with self.assertRaises(OSError):
            self.parent.rename(self.parent.with_name("operator-renamed"))

    def test_ancestor_rename_is_denied_while_lock_is_held(self):
        ancestor = self.parent.parent
        lock = operator_lock.RunLock(self.lock_path)
        lock.__enter__()
        self.addCleanup(lock.__exit__, None, None, None)
        with self.assertRaises(OSError):
            ancestor.rename(ancestor.with_name(ancestor.name + "-renamed"))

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
        with mock.patch.object(operator_lock.log, "warning") as warning:
            with self.assertRaises(operator_lock.LockError):
                lock.__exit__(None, None, None)
        warning.assert_called_once_with("RunLock ownership verification failed; skipping deletion")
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

    def _set_acl(self, path, sid=None, null_dacl=False, deny=False, handle=None):
        adv = operator_lock.adv
        owns_handle = handle is None
        h = handle or operator_lock._open(str(path), operator_lock.READ_CONTROL | 0x00040000 |
                                          operator_lock.WRITE_OWNER, directory=True)
        try:
            if null_dacl:
                status = adv.SetSecurityInfo(h, 1, operator_lock.DACL_SECURITY_INFORMATION | 0x80000000,
                                             None, None, None, None)
            else:
                _, user = operator_lock._current_user_sid()
                acl = ctypes.create_string_buffer(1024)
                acl_ptr = ctypes.cast(acl, ctypes.c_void_p)
                if not adv.InitializeAcl(acl_ptr, len(acl), 2): raise ctypes.WinError(ctypes.get_last_error())
                if deny:
                    adv.AddAccessDeniedAceEx.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD,
                                                         wintypes.DWORD, ctypes.c_void_p]
                    adv.AddAccessDeniedAceEx.restype = wintypes.BOOL
                    # Deny creation of children while retaining the rights
                    # needed to open and restore this directory's ACL. A
                    # GENERIC_ALL deny prevents TemporaryDirectory cleanup
                    # from resetting permissions on Windows CI.
                    if not adv.AddAccessDeniedAceEx(acl_ptr, 2, 0x1 | 0x2, 0x2, user):
                        raise ctypes.WinError(ctypes.get_last_error())
                    if not adv.AddAccessAllowedAceEx(acl_ptr, 2, 0x1 | 0x2, 0x10000000, user):
                        raise ctypes.WinError(ctypes.get_last_error())
                else:
                    if not adv.AddAccessAllowedAceEx(acl_ptr, 2, 0x1 | 0x2, 0x10000000, sid):
                        raise ctypes.WinError(ctypes.get_last_error())
                status = adv.SetSecurityInfo(h, 1, operator_lock.DACL_SECURITY_INFORMATION | 0x80000000,
                                             None, None, acl_ptr, None)
            if status != 0: raise ctypes.WinError(status)
        finally:
            if owns_handle:
                operator_lock.k32.CloseHandle(h)

    def test_foreign_owner_is_rejected(self):
        adv = operator_lock.adv
        adv.ConvertStringSidToSidW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p)]
        adv.ConvertStringSidToSidW.restype = wintypes.BOOL
        foreign_sid = ctypes.c_void_p()
        if not adv.ConvertStringSidToSidW("S-1-5-32-544", ctypes.byref(foreign_sid)):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            # Use the real current-user-owned directory handle, but make the
            # validator compare its owner with a distinct TokenUser SID. This
            # exercises the actual owner check without requiring elevated CI.
            user_buf, actual_user = operator_lock._current_user_sid()
            self.assertFalse(operator_lock.adv.EqualSid(actual_user, foreign_sid))
            h = operator_lock._open(str(self.parent), operator_lock.READ_CONTROL, directory=True)
            try:
                with mock.patch.object(operator_lock, "_current_user_sid",
                                       return_value=(ctypes.create_string_buffer(1), foreign_sid)):
                    with self.assertRaises(operator_lock.LockError):
                        operator_lock._security(h)
            finally:
                operator_lock.k32.CloseHandle(h)
        finally:
            operator_lock.k32.LocalFree(foreign_sid)

    def test_foreign_ace_is_rejected(self):
        sid = ctypes.c_void_p()
        adv = operator_lock.adv
        adv.ConvertStringSidToSidW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p)]
        adv.ConvertStringSidToSidW.restype = wintypes.BOOL
        if not adv.ConvertStringSidToSidW("S-1-5-32-544", ctypes.byref(sid)):
            raise ctypes.WinError(ctypes.get_last_error())
        h = operator_lock._open(str(self.parent), operator_lock.FILE_READ_ATTRIBUTES | operator_lock.READ_CONTROL |
                                0x00040000 | operator_lock.WRITE_OWNER, directory=True)
        try:
            self._set_acl(self.parent, sid=sid, handle=h)
            with self.assertRaises(operator_lock.LockError): operator_lock._security(h)
        finally:
            operator_lock.k32.LocalFree(sid)
            self._set_owner_only_acl(self.parent, handle=h)
            operator_lock.k32.CloseHandle(h)

    def test_deny_ace_is_rejected(self):
        try:
            self._set_acl(self.parent, deny=True)
            h = operator_lock._open(str(self.parent))
            try:
                with self.assertRaises(operator_lock.LockError): operator_lock._security(h)
            finally:
                operator_lock.k32.CloseHandle(h)
        finally:
            self._set_owner_only_acl(self.parent)

    def test_null_dacl_is_rejected(self):
        self._set_acl(self.parent, null_dacl=True)
        h = operator_lock._open(str(self.parent))
        try:
            with self.assertRaises(operator_lock.LockError): operator_lock._security(h)
        finally: operator_lock.k32.CloseHandle(h)
        self._set_owner_only_acl(self.parent)

    def test_partial_create_new_failure_removes_created_file(self):
        with mock.patch.object(operator_lock.k32, "WriteFile", return_value=0):
            with self.assertRaises(operator_lock.LockError): operator_lock.RunLock(self.lock_path).__enter__()
        self.assertFalse(self.lock_path.exists())

    def test_partial_create_new_base_exception_cleans_and_reraises(self):
        with mock.patch.object(operator_lock.k32, "WriteFile", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt): operator_lock.RunLock(self.lock_path).__enter__()
        self.assertFalse(self.lock_path.exists())

    def test_partial_create_new_file_security_failure_cleans_created_file(self):
        with mock.patch.object(operator_lock.adv, "SetSecurityInfo", return_value=5):
            with self.assertRaises(operator_lock.LockError):
                operator_lock.RunLock(self.lock_path).__enter__()
        self.assertFalse(self.lock_path.exists())

    def test_partial_cleanup_failure_preserves_exception_and_surfaces_note(self):
        with mock.patch.object(operator_lock.k32, "WriteFile", return_value=0), \
             mock.patch.object(operator_lock.k32, "SetFileInformationByHandle", return_value=0):
            with self.assertRaises(operator_lock.LockError) as caught:
                operator_lock.RunLock(self.lock_path).__enter__()
        self.assertIsInstance(caught.exception.__cause__, OSError)
        self.assertIn("partial lock cleanup failed", str(caught.exception))
        self.assertTrue(self.lock_path.exists())
        self.lock_path.unlink()

    def test_partial_base_exception_cleanup_failure_preserves_exception_and_note(self):
        with mock.patch.object(operator_lock.k32, "WriteFile", side_effect=KeyboardInterrupt), \
             mock.patch.object(operator_lock.k32, "SetFileInformationByHandle", return_value=0):
            with self.assertRaises(KeyboardInterrupt) as caught:
                operator_lock.RunLock(self.lock_path).__enter__()
        self.assertTrue(any("partial lock cleanup failed" in n for n in getattr(caught.exception, "__notes__", [])))
        self.assertTrue(self.lock_path.exists())
        self.lock_path.unlink()

    def test_body_exception_survives_cleanup_failure_with_note(self):
        lock = operator_lock.RunLock(self.lock_path)
        with mock.patch.object(operator_lock.k32, "SetFilePointerEx", return_value=0):
            with self.assertRaisesRegex(ValueError, "body failed") as caught:
                with lock:
                    raise ValueError("body failed")
        self.assertTrue(any("RUN_COMPLETED_LOCK_CLEANUP_FAILED" in n
                            for n in getattr(caught.exception, "__notes__", [])))
        self.assertTrue(self.lock_path.exists())
        self.lock_path.unlink()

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


def load_tests(loader, standard_tests, pattern):
    if os.name == "nt":
        return standard_tests

    def without_windows_tests(suite):
        for test in suite:
            if isinstance(test, unittest.TestSuite):
                yield from without_windows_tests(test)
            elif not isinstance(test, WindowsRunLockTests):
                yield test

    return unittest.TestSuite(without_windows_tests(standard_tests))


if __name__ == "__main__":
    unittest.main(verbosity=1)
