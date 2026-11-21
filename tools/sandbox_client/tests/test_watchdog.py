"""Issue #57 MINOR 1: the total deadline also cuts a blocked connect/header/body read (watchdog shuts the socket).
Offline, sockets blocked.   Run: python -I tools/sandbox_client/tests/test_watchdog.py
"""
import http.client
import socket
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(PKG))
sys.path.insert(0, str(PKG.parent / "loader"))
import graph_client as g  # noqa: E402

URL = g.GRAPH_BASE + "/x"


class FakeSock:
    def __init__(self, exc=None):
        self.shut, self.exc = 0, exc

    def shutdown(self, how):
        self.shut += 1
        assert how == socket.SHUT_RDWR
        if self.exc:
            raise self.exc


def wait_for(cond, limit=2.0):
    end = time.monotonic() + limit
    while time.monotonic() < end and not cond():
        time.sleep(0.01)
    return cond()


class WatchdogTest(unittest.TestCase):
    def test_fires_at_the_deadline_and_shuts_the_tracked_socket(self):
        dog, s = g._Watchdog(0.05), FakeSock()
        dog.track(s)
        self.assertTrue(wait_for(lambda: s.shut == 1))
        self.assertTrue(dog.fired)

    def test_stop_before_the_deadline_never_shuts(self):
        dog, s = g._Watchdog(0.05), FakeSock()
        dog.track(s)
        dog.stop()
        time.sleep(0.2)
        self.assertEqual(0, s.shut)
        self.assertFalse(dog.fired)

    def test_a_socket_tracked_after_the_deadline_is_shut_at_once(self):
        dog = g._Watchdog(0.01)
        self.assertTrue(wait_for(lambda: dog.fired))
        s = FakeSock()
        dog.track(s)
        self.assertEqual(1, s.shut)

    def test_a_shutdown_error_is_swallowed(self):
        dog, s = g._Watchdog(0.01), FakeSock(OSError("closed"))
        dog.track(s)
        self.assertTrue(wait_for(lambda: dog.fired and s.shut == 1))

    def test_the_https_handler_tracks_the_connected_socket(self):
        dog = g._Watchdog(60)
        self.addCleanup(dog.stop)
        s = FakeSock()
        handler = g._WatchedHTTPSHandler(lambda: dog)
        req = g.urllib.request.Request(URL)

        def fake_connect(conn):
            conn.sock = s
        with mock.patch.object(http.client.HTTPSConnection, "connect", fake_connect), \
                mock.patch.object(g.urllib.request.AbstractHTTPHandler, "do_open",
                                  lambda self, cls, r: cls("graph.microsoft.com").connect()):
            handler.https_open(req)
        self.assertEqual([s], dog._socks)

    def test_the_transport_arms_one_watchdog_per_request_and_clears_it(self):
        seen = []

        class Resp:
            status, headers = 200, {}

            def __enter__(self):
                seen.append(t._watchdog)
                return self

            def __exit__(self, *a):
                return False

            def read1(self, n=-1):
                return b""

        class Op:
            def open(self, req, timeout=None):
                return Resp()
        t = g.UrllibTransport(armed=g._ARMED, opener=Op(), deadline=5)
        t.request("GET", URL, {}, None)
        self.assertIsInstance(seen[0], g._Watchdog)
        self.assertIsNone(t._watchdog)

    def test_the_default_opener_has_the_watched_https_handler(self):
        t = g.UrllibTransport(armed=g._ARMED)
        self.assertTrue(any(isinstance(h, g._WatchedHTTPSHandler) for h in t._opener.handlers))
        self.assertFalse(any(type(h) is g.urllib.request.HTTPSHandler for h in t._opener.handlers))

    def test_the_default_transport_tracks_the_real_connection_socket_and_shuts_it_at_the_deadline(self):
        """Goes through the opener UrllibTransport really builds; only the TCP connect and the response are faked."""
        s = FakeSock()

        def fake_connect(conn):
            conn.sock = s

        def fake_getresponse(conn):
            self.assertTrue(wait_for(lambda: s.shut >= 1))      # the watchdog cut the (trickling) header read
            raise OSError("shut by watchdog")
        t = g.UrllibTransport(armed=g._ARMED, deadline=0.1)
        with mock.patch.object(http.client.HTTPSConnection, "connect", fake_connect),                 mock.patch.object(http.client.HTTPSConnection, "request", lambda conn, *a, **k: conn.connect()),                 mock.patch.object(http.client.HTTPSConnection, "getresponse", fake_getresponse),                 mock.patch.object(http.client.HTTPSConnection, "close", lambda conn: None):
            with self.assertRaises(TimeoutError):
                t.request("GET", URL, {}, None)
        self.assertEqual(1, s.shut)
        self.assertIsNone(t._watchdog)

    def test_concurrent_requests_on_one_transport_each_track_their_own_watchdog(self):
        import threading
        both_in, seen, lock = threading.Barrier(2, timeout=5), {}, threading.Lock()

        class Resp:
            status, headers = 200, {}

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read1(self, n=-1):
                return b""

        class Op:
            def open(self, req, timeout=None):
                name = threading.current_thread().name
                with lock:
                    seen[name] = [t._watchdog]
                both_in.wait()                       # both requests are in flight together
                seen[name].append(t._watchdog)
                both_in.wait()
                return Resp()
        t = g.UrllibTransport(armed=g._ARMED, opener=Op(), deadline=5)
        ths = [threading.Thread(target=t.request, args=("GET", URL, {}, None), name="r%d" % i) for i in range(2)]
        [x.start() for x in ths]
        [x.join(10) for x in ths]
        a, b = seen["r0"], seen["r1"]
        self.assertIsInstance(a[0], g._Watchdog)
        self.assertIs(a[0], a[1])
        self.assertIs(b[0], b[1])
        self.assertIsNot(a[0], b[0])
        self.assertIsNone(t._watchdog)


if __name__ == "__main__":
    unittest.main()
