import contextlib
import copy
import csv
import io
import json
from pathlib import Path
import tempfile
import unittest

from tools.opportunity_import import audit_property_links as m


def fixtures():
    return ([{"Id": "1", "OpportunityId": "OPP-00001", "CustomerCode": "C-1", "PropertyCode": "P-1", "PropertyId": "2", "Outcome": "失注", "Modified": "2027-01-01"},
             {"Id": "3", "OpportunityId": "OPP-00002", "CustomerCode": "C-2", "PropertyCode": "", "PropertyId": "", "Outcome": "進行中", "Modified": "2027-01-01"}],
            [{"Id": "2", "PropertyId": "P-1", "CustomerCode": "C-1", "Modified": "2027-01-01"}],
            [{"Id": "4", "WorkId": "W-1", "CustomerCode": "C-1", "PropertyCode": "P-1", "OpportunityCode": "OPP-00001", "Modified": "2027-01-01"}])


class AuditTests(unittest.TestCase):
    def test_all_outcomes_are_classified_once_and_no_mutation(self):
        data = fixtures()
        before = copy.deepcopy(data)
        rows, summary = m.audit(*data)
        self.assertEqual(data, before)
        self.assertEqual(2, len(rows))
        self.assertEqual((0, 1, 1), tuple(summary[k] for k in ("linked", "already-linked", "unmatched")))
        self.assertEqual(2, len({r["opportunity_id"] for r in rows}))

    def test_269_shape_reconciliation(self):
        opps, props, works = fixtures()
        linked = [{**opps[0], "Id": str(i + 1), "OpportunityId": f"OPP-{i:05d}"} for i in range(40)]
        missing = [{**opps[1], "Id": str(i + 100), "OpportunityId": f"OPP-{i + 100:05d}",
                    "Outcome": "失注" if i < 173 else "成約" if i < 219 else "進行中"} for i in range(229)]
        rows, summary = m.audit(linked + missing, props, works)
        self.assertEqual(269, len(rows))
        self.assertEqual(40, summary["already-linked"])
        self.assertEqual({"NO_PROPERTY_FOR_CUSTOMER": 229}, summary["unmatched_reasons"])
        self.assertEqual({"失注": 173, "成約": 46, "進行中": 10}, summary["unmatched_outcomes"])

    def test_duplicate_identifiers_abort(self):
        for index, key in ((0, "Id"), (0, "OpportunityId"), (1, "PropertyId"), (2, "WorkId")):
            data = fixtures()
            data[index].append(copy.deepcopy(data[index][0]))
            with self.assertRaises(ValueError):
                m.audit(*data)

    def test_conflicting_and_partial_existing_links_are_not_already_linked(self):
        for change in ({"PropertyCode": "P-X"}, {"PropertyId": "999"}, {"PropertyId": ""}, {"CustomerCode": "C-OTHER"}):
            data = fixtures()
            data[0][0].update(change)
            rows, summary = m.audit(*data)
            self.assertEqual(0, summary["already-linked"])
            self.assertEqual("EXISTING_LINK_CONFLICT_OR_PARTIAL", rows[0]["reason"])

    def test_unapproved_candidate_stays_unmatched(self):
        opps, props, works = fixtures()
        opps[0].update(PropertyCode="", PropertyId="")
        rows, summary = m.audit(opps, props, works)
        self.assertEqual("UNAPPROVED_DIRECT_CANDIDATE", rows[0]["reason"])
        self.assertEqual(0, summary["linked"])

    def test_existing_link_rejects_nonempty_work_conflict_but_reports_blank_work(self):
        data = fixtures()
        data[2][0]["PropertyCode"] = "P-OTHER"
        rows, summary = m.audit(*data)
        self.assertEqual("DIRECT_WORK_CANONICAL_CONFLICT", rows[0]["reason"])
        data[2][0]["PropertyCode"] = ""
        rows, summary = m.audit(*data)
        self.assertEqual("already-linked", rows[0]["status"])
        self.assertEqual(1, summary["already_linked_direct_works_missing_property_code"])

    def test_empty_customer_never_joins_empty_property_customer(self):
        data = fixtures()
        data[0][0]["CustomerCode"] = ""
        data[1][0]["CustomerCode"] = ""
        rows, summary = m.audit(*data)
        self.assertEqual("MISSING_OR_INVALID_CUSTOMER_CODE", rows[0]["reason"])

    def test_atom_parser_validates_all_columns_and_pagination(self):
        data = fixtures()[0]
        def feed(next_link="", remove=""):
            entries = "".join("<entry><content><m:properties>" + "".join(f"<d:{k}>{v}</d:{k}>" for k, v in r.items() if k != remove)
                              + "</m:properties></content></entry>" for r in data)
            return f'<feed xmlns="{m.ATOM}" xmlns:m="{m.META}" xmlns:d="{m.DATA}">{next_link}{entries}</feed>'
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "rows.xml"
            path.write_text(feed(), encoding="utf-8")
            self.assertEqual(data, m.read_snapshot(path, "opportunities"))
            for text in (feed('<link rel="next" href="https://example.invalid/next"/>'), feed(remove="Modified")):
                path.write_text(text, encoding="utf-8")
                with self.assertRaises(ValueError):
                    m.read_snapshot(path, "opportunities")

    def test_csv_missing_lookup_column_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "rows.csv"
            path.write_text("Id,OpportunityId\n1,OPP-00001\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                m.read_snapshot(path, "opportunities")

    def test_repo_output_is_refused_even_in_another_worktree(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / ".git").write_text("gitdir: elsewhere")
            with self.assertRaises(ValueError):
                m.external_output(root / "not-yet-created" / "out")

    def test_cli_writes_id_only_output_and_rejects_overwrite(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            args = []
            for kind, rows in zip(m.FIELDS, fixtures()):
                path = root / (kind + ".csv")
                with path.open("w", encoding="utf-8", newline="") as fh:
                    writer = csv.DictWriter(fh, fieldnames=m.FIELDS[kind])
                    writer.writeheader()
                    writer.writerows(rows)
                args += ["--" + kind, str(path)]
            args += ["--expected-opportunities", "2", "--expected-properties", "1", "--expected-works", "1", "--out-dir", str(root / "out")]
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(0, m.main(args))
                self.assertEqual(2, m.main(args))
            summary = json.loads((root / "out/summary.json").read_text(encoding="utf-8"))
            self.assertEqual(3, len(summary["source_sha256"]))
            self.assertNotIn("CustomerCode", (root / "out/classification.csv").read_text(encoding="utf-8-sig"))

    def test_expected_manifest_count_mismatch_does_not_create_output(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            args = []
            for kind, rows in zip(m.FIELDS, fixtures()):
                path = root / (kind + ".csv")
                with path.open("w", encoding="utf-8", newline="") as fh:
                    writer = csv.DictWriter(fh, fieldnames=m.FIELDS[kind])
                    writer.writeheader()
                    writer.writerows(rows)
                args += ["--" + kind, str(path)]
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(2, m.main(args + ["--expected-opportunities", "269", "--expected-properties", "1", "--expected-works", "1", "--out-dir", str(root / "out")]))
            self.assertFalse((root / "out").exists())

    def test_properties_and_works_truncated_csv_are_rejected(self):
        for truncated in ("properties", "works"):
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                args = []
                for kind, rows in zip(m.FIELDS, fixtures()):
                    path = root / (kind + ".csv")
                    with path.open("w", encoding="utf-8", newline="") as fh:
                        writer = csv.DictWriter(fh, fieldnames=m.FIELDS[kind])
                        writer.writeheader()
                        writer.writerows([] if kind == truncated else rows)
                    args += ["--" + kind, str(path)]
                args += ["--expected-opportunities", "2", "--expected-properties", "1", "--expected-works", "1", "--out-dir", str(root / "out")]
                with contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(2, m.main(args))
                self.assertFalse((root / "out").exists())

    def test_mixed_valid_and_conflicting_direct_works_have_explicit_reason(self):
        for bad in ({"CustomerCode": "C-OTHER", "PropertyCode": "P-1"}, {"CustomerCode": "C-1", "PropertyCode": "P-MISSING"}):
            opps, props, works = fixtures()
            opps[0].update(PropertyCode="", PropertyId="")
            works.append({**works[0], "Id": "5", "WorkId": "W-2", **bad})
            rows, summary = m.audit(opps, props, works)
            self.assertEqual("unmatched", rows[0]["status"])
            self.assertEqual("CONFLICTING_DIRECT_WORK_EVIDENCE", rows[0]["reason"])
            self.assertEqual(0, summary["linked"])


if __name__ == "__main__":
    unittest.main()
