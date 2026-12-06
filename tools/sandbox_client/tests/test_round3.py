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


if __name__ == "__main__":
    unittest.main(verbosity=1)
