"""Round-2 review fixes for tools/sandbox_client (offline, sockets blocked) + the reviewer's surviving mutants.

Run: python -I tools/sandbox_client/tests/test_round2.py
"""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import shutil
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(PKG))
sys.path.insert(0, str(PKG.parent / "loader"))
import graph_client as g  # noqa: E402
import loader  # noqa: E402
import run_sandbox as rs  # noqa: E402
from client import ClientError  # noqa: E402
from test_graph_client import APPROVAL, OTHER, SC, SITE, TOKEN, WEB, FakeGraph, make, total  # noqa: E402
from test_hardening import GATE, FakeOpener, FakeResp, hygiene  # noqa: E402
from test_idempotency import first_row, posts, respond_without_applying  # noqa: E402

_real_socket = socket.socket


def setUpModule():
    def blocked(*a, **k):
        raise AssertionError("network access attempted in an offline test")
    socket.socket = blocked


def tearDownModule():
    socket.socket = _real_socket


class Mutator(unittest.TestCase):
    """Builds modified COPIES of a module (the real files are never touched)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def mutant(self, filename, *pairs):
        text = (PKG / filename).read_text(encoding="utf-8")
        for old, new in pairs:
            self.assertIn(old, text, "mutation target moved; update this test: %r" % old[:50])
            text = text.replace(old, new, 1)
        path = self.tmp / ("mut_%d_%s" % (abs(hash(pairs)), filename))
        path.write_text(text, encoding="utf-8")
        spec = importlib.util.spec_from_file_location("mut_%d_%s" % (abs(hash(pairs)), filename[:-3]), path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def client(self, mod, fake, connect=True):
        schema = loader.load_schema(loader.DEFAULT_SCHEMA)[0]
        c = mod.GraphClient(mod.SiteExpectation(SITE, SC, WEB), lambda: TOKEN, schema, transport=fake, sleep=lambda s: None)
        if connect:
            c.connect(SITE)
        return c


class Alternating:
    """First answer of every request is `status` (+ Retry-After), the retry succeeds."""

    def __init__(self, status=429, retry_after="1"):
        self.status, self.ra, self.pending = status, retry_after, True
        self.n = 0

    def request(self, method, url, headers, body):
        self.n += 1
        if self.pending:
            self.pending = False
            return self.status, {"Retry-After": self.ra}, b""
        self.pending = True
        return 200, {}, b"{}"


def calls_until_error(client, n=40):
    ok = 0
    client._token = TOKEN
    for _ in range(n):
        try:
            client._call("GET", "/sites/x")
        except ClientError:
            break
        ok += 1
    return ok


# ====================================================================== reviewer mutants (surviving in ee6a004)
class SurvivingMutantsNowDie(Mutator):
    def mc(self, mod, transport):
        schema = loader.load_schema(loader.DEFAULT_SCHEMA)[0]
        return mod.GraphClient(mod.SiteExpectation(SITE, SC, WEB), lambda: TOKEN, schema, transport=transport, sleep=lambda s: None)

    def test_total_throttle_events_are_capped(self):
        real = calls_until_error(self.mc(g, Alternating(429, "1")))
        self.assertEqual(g.MAX_THROTTLE_TOTAL, real)
        mod = self.mutant("graph_client.py", ("self._throttles > MAX_THROTTLE_TOTAL", "False"))
        self.assertGreater(calls_until_error(self.mc(mod, Alternating(429, "1"))), real, "mutant has no total cap")

    def test_total_wait_budget_is_capped(self):
        real = calls_until_error(self.mc(g, Alternating(429, "100")))
        self.assertEqual(g.MAX_WAIT_SECONDS // 100, real)
        mod = self.mutant("graph_client.py", ("self._waited + wait > MAX_WAIT_SECONDS", "False"))
        self.assertGreater(calls_until_error(self.mc(mod, Alternating(429, "100"))), real, "mutant has no wait budget")

    def test_throttled_post_count_is_exactly_bounded(self):
        f = FakeGraph()
        c, _ = make(f)
        c.connect(SITE)
        r = first_row()
        respond_without_applying(f, 503, 1000)
        with self.assertRaises(ClientError) as e:
            c.create_item("CustomersV1", r["key"], r["fields"], r["lookups"], r["hash"])
        self.assertEqual("THROTTLE_BUDGET_EXHAUSTED", str(e.exception))
        self.assertEqual(1 + g.MAX_THROTTLE_RETRIES, posts(f))
        mod = self.mutant("graph_client.py", ("if throttled > MAX_THROTTLE_RETRIES:", "if throttled > 100:"))
        f2 = FakeGraph()
        c2 = self.client(mod, f2)
        respond_without_applying(f2, 503, 1000)
        try:
            c2.create_item("CustomersV1", r["key"], r["fields"], r["lookups"], r["hash"])
        except ClientError:
            pass
        self.assertGreater(posts(f2), 1 + g.MAX_THROTTLE_RETRIES, "mutant keeps re-sending")

    def test_timeout_resend_count_is_exactly_bounded(self):
        def scenario(mod):
            f = FakeGraph()
            c = self.client(mod, f) if mod is not g else make(f)[0]
            if mod is g:
                c.connect(SITE)
            r = first_row()
            real = f.request
            f.request = lambda m, u, h, b: (_ for _ in ()).throw(TimeoutError("x")) if m == "POST" else real(m, u, h, b)
            f.calls = [] if False else f.calls
            sent = {"n": 0}
            orig = f.request

            def counting(m, u, h, b):
                if m == "POST":
                    sent["n"] += 1
                return orig(m, u, h, b)
            f.request = counting
            try:
                c.create_item("CustomersV1", r["key"], r["fields"], r["lookups"], r["hash"])
            except ClientError:
                pass
            return sent["n"]
        real = scenario(g)
        self.assertEqual(1 + g.MAX_TIMEOUT_RETRIES, real)
        mod = self.mutant("graph_client.py", ("if tries > MAX_TIMEOUT_RETRIES:", "if tries > 100:"))
        self.assertGreater(scenario(mod), real, "mutant re-POSTs without a sensible cap")

    def test_create_time_duplicate_key_is_refused(self):
        r = first_row()

        def scenario(mod):
            f = FakeGraph()
            c = self.client(mod, f) if mod is not g else make(f)[0]
            if mod is g:
                c.connect(SITE)
            f.items["CustomersV1"] = [{"id": "99", "fields": dict(r["fields"], Title="someone else")}]
            try:
                c.create_item("CustomersV1", r["key"], r["fields"], r["lookups"], r["hash"])
            except ClientError as e:
                return str(e), len(f.items["CustomersV1"])
            return "created", len(f.items["CustomersV1"])
        self.assertEqual(("DUPLICATE_KEY", 1), scenario(g))
        mod = self.mutant("graph_client.py", ("        if self._find(list_name, key) is not None:\n            raise ClientError(\"DUPLICATE_KEY\")\n", ""))
        self.assertEqual(("created", 2), scenario(mod), "mutant creates a duplicate")

    def test_a_password_in_the_url_is_refused_even_with_an_empty_user(self):
        url = "https://:pw@graph.microsoft.com/v1.0/x"
        for armed in (g._ARMED,):
            op = FakeOpener(FakeResp())
            with self.assertRaises(ClientError) as e:
                g.UrllibTransport(armed=armed, opener=op).request("GET", url, {}, None)
            self.assertEqual("TRANSPORT_HOST_REFUSED", str(e.exception))
            self.assertEqual(0, op.calls)
        mod = self.mutant("graph_client.py", ("p.username or p.password", "p.username"))
        op = FakeOpener(FakeResp())
        mod.UrllibTransport(armed=mod._ARMED, opener=op).request("GET", url, {}, None)
        self.assertEqual(1, op.calls, "mutant sends a request carrying a password")

    def listed(self, mod, web):
        f = FakeGraph()
        orig = f.request

        def hook(m, u, h, b):
            st, hd, raw = orig(m, u, h, b)
            if u.split("?")[0].endswith("/lists"):
                d = json.loads(raw)
                d["value"][0]["webUrl"] = web
                raw = json.dumps(d).encode()
            return st, hd, raw
        f.request = hook
        return self.client(mod, f, connect=False) if mod is not g else make(f)[0]

    def test_list_urls_with_percent_question_or_dotdot_are_refused(self):
        cases = {"%": ('"%" in web', SITE + "/Lists/CustomersV1/%2e%2e"),
                 "?": ('"?" in web', SITE + "/Lists/CustomersV1?x=1"),
                 "..": ('".." in web', SITE + "/Lists/CustomersV1/../x")}
        for name, (needle, web) in cases.items():
            with self.subTest(check=name):
                with self.assertRaises(ClientError) as e:
                    self.listed(g, web).connect(SITE)
                self.assertEqual("LIST_OUTSIDE_SITE", str(e.exception))
                mod = self.mutant("graph_client.py", (needle, "False"))
                self.listed(mod, web).connect(SITE)          # the mutant accepts the odd list URL


# ====================================================================== the new round-2 fixes
class PinFileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.pin = self.tmp / "pin.json"

    def write(self, text):
        self.pin.write_text(text, encoding="utf-8")
        return hashlib.sha256(self.pin.read_bytes()).hexdigest()

    def test_duplicate_keys_are_rejected_even_with_a_matching_sha(self):
        text = '{"url": "%s", "site_guid": "%s", "web_guid": "%s", "web_guid": "%s"}' % (SITE, SC, WEB, OTHER)
        sha = self.write(text)
        for expected in (sha, None):
            with self.assertRaises(ClientError) as e:
                rs.read_pin(str(self.pin), expected)
            self.assertEqual("CONFIG_INVALID", str(e.exception))
        dup_other = '{"url": "%s", "url": "%s", "site_guid": "%s", "web_guid": "%s"}' % (SITE, SITE, SC, WEB)
        with self.assertRaises(ClientError):
            rs.read_pin(str(self.pin), self.write(dup_other))
        ok = self.write(json.dumps({"url": SITE, "site_guid": SC, "web_guid": WEB}))
        self.assertEqual(SITE, rs.read_pin(str(self.pin), ok)["url"])

    def test_the_duplicate_key_check_is_load_bearing(self):
        text = (PKG / "run_sandbox.py").read_text(encoding="utf-8")
        old = ', object_pairs_hook=_no_duplicate_keys)'
        self.assertIn(old, text)
        path = self.tmp / "mut_rs.py"
        path.write_text(text.replace(old, ")", 1), encoding="utf-8")
        spec = importlib.util.spec_from_file_location("mut_rs_dup", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        dup = '{"url": "%s", "site_guid": "%s", "web_guid": "%s", "web_guid": "%s"}' % (SITE, SC, WEB, OTHER)
        sha = self.write(dup)
        self.assertEqual(OTHER, mod.read_pin(str(self.pin), sha)["web_guid"], "the mutant reads last-one-wins")
        with self.assertRaises(ClientError):
            rs.read_pin(str(self.pin), sha)


class FixedCodeTests(Mutator):
    def test_non_object_items_give_a_fixed_code(self):
        for value in (["x"], [5], [None], [[1]], ["fields"]):
            with self.subTest(value=value):
                f = FakeGraph()
                c, _ = make(f)
                c.connect(SITE)
                real = f.request
                f.request = lambda m, u, h, b, _v=value, _r=real: (200, {}, json.dumps({"value": _v}).encode()) \
                    if "/items" in u and m == "GET" else _r(m, u, h, b)
                hygiene(self, c.get_row_hash, "CustomersV1", "C1001", code="RESPONSE_INVALID")
        mod = self.mutant("graph_client.py", ("        if not isinstance(vals[0], dict) or type(vals[0].get(\"id\")) is not str \\\n", "        if type(vals[0].get(\"id\")) is not str \\\n"))
        f = FakeGraph()
        c = self.client(mod, f)
        real = f.request
        f.request = lambda m, u, h, b: (200, {}, b'{"value": ["x"]}') if "/items" in u and m == "GET" else real(m, u, h, b)
        with self.assertRaises(AttributeError):
            c.get_row_hash("CustomersV1", "C1001")


class TimeoutCodeTests(Mutator):
    def setUp(self):
        super().setUp()
        self.env = mock.patch.dict(os.environ, {"CRM_GRAPH_TOKEN": TOKEN})
        self.env.start()
        self.addCleanup(self.env.stop)

    class Boom:
        def request(self, *a, **k):
            raise TimeoutError("transport")

    def run_discover(self, module):
        out = io.StringIO()
        class StubLock:
            def __init__(self, path): self.path = path
            def __enter__(self): return self
            def __exit__(self, *exc): return False
        with mock.patch.object(module, "RunLock", StubLock), \
             mock.patch.object(g, "UrllibTransport", lambda *a, **k: self.Boom()), contextlib.redirect_stdout(out):
            rc = module.main(["discover"], dict(GATE), lock_path=self.tmp / "operator.lock")
        return rc, out.getvalue().strip()

    def test_a_connection_problem_is_not_reported_as_a_configuration_problem(self):
        self.assertEqual((1, "FAIL: TRANSPORT_ERROR"), self.run_discover(rs))
        mod = self.mutant("run_sandbox.py", ("    except TimeoutError:\n        code = \"TRANSPORT_ERROR\"                 # a connection problem is not a configuration problem\n", ""))
        self.assertEqual((1, "FAIL: CONFIG_INVALID"), self.run_discover(mod))


class DeadlineTests(Mutator):
    URL = g.GRAPH_BASE + "/x"

    class Trickle:
        """Delivers one byte per read forever (finite here) and counts reads."""
        status, headers = 200, {}

        def __init__(self, n):
            self.left, self.reads = n, 0

        def read(self, size=-1):
            self.reads += 1
            if self.left <= 0:
                return b""
            self.left -= 1
            return b"x"

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def transport(self, mod, resp, deadline=5):
        ticks = {"t": 0.0}

        def clock():
            ticks["t"] += 1.0
            return ticks["t"]
        return mod.UrllibTransport(armed=mod._ARMED, opener=FakeOpener(resp), deadline=deadline, clock=clock)

    def test_a_trickling_response_hits_the_total_deadline(self):
        with self.assertRaises(TimeoutError):
            self.transport(g, self.Trickle(10000)).request("GET", self.URL, {}, None)

    def test_a_normal_response_within_the_deadline_is_fine(self):
        self.assertEqual(200, self.transport(g, FakeResp(200, b'{"a": 1}'), deadline=50).request("GET", self.URL, {}, None)[0])

    def test_the_deadline_check_is_load_bearing(self):
        mod = self.mutant("graph_client.py", ("                    if self._clock() - start > self._deadline:\n                        raise TimeoutError(\"deadline\")\n", ""))
        status, _, body = self.transport(mod, self.Trickle(50)).request("GET", self.URL, {}, None)
        self.assertEqual((200, 50), (status, len(body)), "the mutant lets a slow server hold the run")


@unittest.skip("legacy path-based lock tests replaced by test_operator_lock.py")
class RunLockTests(Mutator):
    def setUp(self):
        super().setUp()
        self.pin = self.tmp / "pin.json"
        self.pin.write_text(json.dumps({"url": SITE, "site_guid": SC, "web_guid": WEB}), encoding="utf-8")
        self.sha = hashlib.sha256(self.pin.read_bytes()).hexdigest()
        self.lock = self.tmp / "run.lock"
        self.graph = FakeGraph()
        mock.patch.object(g, "UrllibTransport", lambda *a, **k: self.graph).start()
        mock.patch.dict(os.environ, {"CRM_GRAPH_TOKEN": TOKEN}).start()
        self.addCleanup(mock.patch.stopall)

    def argv(self):
        return ["load", "--pin", str(self.pin), "--approval", APPROVAL, "--execute", "--pin-sha256", self.sha]

    def run_main(self, module=rs, lock=None):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = module.main(self.argv(), dict(GATE), lock_path=lock or self.lock)
        return rc, out.getvalue()

    def test_a_run_takes_and_releases_the_lock(self):
        rc, out = self.run_main()
        self.assertEqual(0, rc, out)
        self.assertEqual(90, total(self.graph))
        self.assertFalse(self.lock.exists(), "released after a normal run")

    def test_a_held_lock_blocks_the_run_before_any_service_call(self):
        self.lock.write_text("1\n", encoding="utf-8")
        rc, out = self.run_main()
        self.assertEqual(1, rc)
        self.assertEqual("FAIL: RUN_LOCKED", out.strip())
        self.assertEqual([], self.graph.calls)
        self.assertTrue(self.lock.exists(), "another run's lock is never removed")

    def test_two_overlapping_runs_cannot_both_write(self):
        seen = {}
        real = self.graph.request

        def second_run_during_the_first(method, url, headers, body):
            if "second" not in seen:
                seen["second"] = self.run_main()          # re-enter while the first run holds the lock
            return real(method, url, headers, body)
        self.graph.request = second_run_during_the_first
        rc, out = self.run_main()
        self.assertEqual(0, rc, out)
        self.assertEqual((1, "FAIL: RUN_LOCKED\n"), seen["second"])
        self.assertEqual(90, total(self.graph), "exactly one run seeded")
        self.assertFalse(self.lock.exists())

    def test_the_lock_is_released_after_a_failed_run_and_a_missing_directory_fails_closed(self):
        self.graph.site_id = "nojimak.sharepoint.com,%s,%s" % (SC, OTHER)      # wrong site -> run fails
        rc, _ = self.run_main()
        self.assertEqual(1, rc)
        self.assertFalse(self.lock.exists())
        rc, out = self.run_main(lock=self.tmp / "no" / "such" / "dir" / "run.lock")
        self.assertEqual((1, "FAIL: RUN_LOCKED\n"), (rc, out))

    def _install_foreign(self, kind="dir"):
        """Replace whatever sits at the lock path with another operator's NEW lock (a real lock is a non-empty directory)."""
        if os.path.islink(str(self.lock)) or self.lock.is_file():
            self.lock.unlink()
        elif self.lock.exists():
            shutil.rmtree(str(self.lock))
        if kind == "file":
            self.lock.write_text("999\nother-operator\n", encoding="utf-8")
        elif kind == "dir":
            self.lock.mkdir()
            (self.lock / "foreign-nonce").write_text("999\nother-operator\n", encoding="utf-8")
        else:                                                               # a link
            tgt = self.tmp / "link-target"
            tgt.mkdir(exist_ok=True)
            os.symlink(str(tgt), str(self.lock), target_is_directory=True)

    def _foreign_intact(self, kind):
        if kind == "file":
            return self.lock.is_file() and self.lock.read_text(encoding="utf-8") == "999\nother-operator\n"
        if kind == "dir":
            return self.lock.is_dir() and [p.name for p in self.lock.iterdir()] == ["foreign-nonce"]
        return os.path.islink(str(self.lock)) and (self.tmp / "link-target").is_dir()

    def test_a_replaced_lock_is_not_deleted_by_the_first_run(self):
        real = self.graph.request
        replaced = {}

        def replace_lock(method, url, headers, body):
            if not replaced:
                self._install_foreign("dir")                 # someone else's lock now sits there
                replaced["done"] = True
            return real(method, url, headers, body)
        self.graph.request = replace_lock
        rc, out = self.run_main()
        self.assertEqual(0, rc, out)
        self.assertTrue(self._foreign_intact("dir"), "only our own lock is released")

    def _release_with_swap_at(self, owner, name, after, kind):
        """Enter a real RunLock, then release it while a foreign lock replaces ours right before/after one primitive of
        __exit__ (os.unlink / os.rmdir). Forces every check-then-act gap to be hit."""
        swapped = []
        orig = getattr(os, name)

        def swap():
            if not swapped:
                swapped.append(True)
                self._install_foreign(kind)

        def wrapper(*a, **k):
            if not after:
                swap()
            r = orig(*a, **k)
            if after:
                swap()
            return r
        with mock.patch.object(os, name, wrapper):
            owner.__exit__(None, None, None)
        self.assertTrue(swapped, "the replacement timing was actually forced")

    def _cleanup_lock_dir(self):
        for p in list(self.tmp.glob("run.lock*")) + list(self.tmp.glob("link-target")):
            if os.path.islink(str(p)) or p.is_file():
                p.unlink()
            else:
                shutil.rmtree(str(p))

    def test_a_lock_replaced_at_any_instant_of_release_is_never_deleted(self):
        kinds = ["dir", "file"]
        for name, after in (("unlink", False), ("unlink", True), ("rmdir", False), ("rmdir", True)):
            for kind in kinds:
                label = "%s %s %s" % (kind, "after" if after else "before", name)
                with self.subTest(label):
                    self._cleanup_lock_dir()
                    owner = rs.RunLock(self.lock).__enter__()
                    self._release_with_swap_at(owner, name, after, kind)
                    self.assertTrue(self._foreign_intact(kind), label)
                    self.assertEqual([], [p.name for p in self.tmp.glob("run.lock.new.*")])
        self._cleanup_lock_dir()

    def test_a_link_swapped_in_during_release_is_neither_followed_nor_removed(self):
        probe = self.tmp / "probe-link"
        try:
            os.symlink(str(self.tmp), str(probe), target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("SKIP (visible): this account cannot create symlinks; the simulated test below covers the logic")
        probe.unlink()
        owner = rs.RunLock(self.lock).__enter__()
        self._release_with_swap_at(owner, "unlink", False, "link")
        self.assertTrue(self._foreign_intact("link"), "the link and its target are left alone")

    def test_a_link_like_path_at_rmdir_time_is_never_rmdir_ed(self):
        owner = rs.RunLock(self.lock).__enter__()
        calls = []
        with mock.patch.object(rs, "_link_like", lambda p: True), mock.patch.object(os, "rmdir", lambda p: calls.append(p)):
            owner.__exit__(None, None, None)
        self.assertEqual([], calls)
        self._cleanup_lock_dir()

    def test_the_lock_path_is_never_vacant_while_we_release_so_a_third_run_cannot_slip_in(self):
        """The old design emptied the path between 'move away' and 'restore'. Probe the path at every instant of release:
        while our lock is being torn down a new acquire must be refused; it succeeds only after release completed."""
        for name, after in (("unlink", False), ("unlink", True), ("rmdir", False)):
            with self.subTest("%s %s" % (name, "after" if after else "before")):
                self._cleanup_lock_dir()
                owner = rs.RunLock(self.lock).__enter__()
                orig, probes = getattr(os, name), []

                def probe():
                    try:
                        rs.RunLock(self.lock).__enter__()
                        probes.append("ACQUIRED")
                    except ClientError as e:
                        probes.append(str(e))

                def wrapper(*a, **k):
                    if not after:
                        probe()
                    r = orig(*a, **k)
                    if after:
                        probe()
                    return r
                with mock.patch.object(os, name, wrapper):
                    owner.__exit__(None, None, None)
                self.assertEqual(["RUN_LOCKED"], probes)
        self._cleanup_lock_dir()
        again = rs.RunLock(self.lock).__enter__()           # after a completed release the path is free again
        again.__exit__(None, None, None)
        self.assertEqual([], list(self.tmp.glob("run.lock*")))

    def test_release_of_our_own_unreplaced_lock_removes_it_and_leaves_nothing(self):
        rs.RunLock(self.lock).__enter__().__exit__(None, None, None)
        self.assertEqual([], [p.name for p in self.tmp.iterdir() if p.name.startswith("run.lock")])

    def test_acquire_publishes_a_complete_lock_in_one_rename_and_cleans_up_when_refused(self):
        self.lock.write_text("1\n", encoding="utf-8")
        with self.assertRaises(ClientError):
            rs.RunLock(self.lock).__enter__()
        self.assertEqual(["run.lock"], [p.name for p in self.tmp.iterdir() if p.name.startswith("run.lock")], "no private leftovers")
        self.lock.unlink()
        real, seen = os.rename, []

        def spy(src, dst):
            seen.append(sorted(p.name for p in Path(src).iterdir()))        # what the rename publishes is already complete
            return real(src, dst)
        with mock.patch.object(os, "rename", spy):
            rs.RunLock(self.lock).__enter__()
        self.assertEqual(1, len(seen))
        self.assertEqual(1, len(seen[0]))
        self._cleanup_lock_dir()

    def test_dry_run_and_discover_do_not_need_the_lock(self):
        self.lock.write_text("1\n", encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = rs.main(["load", "--pin", str(self.pin), "--approval", APPROVAL], {}, lock_path=self.lock)
        self.assertEqual(0, rc)

    def test_without_the_lock_two_runs_would_both_write(self):
        mod = self.mutant("run_sandbox.py", ("    with RunLock(lock_path or LOCK_PATH):            # no two live runs at once (fails closed)\n", "    if True:\n"))
        seen = {}
        real = self.graph.request

        def reenter(method, url, headers, body):
            if "second" not in seen:
                seen["second"] = self.run_main(module=mod)
            return real(method, url, headers, body)
        self.graph.request = reenter
        rc, _ = self.run_main(module=mod)
        self.assertEqual(0, seen["second"][0], "the mutant lets the second run proceed concurrently")


class PreferHeaderTests(unittest.TestCase):
    def test_no_prefer_header_is_ever_sent(self):
        f = FakeGraph()
        seen = []
        real = f.request

        def spy(method, url, headers, body):
            seen.append({k.lower() for k in headers})
            return real(method, url, headers, body)
        f.request = spy
        c, _ = make(f)
        loader_summary = loader.execute(c, SITE, APPROVAL)
        self.assertEqual(90, sum(v["created"] for v in loader_summary.values()))
        self.assertTrue(seen)
        self.assertFalse([h for h in seen if "prefer" in h], "a non-indexed filter must fail loudly, not return a partial answer")
        self.assertNotIn("HonorNonIndexed", (PKG / "graph_client.py").read_text(encoding="utf-8").split("# No ")[0])


if __name__ == "__main__":
    unittest.main(verbosity=1)
