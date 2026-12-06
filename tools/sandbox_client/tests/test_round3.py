"""Round-3 fixes for tools/sandbox_client: slow-drip deadline, lock vs symlinks, stale-lock hint.
Offline, sockets blocked.   Run: python -I tools/sandbox_client/tests/test_round3.py
"""
import contextlib
import hashlib
import io
import json
import os
import shutil
import re
import socket
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(PKG))
sys.path.insert(0, str(PKG.parent / "loader"))
import graph_client as g  # noqa: E402
import run_sandbox as rs  # noqa: E402
from client import ClientError  # noqa: E402
from test_graph_client import APPROVAL, SC, SITE, TOKEN, WEB, FakeGraph, total  # noqa: E402
from test_hardening import GATE  # noqa: E402
from test_round2 import Mutator  # noqa: E402

_real_socket = socket.socket
URL = g.GRAPH_BASE + "/x"


def setUpModule():
    def blocked(*a, **k):
        raise AssertionError("network access attempted in an offline test")
    socket.socket = blocked


def tearDownModule():
    socket.socket = _real_socket


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class Drip:
    """A response whose body arrives one byte per network operation; every operation costs `tick` seconds.
    read1(n) = ONE operation (like a single recv). read(n) = n operations (like BufferedReader.read looping)."""
    status, headers = 200, {}

    def __init__(self, clock, tick=1.0, length=None):
        self.clock, self.tick, self.length, self.served, self.ops = clock, tick, length, 0, 0

    def _byte(self):
        if self.length is not None and self.served >= self.length:
            return b""
        self.clock.now += self.tick
        self.ops += 1
        self.served += 1
        return b"x"

    def read1(self, n=-1):
        return self._byte()

    def read(self, n=-1):
        out = b""
        for _ in range(n if n > 0 else 1):
            b = self._byte()
            if not b:
                break
            out += b
        return out

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class NoRead1(Drip):
    read1 = None


class Opener:
    def __init__(self, resp, clock=None, open_cost=0.0):
        self.resp, self.clock, self.open_cost, self.timeouts = resp, clock, open_cost, []

    def open(self, req, timeout=None):
        self.timeouts.append(timeout)
        if self.clock is not None:
            self.clock.now += self.open_cost
        return self.resp


def transport(mod, opener, clock, deadline=5, timeout=30):
    return mod.UrllibTransport(armed=mod._ARMED, opener=opener, deadline=deadline, clock=clock, timeout=timeout)


# ======================================================================= (1) slow-drip deadline
class SlowDripTests(Mutator):
    def test_a_slow_drip_server_is_aborted_within_the_deadline(self):
        clk = Clock()
        resp = Drip(clk)                                   # endless, 1 s per byte
        op = Opener(resp, clk)
        with self.assertRaises(TimeoutError):
            transport(g, op, clk, deadline=5).request("GET", URL, {}, None)
        self.assertLessEqual(clk.now, 5 + 1, "aborted after at most one more operation than the deadline")
        self.assertLessEqual(resp.served, 6)

    def test_the_socket_timeout_is_capped_by_the_deadline(self):
        clk = Clock()
        op = Opener(Drip(clk, length=1), clk)
        transport(g, op, clk, deadline=5, timeout=30).request("GET", URL, {}, None)
        self.assertEqual([5], op.timeouts)
        op2 = Opener(Drip(clk, length=1), clk)
        transport(g, op2, clk, deadline=120, timeout=30).request("GET", URL, {}, None)
        self.assertEqual([30], op2.timeouts)

    def test_a_slow_connect_or_header_phase_is_cut_before_any_body_read(self):
        clk = Clock()
        resp = Drip(clk)
        op = Opener(resp, clk, open_cost=100.0)            # open() itself took 100 s
        with self.assertRaises(TimeoutError):
            transport(g, op, clk, deadline=5).request("GET", URL, {}, None)
        self.assertEqual(0, resp.ops, "no body read after the deadline already passed")

    def test_a_response_whose_last_read_was_the_slow_one_is_still_refused(self):
        clk = Clock()

        class SlowEof(Drip):
            def read1(self, n=-1):
                if self.served >= 3:
                    self.clock.now += 100.0               # the EOF read itself is slow
                    return b""
                return self._byte()
        with self.assertRaises(TimeoutError):
            transport(g, Opener(SlowEof(clk, tick=0.1), clk), clk, deadline=5).request("GET", URL, {}, None)

    def test_a_fast_response_is_accepted(self):
        clk = Clock()
        status, _, body = transport(g, Opener(Drip(clk, tick=0.01, length=100), clk), clk, deadline=5).request("GET", URL, {}, None)
        self.assertEqual((200, 100), (status, len(body)))

    def test_a_reader_without_read1_still_works_in_small_chunks(self):
        clk = Clock()
        status, _, body = transport(g, Opener(NoRead1(clk, tick=0.001, length=50), clk), clk, deadline=5).request("GET", URL, {}, None)
        self.assertEqual(50, len(body))

    # ---- mutants: each removal makes the slow drip hold the run
    def test_mutant_reading_with_a_big_read_overshoots_the_deadline(self):
        mod = self.mutant("graph_client.py", ('getattr(r, "read1", None) or r.read', "r.read"))
        clk = Clock()
        resp = Drip(clk)
        with self.assertRaises(TimeoutError):
            transport(mod, Opener(resp, clk), clk, deadline=5).request("GET", URL, {}, None)
        self.assertGreater(resp.served, 100, "the mutant sat in one big read long after the deadline")

    def test_mutant_without_the_per_iteration_check_is_not_bounded(self):
        mod = self.mutant("graph_client.py", ("                    if self._clock() - start > self._deadline:\n                        raise TimeoutError(\"deadline\")\n", ""),
                          ("                if self._clock() - start > self._deadline:      # the last read may have been the slow one\n                    raise TimeoutError(\"deadline\")\n", ""))
        clk = Clock()
        resp = Drip(clk, length=60)                       # finite so the mutant terminates
        status, _, body = transport(mod, Opener(resp, clk), clk, deadline=5).request("GET", URL, {}, None)
        self.assertEqual(60, len(body), "the mutant happily took 60 s for a 5 s budget")
        clk2 = Clock()
        with self.assertRaises(TimeoutError):
            transport(g, Opener(Drip(clk2, length=60), clk2), clk2, deadline=5).request("GET", URL, {}, None)

    def test_mutant_without_the_final_check_accepts_a_slow_last_read(self):
        mod = self.mutant("graph_client.py", ("                if self._clock() - start > self._deadline:      # the last read may have been the slow one\n                    raise TimeoutError(\"deadline\")\n", ""))
        clk = Clock()

        class SlowEof(Drip):
            def read1(self, n=-1):
                if self.served >= 3:
                    self.clock.now += 100.0
                    return b""
                return self._byte()
        status, _, body = transport(mod, Opener(SlowEof(clk, tick=0.1), clk), clk, deadline=5).request("GET", URL, {}, None)
        self.assertEqual(3, len(body))

    def test_mutant_with_the_uncapped_socket_timeout(self):
        mod = self.mutant("graph_client.py", ("timeout=min(self._timeout, self._deadline)", "timeout=self._timeout"))
        clk = Clock()
        op = Opener(Drip(clk, length=1), clk)
        transport(mod, op, clk, deadline=5, timeout=30).request("GET", URL, {}, None)
        self.assertEqual([30], op.timeouts, "the mutant lets one socket operation outlast the whole deadline")


# ======================================================================= (2)+(3) lock vs links, hint
@unittest.skip("legacy path-based lock tests replaced by test_operator_lock.py")
class LockTests(Mutator):
    def setUp(self):
        super().setUp()
        self.lock = self.tmp / "run.lock"
        self.pin = self.tmp / "pin.json"
        self.pin.write_text(json.dumps({"url": SITE, "site_guid": SC, "web_guid": WEB}), encoding="utf-8")
        self.sha = hashlib.sha256(self.pin.read_bytes()).hexdigest()
        self.graph = FakeGraph()
        mock.patch.object(g, "UrllibTransport", lambda *a, **k: self.graph).start()
        mock.patch.dict(os.environ, {"CRM_GRAPH_TOKEN": TOKEN}).start()
        self.addCleanup(mock.patch.stopall)

    def run_main(self, module=rs):
        out, err = io.StringIO(), io.StringIO()
        argv = ["load", "--pin", str(self.pin), "--approval", APPROVAL, "--execute", "--pin-sha256", self.sha]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = module.main(argv, dict(GATE), lock_path=self.lock)
        return rc, out.getvalue(), err.getvalue()

    def symlink(self, target):
        try:
            os.symlink(str(target), str(self.lock))
        except (OSError, NotImplementedError, AttributeError):
            return False
        return True

    # ---- real links (when the OS lets this user create them)
    def test_a_dangling_symlink_is_not_followed_and_blocks_the_run(self):
        target = self.tmp / "victim.txt"
        if not self.symlink(target):
            self.skipTest("SKIP (visible): this account cannot create symlinks; the simulated tests below cover the logic")
        rc, out, err = self.run_main()
        self.assertEqual((1, "FAIL: RUN_LOCKED\n"), (rc, out))
        self.assertFalse(target.exists(), "the dangling link target must not be created through the lock")
        self.assertTrue(os.path.islink(str(self.lock)), "the link itself is left alone")
        self.assertEqual([], self.graph.calls)

    def test_a_symlink_to_an_existing_file_is_not_overwritten(self):
        victim = self.tmp / "victim.txt"
        victim.write_text("keep me", encoding="utf-8")
        if not self.symlink(victim):
            self.skipTest("SKIP (visible): this account cannot create symlinks")
        rc, out, _ = self.run_main()
        self.assertEqual(1, rc)
        self.assertEqual("keep me", victim.read_text(encoding="utf-8"))
        self.assertEqual(0, total(self.graph))

    # ---- simulated (always run)
    def test_any_existing_entry_even_a_dangling_link_counts_as_locked(self):
        with mock.patch("os.path.lexists", lambda p: str(p) == str(self.lock)):
            with self.assertRaises(ClientError) as e:
                rs.RunLock(self.lock).__enter__()
        self.assertEqual("RUN_LOCKED", str(e.exception))
        self.assertFalse(self.lock.exists(), "nothing was created")

    def test_a_failed_publish_rename_fails_closed_and_leaves_no_private_directory(self):
        def refuse(src, dst):
            raise OSError("exists")
        with mock.patch("os.rename", refuse):
            with self.assertRaises(ClientError) as e:
                rs.RunLock(self.lock).__enter__()
        self.assertEqual("RUN_LOCKED", str(e.exception))
        self.assertEqual([], [p.name for p in self.tmp.iterdir() if p.name.startswith("run.lock")])

    def test_link_like_detects_symlinks_and_reparse_points(self):
        plain = self.tmp / "plain"
        plain.write_text("x", encoding="utf-8")
        self.assertFalse(rs._link_like(plain))
        fake = os.stat_result((0o120777, 0, 0, 1, 0, 0, 0, 0, 0, 0))
        with mock.patch("os.lstat", lambda p: fake):
            self.assertTrue(rs._link_like("whatever"))
        class Win:
            st_mode, st_file_attributes = 0o100644, 0x400
        with mock.patch("os.lstat", lambda p: Win()):
            self.assertTrue(rs._link_like("whatever"), "a Windows reparse point (junction/symlink)")

    def test_a_normal_lock_is_a_directory_with_one_nonce_file_with_pid_and_utc_time_and_is_released(self):
        seen = {}
        real = self.graph.request

        def peek(method, url, headers, body):
            if "lock" not in seen:
                (f,) = list(self.lock.iterdir())
                seen["lock"] = f.read_text(encoding="ascii") + f.name + "\n"
                seen["link"] = os.path.islink(str(self.lock)) or not self.lock.is_dir()
            return real(method, url, headers, body)
        self.graph.request = peek
        rc, out, _ = self.run_main()
        self.assertEqual(0, rc, out)
        pid, stamp, nonce = seen["lock"].split()
        self.assertEqual(str(os.getpid()), pid)
        self.assertRegex(stamp, r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
        self.assertRegex(nonce, r"^[0-9a-f]{32}$")
        self.assertFalse(seen["link"])
        self.assertFalse(self.lock.exists())

    def test_the_stale_lock_hint_names_pid_time_and_the_manual_recovery(self):
        self.lock.write_text("4242\n2026-11-18T01:02:03Z\n", encoding="ascii")
        rc, out, err = self.run_main()
        self.assertEqual((1, "FAIL: RUN_LOCKED\n"), (rc, out), "stdout stays one fixed code")
        for needle in ("PID", "UTC", "tasklist", "ps -p", ".sandbox_run.lock", "ACCESS_CHECKLIST", "Delete it ONLY"):
            self.assertIn(needle, err)
        self.assertNotIn(str(self.lock), err + out, "no filesystem path is printed")
        self.assertTrue(self.lock.exists(), "another run's lock is never removed")
        self.assertEqual([], self.graph.calls)

    def test_the_documented_recovery_is_in_the_checklist(self):
        text = (PKG.parents[1] / "docs" / "realclient" / "ACCESS_CHECKLIST.md").read_text(encoding="utf-8")
        for needle in (".sandbox_run.lock", "PID", "tasklist", "ps -p", "UTC"):
            self.assertIn(needle, text)

    # ---- mutants
    def test_mutant_that_removes_the_whole_lock_tree_on_release_deletes_a_foreign_lock(self):
        mod = self.mutant("run_sandbox.py", ("        mine = os.path.join(str(self.path), self._nonce)\n        try:\n            os.unlink(mine)",
                                             "        mine = os.path.join(str(self.path), self._nonce)\n        try:\n            shutil.rmtree(str(self.path)); os.unlink(mine)"),
                          ("import os\n", "import os\nimport shutil\n"))
        lock = mod.RunLock(self.lock).__enter__()
        shutil.rmtree(str(self.lock))                          # another operator's NEW lock replaces ours
        self.lock.mkdir()
        (self.lock / "foreign-nonce").write_text("999\n", encoding="ascii")
        lock.__exit__(None, None, None)
        self.assertFalse(self.lock.exists(), "the mutant deleted the foreign lock (the real code does not)")
        real = rs.RunLock(self.lock).__enter__()
        shutil.rmtree(str(self.lock))
        self.lock.mkdir()
        (self.lock / "foreign-nonce").write_text("999\n", encoding="ascii")
        real.__exit__(None, None, None)
        self.assertTrue((self.lock / "foreign-nonce").exists())

    def test_mutant_without_the_link_check_before_rmdir_removes_a_link(self):
        mod = self.mutant("run_sandbox.py", ("            if not _link_like(self.path):\n                os.rmdir(str(self.path))",
                                             "            if True:\n                os.rmdir(str(self.path))"))
        lock = mod.RunLock(self.lock).__enter__()
        calls = []
        with mock.patch.object(mod, "_link_like", lambda p: True), mock.patch("os.rmdir", lambda p: calls.append(p)):
            lock.__exit__(None, None, None)
        self.assertEqual(1, len(calls), "the mutant rmdirs a link-like path (the real code skips it)")

    def test_mutant_without_the_hint_prints_nothing_on_stderr(self):
        mod = self.mutant("run_sandbox.py", ("            print(\"HINT: \" + RUN_LOCKED_HINT, file=sys.stderr)\n", "            pass\n"))
        self.lock.write_text("4242\n", encoding="ascii")
        rc, out, err = self.run_main(module=mod)
        self.assertEqual(1, rc)
        self.assertEqual("", err, "the mutant gives the operator no recovery guidance")


if __name__ == "__main__":
    unittest.main(verbosity=1)
