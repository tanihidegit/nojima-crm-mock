"""compute_kpi のテスト(合成 CSV のみ・実通信なし)。"""
import contextlib
from datetime import date
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import compute_kpi as K  # noqa: E402

D = date.fromisoformat
EV_HEAD = "Timestamp,User,EventType\n"
ACT_HEAD = "Title,ActivityType,ActivityDateTime,AssignedTo,CustomerId,WorkId,DurationMinutes,Summary,NextActionDate,NextActionNote,Outcome\n"
CUS_HEAD = "Title,CustomerId,CustomerType,CustomerStatus,SalesRep,Area,RegisteredOn,LastContactOn,NameNormalized,DedupState,MergedIntoId,RunId,LastContactNote\n"
WRK_HEAD = ("Title,WorkId,Customer,CustomerCode,Property,PropertyCode,ContractCode,WorkClass,WorkType,StartDate,CompletedOn,"
            "WorkStatus,Amount,AssignedTo,Source,SalesRecordedOn,RunId,OpportunityPhase,OpportunityExpectedCloseOn,"
            "ContractStatus,ContractSignedOn,PlannerName,DesignerName,AfterServiceStatus,AfterCompletedOn\n")


def ev(ts, user, typ):
    return {"Timestamp": ts, "User": user, "EventType": typ}


def act(dt, typ, rep, cid):
    return {"ActivityDateTime": dt, "ActivityType": typ, "AssignedTo": rep, "CustomerId": cid}


def wk(cust, start, done, amount, rep, signed=""):
    return {"Customer": cust, "StartDate": start, "CompletedOn": done, "Amount": amount, "AssignedTo": rep, "ContractSignedOn": signed}


class HelperTests(unittest.TestCase):
    def test_parse_date_variants(self):
        self.assertEqual(K.parse_date("2026-07-01"), D("2026-07-01"))
        self.assertEqual(K.parse_date("2026-07-01T10:00:00"), D("2026-07-01"))
        self.assertIsNone(K.parse_date(""))
        self.assertIsNone(K.parse_date("2026-13-40"))

    def test_pct_zero_denominator_is_none(self):
        self.assertIsNone(K.pct(1, 0))
        self.assertEqual(K.pct(1, 3), 33.3)

    def test_week_start_is_monday(self):
        self.assertEqual(K.week_start(D("2026-07-05")), D("2026-06-29"))  # 日曜
        self.assertEqual(K.week_start(D("2026-07-06")), D("2026-07-06"))  # 月曜


class UsageTests(unittest.TestCase):
    def setUp(self):
        self.s, self.e = D("2026-07-01"), D("2026-07-10")
        self.events = [
            ev("2026-07-10T09:00:00", "A", "view"), ev("2026-07-10T09:05:00", "A", "customer_search"),
            ev("2026-07-10T10:00:00", "B", "card_update"), ev("2026-07-09T10:00:00", "C", "view"),
            ev("2026-07-02T10:00:00", "A", "customer_search"), ev("2026-06-30T10:00:00", "Z", "view"),
        ]

    def test_dau_last_day_counts_distinct_users(self):
        self.assertEqual(K.usage_kpis(self.events, self.s, self.e)["dau_last_day"], 2)

    def test_events_outside_period_ignored(self):
        r = K.usage_kpis(self.events, self.s, self.e)
        self.assertNotIn("Z", r["active_days_by_user"])
        self.assertEqual(r["active_users_in_period"], 3)

    def test_wau_is_last_seven_days(self):
        self.assertEqual(K.usage_kpis(self.events, self.s, self.e)["wau"], 3)
        only_old = [ev("2026-07-02T10:00:00", "A", "view")]
        self.assertEqual(K.usage_kpis(only_old, self.s, self.e)["wau"], 0)
        self.assertEqual(K.usage_kpis(only_old, self.s, self.e)["mau"], 1)

    def test_search_and_update_per_day(self):
        r = K.usage_kpis(self.events, self.s, self.e)
        self.assertEqual(r["customer_search_total"], 2)
        self.assertEqual(r["customer_search_per_day"], 0.2)
        self.assertEqual(r["card_update_per_day"], 0.1)

    def test_active_days_by_user(self):
        self.assertEqual(K.usage_kpis(self.events, self.s, self.e)["active_days_by_user"]["A"], 2)

    def test_empty_events(self):
        r = K.usage_kpis([], self.s, self.e)
        self.assertEqual((r["dau_last_day"], r["wau"], r["customer_search_total"]), (0, 0, 0))

    def test_blank_user_skipped(self):
        r = K.usage_kpis([ev("2026-07-10T09:00:00", "", "view")], self.s, self.e)
        self.assertEqual(r["active_users_in_period"], 0)


class ActivityTests(unittest.TestCase):
    def test_weekly_and_density(self):
        rows = [act("2026-07-06T09:00:00", "訪問", "A", "C1"), act("2026-07-08T09:00:00", "電話", "A", "C1"),
                act("2026-07-14T09:00:00", "商談", "B", "C2"), act("2026-08-01T09:00:00", "訪問", "B", "C3")]
        r = K.activity_kpis(rows, D("2026-07-06"), D("2026-07-19"))
        self.assertEqual(r["activity_total"], 3)
        self.assertEqual(r["activity_by_week"], {"2026-07-06": 2, "2026-07-13": 1})
        self.assertEqual(r["activity_per_week_avg"], 1.5)
        self.assertEqual(list(r["activity_density_by_customer"].items())[0], ("C1", 2))


class BusinessTests(unittest.TestCase):
    s, e = D("2026-04-01"), D("2026-06-30")

    def test_conversion_rate(self):
        acts = [act("2026-04-10T10:00:00", "商談", "A", "C1"), act("2026-04-11T10:00:00", "商談", "A", "C2"),
                act("2026-05-01T10:00:00", "契約", "A", "C1")]
        r = K.business_kpis([], [], acts, self.s, self.e)
        self.assertEqual((r["negotiation_customers"], r["contract_customers"]), (2, 1))
        self.assertEqual(r["contract_conversion_pct"], 50.0)

    def test_conversion_from_contract_signed_on(self):
        r = K.business_kpis([], [wk("C9", "", "", "", "A", signed="2026-05-01")], [], self.s, self.e)
        self.assertEqual(r["contract_conversion_pct"], 100.0)

    def test_conversion_none_when_no_funnel(self):
        self.assertIsNone(K.business_kpis([], [], [], self.s, self.e)["contract_conversion_pct"])

    def test_conversion_never_exceeds_100(self):
        acts = [act("2026-05-01T10:00:00", "契約", "A", "C1")]
        self.assertEqual(K.business_kpis([], [], acts, self.s, self.e)["contract_conversion_pct"], 100.0)

    def test_avg_duration(self):
        work = [wk("C1", "2026-04-01", "2026-04-11", "100", "A"), wk("C2", "2026-04-01", "2026-04-21", "200", "B"),
                wk("C3", "2026-04-01", "", "", "A"), wk("C4", "2026-06-01", "2026-05-01", "", "A")]
        r = K.business_kpis([], work, [], self.s, self.e)
        self.assertEqual((r["completed_works"], r["avg_duration_days"]), (2, 15.0))

    def test_avg_duration_none_when_no_completed(self):
        self.assertIsNone(K.business_kpis([], [], [], self.s, self.e)["avg_duration_days"])

    def test_rep_performance(self):
        work = [wk("C1", "2026-04-01", "2026-04-11", "1000", "A"), wk("C2", "2026-04-01", "2026-04-21", "bad", "A")]
        acts = [act("2026-05-01T10:00:00", "訪問", "A", "C1"), act("2026-05-02T10:00:00", "訪問", "B", "C2")]
        r = K.business_kpis([], work, acts, self.s, self.e)["rep_performance"]
        self.assertEqual(r["A"], {"works_completed": 2, "amount_completed": 1000, "activities": 1})
        self.assertEqual(r["B"]["activities"], 1)

    def test_customer_status_counts(self):
        cs = [{"CustomerStatus": "OB"}, {"CustomerStatus": "OB"}, {"CustomerStatus": "見込み"}]
        r = K.business_kpis(cs, [], [], self.s, self.e)
        self.assertEqual(r["customer_status_counts"], {"OB": 2, "見込み": 1})


class CliTests(unittest.TestCase):
    def _dir(self):
        tmp = tempfile.TemporaryDirectory()
        p = Path(tmp.name)
        (p / "customers.csv").write_text(CUS_HEAD + "A(架空),C1,法人,見込み,小川,草加市,2020-01-01,2026-05-01,a,通常,,,\n", encoding="utf-8-sig")
        (p / "work_history.csv").write_text(WRK_HEAD, encoding="utf-8-sig")
        (p / "activity_logs.csv").write_text(
            ACT_HEAD + "訪問(架空),商談,2026-05-01T10:00:00,小川,C1,,30,x,,,継続\n", encoding="utf-8-sig")
        (p / "events.csv").write_text(EV_HEAD + "2026-05-30T09:00:00,小川,view\n", encoding="utf-8")
        return tmp, p

    def test_compute_without_events_has_null_usage(self):
        tmp, p = self._dir()
        with tmp:
            r = K.compute(D("2026-05-01"), D("2026-05-31"), p)
        self.assertIsNone(r["usage"])
        self.assertTrue(r["meta"]["dry_run"])
        self.assertEqual(r["business"]["negotiation_customers"], 1)

    def test_compute_rejects_reversed_period(self):
        tmp, p = self._dir()
        with tmp, self.assertRaises(ValueError):
            K.compute(D("2026-06-01"), D("2026-05-01"), p)

    def test_main_writes_json_and_markdown(self):
        tmp, p = self._dir()
        with tmp:
            out_j, out_m = p / "o.json", p / "o.md"
            with contextlib.redirect_stdout(io.StringIO()):
                rc = K.main(["--from", "2026-05-01", "--to", "2026-05-31", "--sample-dir", str(p),
                             "--events", str(p / "events.csv"), "--json", str(out_j), "--md", str(out_m)])
            self.assertEqual(rc, 0)
            data = json.loads(out_j.read_text(encoding="utf-8"))
            self.assertEqual(data["usage"]["dau_last_day"], 0)
            self.assertEqual(data["usage"]["wau"], 1)
            md = out_m.read_text(encoding="utf-8")
            self.assertIn("契約転換率", md)
            self.assertIn("dry-run", md)

    def test_main_bad_date_returns_2(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(K.main(["--from", "bad", "--to", "2026-05-31"]), 2)

    def test_main_missing_dir_returns_2(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(K.main(["--from", "2026-05-01", "--to", "2026-05-31", "--sample-dir", "/nonexistent-kpi"]), 2)

    def test_markdown_without_usage_notes_unmeasured(self):
        tmp, p = self._dir()
        with tmp:
            md = K.render_markdown(K.compute(D("2026-05-01"), D("2026-05-31"), p))
        self.assertIn("未計測", md)

    def test_real_sample_runs_and_is_deterministic(self):
        a = K.compute(D("2026-04-01"), D("2026-07-31"))
        b = K.compute(D("2026-04-01"), D("2026-07-31"))
        self.assertEqual(a, b)
        self.assertGreater(a["activity"]["activity_total"], 0)

    def test_no_network_modules_imported(self):
        src = (HERE.parent / "compute_kpi.py").read_text(encoding="utf-8")
        for bad in ("urllib", "requests", "socket", "http.client"):
            self.assertNotIn("import " + bad, src)


if __name__ == "__main__":
    unittest.main()
