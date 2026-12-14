"""Windows NTFS operator lock using retained directory handles and handle disposition."""
import ctypes
import logging
import os
import ntpath
import time
import uuid
from ctypes import wintypes


log = logging.getLogger(__name__)


class LockError(OSError):
    pass


class LockPolicyError(LockError):
    """Configured lock path or security policy failed validation."""


class LockBusyError(LockError):
    """A lock entry already exists, including a stale entry."""


class LockCleanupError(LockError):
    """The protected action completed, but the owned lock could not be removed."""


if os.name == "nt":
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    adv = ctypes.WinDLL("advapi32", use_last_error=True)
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
    GENERIC_READ = 0x80000000
    GENERIC_WRITE = 0x40000000
    DELETE = 0x00010000
    FILE_READ_ATTRIBUTES = 0x80
    READ_CONTROL = 0x00020000
    WRITE_OWNER = 0x00080000
    FILE_SHARE_READ = 1
    FILE_SHARE_WRITE = 2
    OPEN_EXISTING = 3
    CREATE_NEW = 1
    FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
    FILE_FLAG_OPEN_REPARSE_POINT = 0x00200000
    FILE_ATTRIBUTE_DIRECTORY = 0x10
    FILE_ATTRIBUTE_REPARSE_POINT = 0x400
    DRIVE_FIXED = 3
    VOLUME_NAME_GUID = 1
    OWNER_SECURITY_INFORMATION = 1
    DACL_SECURITY_INFORMATION = 4
    TOKEN_QUERY = 8
    TOKEN_USER = 1
    FILE_DISPOSITION_INFO_CLASS = 4

    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    k32.LocalFree.argtypes = [ctypes.c_void_p]
    k32.GetFileInformationByHandle.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
    k32.GetDriveTypeW.argtypes = [wintypes.LPCWSTR]
    k32.GetFinalPathNameByHandleW.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
    k32.GetVolumeInformationByHandleW.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD,
                                                  ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                                  wintypes.LPWSTR, wintypes.DWORD]
    k32.WriteFile.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
                              ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    k32.ReadFile.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
                             ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    k32.SetFilePointerEx.argtypes = [wintypes.HANDLE, ctypes.c_longlong, ctypes.c_void_p, wintypes.DWORD]
    k32.SetFileInformationByHandle.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    adv.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    adv.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                        ctypes.POINTER(wintypes.DWORD)]
    adv.GetSecurityInfo.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.DWORD, ctypes.c_void_p,
                                    ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                    ctypes.POINTER(ctypes.c_void_p)]
    adv.GetSecurityDescriptorDacl.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.BOOL),
                                               ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.BOOL)]
    adv.GetAce.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p)]
    adv.EqualSid.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    adv.GetSecurityInfo.restype = wintypes.DWORD
    adv.EqualSid.restype = wintypes.BOOL
    adv.SetSecurityInfo.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                    ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    adv.SetSecurityInfo.restype = wintypes.DWORD

    class BY_HANDLE_FILE_INFORMATION(ctypes.Structure):
        _fields_ = [("attrs", wintypes.DWORD), ("ct", wintypes.FILETIME), ("ca", wintypes.FILETIME),
                    ("wa", wintypes.FILETIME), ("vol", wintypes.DWORD), ("size_hi", wintypes.DWORD),
                    ("size_lo", wintypes.DWORD), ("links", wintypes.DWORD), ("index_hi", wintypes.DWORD),
                    ("index_lo", wintypes.DWORD)]

    def _check(ok):
        if not ok:
            raise ctypes.WinError(ctypes.get_last_error())

    def _open(path, access=FILE_READ_ATTRIBUTES | READ_CONTROL, disposition=OPEN_EXISTING, directory=True,
              share=FILE_SHARE_READ | FILE_SHARE_WRITE):
        h = k32.CreateFileW(path, access, share,
                            None, disposition,
                            FILE_FLAG_OPEN_REPARSE_POINT | (FILE_FLAG_BACKUP_SEMANTICS if directory else 0), None)
        if h == INVALID_HANDLE_VALUE:
            raise ctypes.WinError(ctypes.get_last_error())
        return h

    def _info(handle):
        i = BY_HANDLE_FILE_INFORMATION()
        _check(k32.GetFileInformationByHandle(handle, ctypes.byref(i)))
        if i.attrs & FILE_ATTRIBUTE_REPARSE_POINT:
            raise LockPolicyError("reparse point")
        return i

    def _final_path(handle):
        buf = ctypes.create_unicode_buffer(1024)
        n = k32.GetFinalPathNameByHandleW(handle, buf, len(buf), VOLUME_NAME_GUID)
        if not n or n >= len(buf) or not buf.value.startswith("\\\\?\\Volume{"):
            raise LockPolicyError("local volume identity unavailable")
        return buf.value

    def _current_user_sid():
        token = wintypes.HANDLE()
        # GetCurrentProcess is the (HANDLE)-1 pseudo handle. Passing its unsigned
        # 64-bit Python integer through ctypes can overflow on Windows 64-bit.
        _check(adv.OpenProcessToken(wintypes.HANDLE(-1), TOKEN_QUERY, ctypes.byref(token)))
        try:
            needed = wintypes.DWORD()
            adv.GetTokenInformation(token, TOKEN_USER, None, 0, ctypes.byref(needed))
            buf = ctypes.create_string_buffer(needed.value)
            _check(adv.GetTokenInformation(token, TOKEN_USER, buf, needed, ctypes.byref(needed)))
            return buf, ctypes.cast(buf, ctypes.POINTER(ctypes.c_void_p))[0]
        finally:
            k32.CloseHandle(token)

    def _security(handle):
        owner = ctypes.c_void_p()
        dacl = ctypes.c_void_p()
        sd = ctypes.c_void_p()
        status = adv.GetSecurityInfo(handle, 1, OWNER_SECURITY_INFORMATION | DACL_SECURITY_INFORMATION,
                                     ctypes.byref(owner), None, ctypes.byref(dacl), None, ctypes.byref(sd))
        if status != 0:
            raise ctypes.WinError(status)
        try:
            user_buf, user = _current_user_sid()
            if not adv.EqualSid(owner, user):
                raise LockPolicyError("current-user owner required")
            present, defaulted = wintypes.BOOL(), wintypes.BOOL()
            _check(adv.GetSecurityDescriptorDacl(sd, ctypes.byref(present), ctypes.byref(dacl), ctypes.byref(defaulted)))
            if not present.value or not dacl.value:
                raise LockPolicyError("unrestricted DACL")
            # The operator directory and lock file must have a simple owner-only DACL.
            class ACL_SIZE(ctypes.Structure):
                _fields_ = [("rev", ctypes.c_ubyte), ("sbz1", ctypes.c_ubyte), ("size", wintypes.WORD),
                            ("count", wintypes.WORD), ("sbz2", wintypes.WORD)]
            acl = ctypes.cast(dacl, ctypes.POINTER(ACL_SIZE)).contents
            for idx in range(acl.count):
                ace = ctypes.c_void_p()
                _check(adv.GetAce(dacl, idx, ctypes.byref(ace)))
                # ACCESS_ALLOWED_ACE: header(4), mask(4), SID follows.
                raw = ctypes.cast(ace, ctypes.POINTER(ctypes.c_ubyte))
                if raw[0] != 0 or not adv.EqualSid(ctypes.c_void_p(ctypes.addressof(raw.contents) + 8), user):
                    raise LockPolicyError("non-owner DACL entry")
        finally:
            k32.LocalFree(sd)

    def _validate_parent(lock_path):
        raw_path = os.fspath(lock_path)
        raw_parts = raw_path.replace("/", "\\").split("\\")
        if any(part in (".", "..") for part in raw_parts):
            raise LockPolicyError("dot path component")
        if raw_path.endswith(("\\", ".", " ")):
            raise LockPolicyError("unsafe final path component")
        p = ntpath.abspath(raw_path)
        drive, tail = ntpath.splitdrive(p)
        if (len(drive) != 2 or drive[1] != ":" or not drive[0].isalpha()
                or drive.startswith("\\\\") or not tail.startswith("\\")):
            raise LockPolicyError("absolute local drive path required")
        root = drive + "\\"
        components = [x for x in tail.split("\\") if x]
        reserved = {"CON", "PRN", "AUX", "NUL"} | {f"{prefix}{i}" for prefix in ("COM", "LPT") for i in range(1, 10)}
        if (len(components) < 2 or any(":" in x or x.endswith((".", " ")) for x in components)
                or any(x.split(".", 1)[0].upper() in reserved for x in components)):
            raise LockPolicyError("lock directory and filename required")
        parent = root
        handles = []
        try:
            h = _open(root)
            handles.append(h)
            root_info = _info(h)
            if not (root_info.attrs & FILE_ATTRIBUTE_DIRECTORY):
                raise LockPolicyError("volume root is not a directory")
            volume_path = ctypes.create_unicode_buffer(1024)
            n = k32.GetFinalPathNameByHandleW(h, volume_path, len(volume_path), VOLUME_NAME_GUID)
            if not n or n >= len(volume_path) or not volume_path.value.startswith("\\\\?\\Volume{"):
                raise LockPolicyError("local volume identity unavailable")
            if k32.GetDriveTypeW(volume_path.value) != DRIVE_FIXED:
                raise LockPolicyError("fixed local volume required")
            for index, part in enumerate(components[:-1]):
                parent = ntpath.join(parent, part)
                # The configured lock directory is held with DELETE access but
                # without FILE_SHARE_DELETE. This also prevents removing its
                # directory entry while the lock lifecycle is active.
                access = FILE_READ_ATTRIBUTES | READ_CONTROL
                if index == len(components) - 2:
                    access |= DELETE
                h = _open(parent, access)
                handles.append(h)
                if not (_info(h).attrs & FILE_ATTRIBUTE_DIRECTORY):
                    raise LockPolicyError("non-directory path component")
            vol = ctypes.create_unicode_buffer(261)
            fs = ctypes.create_unicode_buffer(261)
            _check(k32.GetVolumeInformationByHandleW(handles[0], vol, len(vol), None, None, None, fs, len(fs)))
            if fs.value.upper() != "NTFS":
                raise LockPolicyError("NTFS required")
            checkout = os.path.realpath(os.path.join(os.path.dirname(__file__), "..", ".."))
            checkout_handle = _open(checkout)
            try:
                if not (_info(checkout_handle).attrs & FILE_ATTRIBUTE_DIRECTORY):
                    raise LockPolicyError("checkout is not a directory")
                checkout_final = _final_path(checkout_handle).rstrip("\\").casefold()
                lock_final = ntpath.join(_final_path(handles[-1]), components[-1]).casefold()
                if lock_final == checkout_final or lock_final.startswith(checkout_final + "\\"):
                    raise LockPolicyError("lock path is inside checkout")
            finally:
                k32.CloseHandle(checkout_handle)
            return p, components[-1], handles
        except Exception:
            for h in handles:
                k32.CloseHandle(h)
            raise

    class RunLock:
        def __init__(self, path):
            self.path = os.fspath(path)
            self.handles = []
            self.file = None
            self.nonce = uuid.uuid4().hex
            self.payload = None

        def __enter__(self):
            created = False
            try:
                p, name, self.handles = _validate_parent(self.path)
                _security(self.handles[-1])
                try:
                    self.file = _open(ntpath.join(ntpath.dirname(p), name),
                                      GENERIC_READ | GENERIC_WRITE | DELETE | WRITE_OWNER,
                                      CREATE_NEW, False, FILE_SHARE_READ)
                except OSError as exc:
                    if getattr(exc, "winerror", None) in (32, 33, 80, 183):
                        raise LockBusyError("RUN_LOCKED") from exc
                    raise LockPolicyError("lock path unavailable") from exc
                created = True
                # Elevated tokens can default new-object ownership to Administrators;
                # bind the new file to TokenUser before applying the policy check.
                user_buf, user = _current_user_sid()
                status = adv.SetSecurityInfo(self.file, 1, OWNER_SECURITY_INFORMATION, user,
                                             None, None, None)
                if status != 0:
                    raise ctypes.WinError(status)
                _security(self.file)
                payload = ("%s\n%d\n%s\n" %
                           (self.nonce, os.getpid(), time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))).encode()
                self.payload = payload
                written = wintypes.DWORD()
                _check(k32.WriteFile(self.file, ctypes.c_char_p(payload), len(payload), ctypes.byref(written), None))
                if written.value != len(payload):
                    raise LockPolicyError("lock initialization failed")
                return self
            except BaseException as operation_error:
                cleanup_error = None
                if created and self.file:
                    try:
                        class Disposition(ctypes.Structure):
                            _fields_ = [("delete", ctypes.c_ubyte)]
                        d = Disposition(True)
                        _check(k32.SetFileInformationByHandle(self.file, FILE_DISPOSITION_INFO_CLASS,
                                                              ctypes.byref(d), ctypes.sizeof(d)))
                    except BaseException as exc:
                        cleanup_error = exc
                self._close()
                if cleanup_error:
                    message = "LOCK_POLICY_INVALID; partial lock cleanup failed"
                    if isinstance(operation_error, Exception):
                        raise LockError(message) from operation_error
                    if hasattr(operation_error, "add_note"):
                        operation_error.add_note(message)
                    raise
                if not isinstance(operation_error, Exception):
                    raise
                if isinstance(operation_error, LockError):
                    raise
                if getattr(operation_error, "winerror", None) in (32, 33, 80, 183):
                    raise LockBusyError("RUN_LOCKED") from operation_error
                raise LockPolicyError("lock initialization failed") from operation_error

        def _close(self):
            if self.file:
                k32.CloseHandle(self.file)
                self.file = None
            for h in reversed(self.handles):
                k32.CloseHandle(h)
            self.handles = []

        def __exit__(self, *exc):
            cleanup_error = None
            try:
                try:
                    _check(k32.SetFilePointerEx(self.file, 0, None, 0))
                    buf = ctypes.create_string_buffer(256)
                    read = wintypes.DWORD()
                    _check(k32.ReadFile(self.file, buf, len(buf), ctypes.byref(read), None))
                    if buf.raw[:read.value] != self.payload:
                        # Do not turn an ownership mismatch into a path-based
                        # cleanup attempt: a different run may now own that
                        # pathname.  Keep the failure visible to the caller,
                        # but leave the entry untouched.
                        log.warning("RunLock ownership verification failed; skipping deletion")
                        raise LockError("RUN_LOCKED")
                    class Disposition(ctypes.Structure):
                        _fields_ = [("delete", ctypes.c_ubyte)]
                    d = Disposition(True)
                    _check(k32.SetFileInformationByHandle(self.file, FILE_DISPOSITION_INFO_CLASS,
                                                           ctypes.byref(d), ctypes.sizeof(d)))
                except OSError as error:
                    cleanup_error = error
            finally:
                self._close()
            if cleanup_error:
                message = "RUN_COMPLETED_LOCK_CLEANUP_FAILED"
                original = exc[1] if len(exc) > 1 else None
                if original is not None:
                    try:
                        setattr(original, "lock_cleanup_error", message)
                    except BaseException:
                        pass
                    try:
                        if hasattr(original, "add_note"):
                            original.add_note(message)
                    except BaseException:
                        pass
                    return False
                raise LockCleanupError(message) from cleanup_error
            return False
else:
    class RunLock:
        def __init__(self, path):
            self.path = path

        def __enter__(self):
            raise LockPolicyError("Windows NTFS operator lock required")

        def __exit__(self, *exc):
            return False
