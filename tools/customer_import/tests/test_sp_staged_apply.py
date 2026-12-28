"""Offline safety and plan tests using generated XLSX files and an in-memory transport."""
import json
import io
import tempfile
import types
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from tools.customer_import import sp_staged_apply as app


def workbook(path, rows):
    # Minimal OOXML workbook with the exact named sheet and header rows consumed by dry-run.
    ns = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
    rel = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
    package = 'http://schemas.openxmlformats.org/package/2006/relationships'
    def cell(col, row, value):
        return '<c r="%s%d" t="inlineStr"><is><t>%s</t></is></c>' % (col, row, value)
    sheet_rows = ['<row r="2"></row>', '<row r="3">%s</row>' % (cell('A', 3, '氏名') + cell('B', 3, '住所') + cell('C', 3, '営業'))]
    for idx, values in enumerate(rows, 4):
        sheet_rows.append('<row r="%d">%s</row>' % (idx, ''.join(cell(col, idx, v) for col, v in zip('ABC', values))))
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('xl/workbook.xml', '<workbook xmlns="%s" xmlns:r="%s"><sheets><sheet name="令和5年度" sheetId="1" r:id="rId1"/></sheets></workbook>' % (ns, rel))
        z.writestr('xl/_rels/workbook.xml.rels', '<Relationships xmlns="%s"><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>' % package)
        z.writestr('xl/worksheets/sheet1.xml', '<worksheet xmlns="%s"><sheetData>%s</sheetData></worksheet>' % (ns, ''.join(sheet_rows)))


class FakeTransport:
    def __init__(self):
        self.items = {"CustomersV1": [], "CustomerImportLedger": [], "Properties": [], "WorkHistory": []}
        self.calls = []
    def list_all(self, name):
        self.calls.append(('GET', name))
        return self.items[name]
    def create(self, name, fields):
        self.calls.append(('POST', name, fields))
        if name == 'CustomersV1' and (not fields.get('Title') or not fields.get('CustomerId')):
            return 400, {}, {}
        if name == 'CustomerImportLedger' and (not fields.get('Title') or not fields.get('TargetCustomerIdLookupId')):
            return 400, {}, {}
        if any(x['fields'].get('LedgerId') == fields.get('LedgerId') for x in self.items[name]) and name == 'CustomerImportLedger':
            return 409, {}, {}
        if name == 'CustomersV1' and any(x['fields'].get('CustomerId') == fields.get('CustomerId') for x in self.items[name]):
            return 409, {}, {}
        item = {'fields': dict(fields), 'id': str(len(self.items[name]) + 1), 'etag': 'e%d' % (len(self.items[name]) + 1)}
        self.items[name].append(item)
        return 201, {}, item
    def patch(self, name, item_id, fields, etag):
        self.calls.append(('PATCH', name, item_id, fields, etag))
        item = next(x for x in self.items[name] if x['id'] == item_id)
        if etag != item['etag']:
            return 412, {}, {}
        item['fields'].update(fields)
        item['etag'] = 'e%d' % (int(item['etag'][1:]) + 1)
        return 204, {}, {}
    def delete(self, name, item_id, etag):
        self.calls.append(('DELETE', name, item_id, etag))
        self.items[name] = [x for x in self.items[name] if x['id'] != item_id]
        return 204, {}, {}


def graph_transport(token='fake-token', site='example.sharepoint.com,aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa,bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb', ids=None):
    if ids is None:
        ids = {name: '%08d-%04d-%04d-%04d-%012d' % (i, 0, 0, 0, i)
               for i, name in enumerate(app.LISTS, 1)}
    with patch.dict('os.environ', {'CRM_SANDBOX_LIVE': app.LIVE}, clear=True):
        return app.UrllibGraphTransport(token, site, ids)


PII_VALUES = (
    "yamada.taro@example.test", "090-1234-5678", "09012345678", "山田太郎", "Yamada Taro", "YAMADA-TARO-20261228",
    "Bearer eyJhbGciOiJSUzI1NiJ9.synthetic", "client_secret=TOPSECRET12345", "C:\\Users\\admin\\run.csv",
    "/tmp/run_20261228.csv", "SF-IMPORT-20261228 ", "",
)


class LedgerPiiGuardTests(unittest.TestCase):
    def _cli_args(self, command, run_id):
        base = {"plan": ["plan", "--workbook", "x.xlsx", "--backup-file", "b.json", "--backup-sha256", "0" * 64],
                "apply": ["apply", "--workbook", "x.xlsx", "--backup-file", "b.json", "--backup-sha256", "0" * 64, "--execute"],
                "rollback": ["rollback", "--backup-file", "b.json", "--backup-sha256", "0" * 64, "--execute"]}
        return base[command] + ["--run-id", run_id]

    def test_cli_rejects_pii_run_id_before_any_io_with_fixed_code(self):
        for command in ("plan", "apply", "rollback"):
            for bad in PII_VALUES:
                with self.subTest(command=command, bad=bad):
                    factory = unittest.mock.Mock(side_effect=AssertionError("transport created"))
                    out, err = io.StringIO(), io.StringIO()
                    with redirect_stdout(out), unittest.mock.patch("sys.stderr", err):
                        rc = app.main(self._cli_args(command, bad), factory)
                    self.assertNotEqual(0, rc)
                    shown = out.getvalue() + err.getvalue()
                    self.assertTrue("RUN_ID_FORMAT" in shown or (not bad and "ARGUMENT_INVALID" in shown), shown)
                    if bad.strip():
                        self.assertNotIn(bad.strip(), shown)
                    factory.assert_not_called()

    def test_library_entry_points_reject_pii_run_id(self):
        for bad in PII_VALUES:
            for call in (lambda: app.build_plan("x.xlsx", {}, bad), lambda: app.apply_rows(FakeTransport(), [], bad),
                         lambda: app.rollback_run(FakeTransport(), {}, bad), lambda: app.ledger_id("C0001", bad)):
                with self.assertRaises(app.SafeError) as cm:
                    call()
                self.assertEqual("RUN_ID_FORMAT", str(cm.exception))
                self.assertNotIn(bad.strip() or "\0", str(cm.exception))

    def test_reconcile_rejects_pii_run_id_with_zero_io(self):
        for bad in PII_VALUES:
            with self.subTest(bad=bad):
                t = FakeTransport()
                with self.assertRaises(app.SafeError) as cm:
                    app.reconcile(t, bad)
                self.assertEqual("RUN_ID_FORMAT", str(cm.exception))
                self.assertNotIn(bad.strip() or "\0", str(cm.exception))
                self.assertEqual([], t.calls)

    def test_mutant_without_reconcile_run_id_check_is_killed(self):
        src = Path(app.__file__).read_text(encoding="utf-8")
        needle = "    check_run_id(run_id)  # before any list_all/I/O\n"
        self.assertEqual(1, src.count(needle))
        mutant = types.ModuleType("mutant_staged_apply")
        mutant.__file__ = app.__file__
        exec(compile(src.replace(needle, ""), "mutant_staged_apply", "exec"), mutant.__dict__)
        t = FakeTransport()
        try:
            mutant.reconcile(t, "yamada.taro@example.test")
        except Exception:
            pass
        self.assertTrue(t.calls, "mutant must perform I/O, proving the zero-I/O test detects the removed check")
        real = FakeTransport()
        with self.assertRaises(app.SafeError):
            app.reconcile(real, "yamada.taro@example.test")
        self.assertEqual([], real.calls)

    def test_every_ledger_write_path_rejects_pii_before_the_transport(self):
        t = FakeTransport()
        item = {"id": "1", "etag": "e1", "fields": {"LedgerId": "CIL-" + "A" * 32}}
        t.items["CustomerImportLedger"].append(item)
        lid = "CIL-" + "A" * 32
        good = {"Title": lid, "LedgerId": lid, "SourceRowKey": "SF:0015F00000AbCdE", "SourceRunId": "SF-IMPORT-20261228",
                "Action": "pending"}
        app.check_ledger_fields(good)
        for field in ("Title", "SourceRowKey", "SourceRunId", "Notes"):
            for bad in PII_VALUES:
                with self.subTest(field=field, bad=bad):
                    payload = dict(good, **{field: bad})
                    for call in (lambda: app._validate_payload("CustomerImportLedger", payload),
                                 lambda: app.check_ledger_fields(payload),
                                 lambda: app._update(t, "CustomerImportLedger", item, payload)):
                        with self.assertRaises(app.SafeError) as cm:
                            call()
                        self.assertTrue(str(cm.exception).startswith("LEDGER_") or str(cm.exception).startswith("PAYLOAD_"))
                        self.assertNotIn(bad.strip() or "\0", str(cm.exception))
        self.assertEqual([], [c for c in t.calls if c[0] in ("POST", "PATCH", "DELETE")])
        for bad_summary in ("yamada.taro@example.test", "TOKEN_LEAK=1"):
            with self.assertRaises(app.SafeError):
                app.check_ledger_fields({"ErrorSummary": bad_summary})


class StagedApplyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.book = self.root / 'synthetic.xlsx'
        workbook(self.book, [('合成顧客A', '富山市1-2-3', '担当A'), ('合成顧客B', '', '担当B'), ('株式会社合成', '富山市', '担当C'), ('合成顧客D', '許可外住所', '担当D')])
        self.snapshot = {"format": "customersv1-backup-v1",
                         "lists": {"CustomersV1": [], "Properties": [], "WorkHistory": []},
                         "lookup_refs": {"Properties": [], "WorkHistory": []}, "lookup_healthy": True}
        self.backup = self.root / 'backup.json'
        self.sha = app.write_snapshot(self.backup, self.snapshot)

    def test_dry_run_never_creates_transport(self):
        factory = unittest.mock.Mock(side_effect=AssertionError('created'))
        self.assertEqual(0, app.main(['apply', '--workbook', str(self.book), '--run-id', 'SF-IMPORT-20260101'], factory))
        factory.assert_not_called()

    def test_approved_crosswalk_plan_quarantines_and_allows_blank_area(self):
        plan = app.build_plan(self.book, self.snapshot, 'SF-IMPORT-20260101')
        self.assertEqual(2, plan['new'])
        self.assertEqual(2, plan['quarantined'])
        # one approved row has blank area; first row has allowed municipality
        self.assertTrue(all(x['CustomerId'].startswith('XW1-') for x in plan['candidates']))
        blank = next(x for x in plan['candidates'] if x['Area'] is None)
        self.assertIsNone(blank['CustomerStatus'])
        self.assertEqual(1, blank['ImportVersion'])

    def test_46_row_owner_approved_fixture_yields_44(self):
        path = self.root / '46.xlsx'
        rows = [('合成顧客%02d' % i, '富山市', '担当') for i in range(44)]
        rows += [('株式会社確認対象', '富山市', '担当'), ('隔離対象', '許可外住所', '担当')]
        workbook(path, rows)
        plan = app.build_plan(path, self.snapshot, 'SF-IMPORT-20260101')
        self.assertEqual((44, 2), (plan['new'], plan['quarantined']))

    def test_duplicate_source_names_are_both_quarantined_and_existing_ids_stop(self):
        path = self.root / 'dupes.xlsx'
        workbook(path, [('同一合成名', '富山市', '担当'), ('同一合成名', '富山市', '担当')])
        plan = app.build_plan(path, self.snapshot, 'SF-IMPORT-20260101')
        self.assertEqual((0, 2), (plan['new'], plan['quarantined']))
        candidate = app.build_plan(self.book, self.snapshot, 'SF-IMPORT-20260101')['candidates'][0]
        conflict_snapshot = {'lists': {'CustomersV1': [{'fields': {'CustomerId': candidate['CustomerId']}}]}}
        with self.assertRaises(app.SafeError):
            app.build_plan(self.book, conflict_snapshot, 'SF-IMPORT-20260101')

    def test_backup_fingerprint_and_ledger_id(self):
        app.validate_backup(self.backup, self.sha)
        with self.assertRaises(app.SafeError):
            app.validate_backup(self.backup, '0' * 64)
        self.assertEqual(app.ledger_id('C0001', 'CRM-APPLY-20260101'), app.ledger_id('C0001', 'CRM-APPLY-20260101'))
        self.assertNotEqual(app.ledger_id('C0001', 'CRM-APPLY-20260101'), app.ledger_id('C0002', 'CRM-APPLY-20260101'))

    def test_execute_fails_closed_without_live_gate(self):
        with patch.dict('os.environ', {}, clear=True):
            self.assertEqual(2, app.main(['apply', '--execute', '--approval', 'PO-APPROVED:x', '--backup-file', str(self.backup), '--backup-sha256', self.sha,
                                          '--workbook', str(self.book), '--run-id', 'SF-IMPORT-20260101']))

    def test_apply_stages_and_resumes_idempotently_with_limit(self):
        transport = FakeTransport()
        plan = app.build_plan(self.book, self.snapshot, 'SF-IMPORT-20260101')
        self.assertEqual({'applied': 1, 'skipped': 0, 'considered': 1},
                         app.apply_rows(transport, plan['candidates'], 'SF-IMPORT-20260101', 1))
        self.assertEqual(1, len(transport.items['CustomersV1']))
        self.assertEqual('applied', transport.items['CustomerImportLedger'][0]['fields']['Action'])
        self.assertEqual(app.ledger_id(plan['candidates'][0]['SourceRowKey'], 'SF-IMPORT-20260101'),
                         transport.items['CustomerImportLedger'][0]['fields']['Title'])
        app.apply_rows(transport, plan['candidates'], 'SF-IMPORT-20260101', 5)
        self.assertEqual(2, len(transport.items['CustomersV1']))

    def test_ledger_409_target_mutation_is_rejected(self):
        row = app.build_plan(self.book, self.snapshot, 'SF-IMPORT-20260101')['candidates'][0]
        class TargetRaceTransport(FakeTransport):
            def create(self, name, fields):
                if name == 'CustomerImportLedger':
                    self.items[name].append({'id': 'ledger-other', 'etag': 'e1', 'fields': {
                        'LedgerId': fields['LedgerId'], 'Title': fields['Title'],
                        'SourceRowKey': fields['SourceRowKey'], 'SourceRunId': fields['SourceRunId'],
                        'TargetCustomerIdLookupId': 'cust1', 'Action': 'applied'}})
                    return 409, {}, {}
                return super().create(name, fields)
        transport = TargetRaceTransport()
        transport.items['CustomersV1'].append({'id': 'cust1', 'etag': 'e1', 'fields': {'CustomerId': 'OTHER'}})
        with self.assertRaisesRegex(app.SafeError, 'LEDGER_TARGET_CONFLICT'):
            app.apply_rows(transport, [row], 'SF-IMPORT-20260101')

    def test_rerun_pair_customer_id_is_immutable_and_other_pair_is_created(self):
        row = app.build_plan(self.book, self.snapshot, 'SF-IMPORT-20260101')['candidates'][0]
        transport = FakeTransport()
        app.apply_rows(transport, [dict(row)], 'SF-IMPORT-20260101')

        # The same source/run pair and target is an idempotent skip.
        transport.calls.clear()
        self.assertEqual({'applied': 0, 'skipped': 1, 'considered': 0},
                         app.apply_rows(transport, [dict(row)], 'SF-IMPORT-20260101'))
        writes = [call for call in transport.calls if call[0] in ('POST', 'PATCH', 'MERGE')]
        self.assertEqual([], writes)

        # Changing the destination for that pair must fail before a SharePoint write.
        changed_target = dict(row, CustomerId='XW1-SYNTHETIC-NEW')
        transport.calls.clear()
        with self.assertRaisesRegex(app.SafeError, 'LEDGER_TARGET_CONFLICT'):
            app.apply_rows(transport, [changed_target], 'SF-IMPORT-20260101')
        writes = [call for call in transport.calls if call[0] in ('POST', 'PATCH', 'MERGE')]
        self.assertEqual([], writes)

        # A different pair may create its own customer and ledger rows.
        different_pair = dict(row, SourceRowKey='C0099', CustomerId='XW1-SYNTHETIC-OTHER')
        transport.calls.clear()
        result = app.apply_rows(transport, [different_pair], 'SF-IMPORT-20260101')
        self.assertEqual({'applied': 1, 'skipped': 0, 'considered': 1}, result)
        self.assertEqual(2, len([call for call in transport.calls if call[0] == 'POST']))

    def test_reconciliation_all_four_states(self):
        t = FakeTransport()
        for idx, (action, version, run, expected) in enumerate([
            ('pending', 1, 'SF-IMPORT-20260101', 'applied'), ('pending', 3, 'SF-IMPORT-20260101', 'stale')]):
            target = 'T%d' % idx
            t.items['CustomersV1'].append({'id': target, 'etag': 'e1', 'fields': {'CustomerId': target,
                'ImportVersion': version, 'RunId': run}})
            t.items['CustomerImportLedger'].append({'id': 'L%d' % idx, 'etag': 'e1', 'fields': {
                'Title': 'L%d' % idx, 'LedgerId': 'l%d' % idx, 'SourceRowKey': 'row%d' % idx,
                'SourceRunId': 'SF-IMPORT-20260101', 'TargetCustomerIdLookupId': target, 'Action': action,
                'ExpectedPriorImportVersion': 0, 'ExpectedNextImportVersion': 1}})
        app.reconcile(t, 'SF-IMPORT-20260101')
        self.assertEqual(['applied', 'stale'], [i['fields']['Action'] for i in t.items['CustomerImportLedger']])
        pending = FakeTransport()
        pending.items['CustomersV1'].append({'id': 'p', 'etag': 'e1', 'fields': {'CustomerId': 'P', 'ImportVersion': 0}})
        pending.items['CustomerImportLedger'].append({'id': 'pl', 'etag': 'e1', 'fields': {
            'Title': 'pl', 'LedgerId': 'pl', 'SourceRowKey': 'pr', 'SourceRunId': 'SF-IMPORT-20260101',
            'TargetCustomerIdLookupId': 'p', 'Action': 'pending',
            'ExpectedPriorImportVersion': 0, 'ExpectedNextImportVersion': 1}})
        with self.assertRaisesRegex(app.SafeError, 'LEDGER_PENDING_UNRESOLVED'):
            app.reconcile(pending, 'SF-IMPORT-20260101')
        self.assertEqual('pending', pending.items['CustomerImportLedger'][0]['fields']['Action'])
        conflict = FakeTransport()
        conflict.items['CustomersV1'].append({'id': 'c', 'etag': 'e', 'fields': {'CustomerId': 'C', 'ImportVersion': 1, 'RunId': 'OTHER'}})
        conflict.items['CustomerImportLedger'].append({'id': 'l', 'etag': 'e1', 'fields': {
            'Title': 'l', 'LedgerId': 'l', 'SourceRowKey': 'row', 'SourceRunId': 'SF-IMPORT-20260101',
            'TargetCustomerIdLookupId': 'c', 'Action': 'pending',
            'ExpectedPriorImportVersion': 0, 'ExpectedNextImportVersion': 1}})
        with self.assertRaises(app.SafeError):
            app.reconcile(conflict, 'SF-IMPORT-20260101')

    def test_backup_and_rollback_preserve_lookup_and_restore_existing(self):
        old = {'id': 'old', 'etag': 'e0', 'fields': {'CustomerId': 'C1', 'Title': '合成旧値', 'ImportVersion': 1}}
        snap = {'lists': {'CustomersV1': [old], 'Properties': [{'fields': {'CustomerId': 'C1'}}], 'WorkHistory': []}}
        t = FakeTransport()
        t.items['CustomersV1'] = [{'id': 'old', 'etag': 'e1', 'fields': {'CustomerId': 'C1', 'Title': '合成新値', 'ImportVersion': 2, 'RunId': 'SF-IMPORT-20260101'}}]
        t.items['Properties'] = [{'id': 'p', 'fields': {'CustomerLookupId': 'old', 'CustomerCode': 'C1'}}]
        t.items['CustomerImportLedger'] = [{'id': 'l', 'etag': 'e1', 'fields': {'SourceRunId': 'SF-IMPORT-20260101',
            'Title': 'l', 'LedgerId': 'l', 'SourceRowKey': 'row', 'TargetCustomerIdLookupId': 'old',
            'Action': 'applied', 'TargetImportVersion': 2}}]
        result = app.rollback_run(t, snap, 'SF-IMPORT-20260101')
        self.assertEqual(1, result['rolled_back'])
        self.assertEqual('合成旧値', t.items['CustomersV1'][0]['fields']['Title'])
        self.assertIsNone(t.items['CustomersV1'][0]['fields']['RunId'])
        self.assertEqual('rolled_back', t.items['CustomerImportLedger'][0]['fields']['Action'])

    def test_backup_snapshot_and_pii_free_summary_contract(self):
        t = FakeTransport()
        t.items['CustomersV1'] = [{'id': '1', 'etag': 'e', 'fields': {'CustomerId': 'TMP-1', 'Title': '個人情報名'}}]
        t.items['Properties'] = [{'fields': {'CustomerId': 'TMP-1'}}]
        snap = app.make_snapshot(t)
        self.assertTrue(snap['lookup_healthy'])
        self.assertEqual(['TMP-1'], snap['lookup_refs']['Properties'])
        summary = app.backup_summary(snap, 'a' * 64)
        self.assertNotIn('個人情報名', json.dumps(summary, ensure_ascii=False))
        self.assertEqual(1, summary['customers'])

    def test_snapshot_file_gets_hash_manifest(self):
        snap = {'format': 'customersv1-backup-v1', 'lists': {'CustomersV1': [], 'Properties': [], 'WorkHistory': []},
                'lookup_refs': {'Properties': [], 'WorkHistory': []}, 'lookup_healthy': True}
        path = self.root / 'new-backup.json'
        sha = app.write_snapshot(path, snap)
        manifest = json.loads(Path(str(path) + '.manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(sha, manifest['sha256'])
        self.assertEqual(0, manifest['customers'])

    def test_pagination_boundary_and_safe_plan_output(self):
        t = graph_transport()
        seen = []
        def page(method, url, payload=None, etag=None):
            seen.append(url)
            if len(seen) == 1:
                return 200, {}, {'value': [{'id': '1'}], '@odata.nextLink': 'https://graph.microsoft.com/v1.0/sites/example.sharepoint.com,aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa,bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb/lists/00000001-0000-0000-0000-000000000001/items?page=2'}
            return 200, {}, {'value': [{'id': '2'}]}
        t.request = page
        self.assertEqual(['1', '2'], [x['id'] for x in t.list_all('CustomersV1')])
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(0, app.main(['plan', '--workbook', str(self.book), '--run-id', 'SF-IMPORT-20260101',
                                          '--backup-file', str(self.backup), '--backup-sha256', self.sha]))
        self.assertNotIn('合成顧客A', out.getvalue())
        self.assertNotIn('富山市1-2-3', out.getvalue())
        self.assertNotIn('担当A', out.getvalue())

    def test_customer_etag_412_marks_ledger_conflict(self):
        t = FakeTransport()
        row = app.build_plan(self.book, self.snapshot, 'SF-IMPORT-20260101')['candidates'][0]
        t.items['CustomersV1'].append({'id': 'item-1', 'etag': 'v1', 'fields': {
            'CustomerId': row['CustomerId'], 'ImportVersion': 1, 'Title': 'old'}})
        row.update({'ApprovedUpdate': True, 'TargetItemId': 'item-1'})
        ledger_fields = {'LedgerId': app.ledger_id(row['SourceRowKey'], 'SF-IMPORT-20260101'), 'SourceRunId': 'SF-IMPORT-20260101',
                         'Title': 'l', 'SourceRowKey': row['SourceRowKey'], 'TargetCustomerIdLookupId': 'item-1',
                         'Action': 'failed',
                         'ExpectedPriorImportVersion': 1, 'ExpectedNextImportVersion': 2}
        t.create('CustomerImportLedger', ledger_fields)
        t.items['CustomerImportLedger'][0]['fields']['Action'] = 'failed'
        t.patch = lambda name, item_id, fields, etag: (412, {}, {}) if name == 'CustomersV1' else FakeTransport.patch(t, name, item_id, fields, etag)
        with self.assertRaises(app.SafeError):
            app.apply_rows(t, [row], 'SF-IMPORT-20260101')
        self.assertEqual('conflict', t.items['CustomerImportLedger'][0]['fields']['Action'])

    def test_missing_customer_etag_fails_before_customer_patch(self):
        t = FakeTransport()
        row = app.build_plan(self.book, self.snapshot, 'SF-IMPORT-20260101')['candidates'][0]
        t.items['CustomersV1'].append({'id': 'item-1', 'fields': {
            'CustomerId': row['CustomerId'], 'ImportVersion': 1, 'Title': 'old'}})
        row.update({'ApprovedUpdate': True, 'TargetItemId': 'item-1'})
        t.create('CustomerImportLedger', {'LedgerId': app.ledger_id(row['SourceRowKey'], 'SF-IMPORT-20260101'),
                 'SourceRunId': 'SF-IMPORT-20260101', 'Title': 'l', 'SourceRowKey': row['SourceRowKey'],
                 'TargetCustomerIdLookupId': 'item-1', 'Action': 'failed',
                 'ExpectedPriorImportVersion': 1, 'ExpectedNextImportVersion': 2})
        with self.assertRaisesRegex(app.SafeError, 'CUSTOMER_ETAG_REQUIRED'):
            app.apply_rows(t, [row], 'SF-IMPORT-20260101')
        self.assertFalse(any(call[0] == 'PATCH' and call[1] == 'CustomersV1' for call in t.calls))

    def test_missing_ledger_etag_fails_before_ledger_patch(self):
        t = FakeTransport()
        entry = {'id': 'ledger-1', 'fields': {'Action': 'failed'}}
        with self.assertRaisesRegex(app.SafeError, 'LEDGER_ETAG_REQUIRED'):
            app._update(t, 'CustomerImportLedger', entry, {'Action': 'pending'})
        self.assertFalse(any(call[0] == 'PATCH' for call in t.calls))

    def test_rollback_refuses_lookup_referenced_new_customer(self):
        t = FakeTransport()
        t.items['CustomersV1'] = [{'id': 'c', 'etag': 'e', 'fields': {'CustomerId': 'C1', 'RunId': 'SF-IMPORT-20260101', 'ImportVersion': 1}}]
        t.items['Properties'] = [{'id': 'p', 'fields': {'CustomerLookupId': 'c', 'CustomerCode': 'C1'}}]
        t.items['CustomerImportLedger'] = [{'id': 'l', 'etag': 'e', 'fields': {'SourceRunId': 'SF-IMPORT-20260101',
            'Title': 'l', 'LedgerId': 'l', 'SourceRowKey': 'row', 'TargetCustomerIdLookupId': 'c',
            'Action': 'applied', 'TargetImportVersion': 1}}]
        with self.assertRaises(app.SafeError):
            app.rollback_run(t, {'lists': {'CustomersV1': [], 'Properties': [], 'WorkHistory': []}}, 'SF-IMPORT-20260101')

    def test_live_gate_rejects_missing_pin_hash_and_token(self):
        with patch.dict('os.environ', {'CRM_SANDBOX_LIVE': app.LIVE}, clear=True):
            args = type('Args', (), {'approval': 'PO-APPROVED:test', 'pin': 'absent', 'pin_sha256': '0' * 64})
            with self.assertRaises(app.SafeError):
                app.execute_gate(args)

    def test_existing_backup_json_is_never_deleted_on_create_new_collision(self):
        target = self.root / 'protected.json'
        target.write_text('keep-existing', encoding='utf-8')
        with self.assertRaises(app.SafeError):
            app.write_snapshot(target, self.snapshot)
        self.assertEqual('keep-existing', target.read_text(encoding='utf-8'))

    def test_existing_manifest_survives_and_only_new_partial_json_is_removed(self):
        manifest = self.root / 'partial.json.manifest.json'
        manifest.write_text('keep-manifest', encoding='utf-8')
        target = self.root / 'partial.json'
        with self.assertRaises(app.SafeError):
            app.write_snapshot(target, self.snapshot)
        self.assertFalse(target.exists())
        self.assertEqual('keep-manifest', manifest.read_text(encoding='utf-8'))

    def test_customer_type_outside_choice_and_none_are_omitted_from_payload(self):
        row = {'CustomerId': 'XW1-TEST', 'Title': '合成', 'CustomerType': '未確定',
               'CustomerStatus': None, 'Area': None, 'ImportVersion': 1}
        payload = app._customer_payload(row, 1, 'SF-IMPORT-20260101')
        self.assertNotIn('CustomerType', payload)
        self.assertNotIn('CustomerStatus', payload)
        self.assertNotIn('Area', payload)
        with self.assertRaises(app.SafeError):
            app._validate_payload('CustomersV1', {'CustomerId': 'X', 'Title': 'x', 'CustomerType': '未確定'})
        with self.assertRaisesRegex(app.SafeError, 'PAYLOAD_TYPE_INVALID'):
            app._validate_payload('CustomersV1', {'CustomerId': 'X', 'Title': 'x', 'RegisteredOn': 'not-a-date'})

    def test_lookup_reference_checks_item_id_and_customer_code(self):
        customers = [{'id': '17', 'fields': {'CustomerId': 'C-1'}}]
        item_to_key, _ = app._customer_maps(customers)
        self.assertEqual(['C-1'], app._ref_ids([{'fields': {'CustomerLookupId': '17'}}], item_to_key))
        self.assertEqual(['C-1'], app._ref_ids([{'fields': {'CustomerCode': 'C-1'}}], item_to_key))
        t = FakeTransport()
        t.items['CustomersV1'] = customers
        t.items['Properties'] = [{'id': 'p', 'fields': {'CustomerLookupId': '17', 'CustomerCode': 'C-1'}}]
        snap = app.make_snapshot(t)
        self.assertTrue(snap['lookup_healthy'])
        t.items['Properties'][0]['fields']['CustomerCode'] = 'C-2'
        self.assertFalse(app.make_snapshot(t)['lookup_healthy'])

    def test_ledger_pair_duplicate_and_target_lookup_mismatch_fail_closed(self):
        customers = [{'id': '1', 'fields': {'CustomerId': 'C1'}}, {'id': '2', 'fields': {'CustomerId': 'C2'}}]
        base = {'Title': 't', 'LedgerId': 'lid', 'SourceRowKey': 'row', 'SourceRunId': 'run',
                'TargetCustomerIdLookupId': '1', 'Action': 'applied'}
        with self.assertRaisesRegex(app.SafeError, 'LEDGER_PAIR_DUPLICATE'):
            app._validate_ledger_pairs([{'fields': dict(base)}, {'fields': dict(base)}], customers)
        with self.assertRaisesRegex(app.SafeError, 'LEDGER_TARGET_INVALID'):
            app._validate_ledger_pairs([{'fields': dict(base, TargetCustomerIdLookupId='9')}], customers)

    def test_stale_entry_rebases_from_current_customer_version(self):
        row = app.build_plan(self.book, self.snapshot, 'SF-IMPORT-20260101')['candidates'][0]
        t = FakeTransport()
        t.items['CustomersV1'] = [{'id': '1', 'etag': 'e1', 'fields': {
            'CustomerId': row['CustomerId'], 'Title': 'before', 'RunId': 'SF-IMPORT-20260101', 'ImportVersion': 9}}]
        t.items['CustomerImportLedger'] = [{'id': 'l', 'etag': 'e1', 'fields': {
            'Title': 'l', 'LedgerId': app.ledger_id(row['SourceRowKey'], 'SF-IMPORT-20260101'),
            'SourceRowKey': row['SourceRowKey'], 'SourceRunId': 'SF-IMPORT-20260101', 'TargetCustomerIdLookupId': '1',
            'Action': 'stale', 'ExpectedPriorImportVersion': 1, 'ExpectedNextImportVersion': 2}}]
        result = app.apply_rows(t, [dict(row, ApprovedUpdate=True, TargetItemId='1')], 'SF-IMPORT-20260101')
        fields = t.items['CustomerImportLedger'][0]['fields']
        self.assertEqual(10, fields['ExpectedNextImportVersion'])
        self.assertEqual(10, fields['TargetImportVersion'])
        self.assertEqual(1, result['applied'])

    def test_pending_ledger_409_is_not_reconciled_or_stolen(self):
        row = app.build_plan(self.book, self.snapshot, 'SF-IMPORT-20260101')['candidates'][0]
        class RacingTransport(FakeTransport):
            def create(self, name, fields):
                if name == 'CustomerImportLedger':
                    self.items[name].append({'id': '9', 'etag': 'e1', 'fields': {
                        'Title': fields['Title'], 'LedgerId': fields['LedgerId'],
                        'SourceRowKey': fields['SourceRowKey'], 'SourceRunId': fields['SourceRunId'],
                        'TargetCustomerIdLookupId': fields['TargetCustomerIdLookupId'],
                        'Action': 'pending', 'ExpectedPriorImportVersion': 0, 'ExpectedNextImportVersion': 1}})
                    return 409, {}, {}
                return super().create(name, fields)
        t = RacingTransport()
        with self.assertRaisesRegex(app.SafeError, 'LEDGER_PENDING_CONFLICT'):
            app.apply_rows(t, [row], 'SF-IMPORT-20260101')
        self.assertEqual(1, len(t.items['CustomersV1']))
        self.assertEqual('pending', t.items['CustomerImportLedger'][0]['fields']['Action'])

    def test_failed_ledger_reuse_accepts_204_and_reuses_fresh_etags(self):
        row = app.build_plan(self.book, self.snapshot, 'SF-IMPORT-20260101')['candidates'][0]
        t = FakeTransport()
        t.items['CustomersV1'] = [{'id': '1', 'etag': 'e1', 'fields': {
            'CustomerId': row['CustomerId'], 'Title': 'old', 'ImportVersion': 1, 'RunId': 'OTHER'}}]
        t.items['CustomerImportLedger'] = [{'id': 'l', 'etag': 'e1', 'fields': {
            'Title': 'l', 'LedgerId': app.ledger_id(row['SourceRowKey'], 'SF-IMPORT-20260101'),
            'SourceRowKey': row['SourceRowKey'], 'SourceRunId': 'SF-IMPORT-20260101', 'TargetCustomerIdLookupId': '1',
            'Action': 'failed', 'ExpectedPriorImportVersion': 0, 'ExpectedNextImportVersion': 1}}]
        row.update({'ApprovedUpdate': True, 'TargetItemId': '1'})
        result = app.apply_rows(t, [row], 'SF-IMPORT-20260101')
        self.assertEqual(1, result['applied'])
        self.assertEqual('applied', t.items['CustomerImportLedger'][0]['fields']['Action'])
        self.assertEqual(2, t.items['CustomersV1'][0]['fields']['ImportVersion'])

    def test_ledger_post_409_reuses_failed_pair_and_accepts_204_patch(self):
        row = app.build_plan(self.book, self.snapshot, 'SF-IMPORT-20260101')['candidates'][0]
        class FailedRaceTransport(FakeTransport):
            def create(self, name, fields):
                if name == 'CustomerImportLedger':
                    self.items[name].append({'id': '7', 'etag': 'e1', 'fields': {
                        'Title': fields['Title'], 'LedgerId': fields['LedgerId'],
                        'SourceRowKey': fields['SourceRowKey'], 'SourceRunId': fields['SourceRunId'],
                        'TargetCustomerIdLookupId': str(fields['TargetCustomerIdLookupId']),
                        'Action': 'failed', 'ExpectedPriorImportVersion': 0, 'ExpectedNextImportVersion': 1}})
                    return 409, {}, {}
                return super().create(name, fields)
        t = FailedRaceTransport()
        result = app.apply_rows(t, [row], 'SF-IMPORT-20260101')
        self.assertEqual(1, result['applied'])
        self.assertEqual(1, t.items['CustomersV1'][0]['fields']['ImportVersion'])
        ledger = t.items['CustomerImportLedger'][0]['fields']
        self.assertEqual('applied', ledger['Action'])
        self.assertEqual(1, ledger['ExpectedNextImportVersion'])

    def test_customer_post_409_recovers_only_matching_first_version_same_run(self):
        row = app.build_plan(self.book, self.snapshot, 'SF-IMPORT-20260101')['candidates'][0]
        class CustomerRaceTransport(FakeTransport):
            def create(self, name, fields):
                if name == 'CustomersV1':
                    self.items[name].append({'id': '12', 'etag': 'e1', 'fields': {
                        'CustomerId': fields['CustomerId'], 'Title': fields['Title'],
                        'ImportVersion': 1, 'RunId': 'SF-IMPORT-20260101'}})
                    return 409, {}, {}
                return super().create(name, fields)
        t = CustomerRaceTransport()
        result = app.apply_rows(t, [row], 'SF-IMPORT-20260101')
        self.assertEqual(1, result['applied'])
        self.assertEqual(1, t.items['CustomersV1'][0]['fields']['ImportVersion'])
        self.assertEqual(12, t.items['CustomerImportLedger'][0]['fields']['TargetCustomerIdLookupId'])

    def test_execute_and_dry_run_rejected_and_ci_markers_are_checked(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(2, app.main(['apply', '--execute', '--dry-run']))
        self.assertIn('ARGUMENT_INVALID', out.getvalue())
        with patch.dict('os.environ', {'CRM_SANDBOX_LIVE': app.LIVE, 'GITHUB_ACTIONS': 'true'}, clear=True):
            args = type('Args', (), {'approval': 'PO-APPROVED:x', 'pin': 'x', 'pin_sha256': '0' * 64})
            with self.assertRaisesRegex(app.SafeError, 'LIVE_GATE_REJECTED'):
                app.execute_gate(args)

    def test_limit_and_rollback_run_id_are_required(self):
        with self.assertRaisesRegex(app.SafeError, 'ARGUMENT_INVALID'):
            app.apply_rows(FakeTransport(), [], 'SF-IMPORT-20260101', 0)
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(2, app.main(['rollback', '--execute']))
        self.assertIn('ARGUMENT_INVALID', out.getvalue())

    def test_rollback_fails_closed_on_pending_and_never_bulk_deletes_new_row(self):
        t = FakeTransport()
        t.items['CustomersV1'] = [{'id': '1', 'etag': 'e1', 'fields': {
            'CustomerId': 'C1', 'RunId': 'SF-IMPORT-20260101', 'ImportVersion': 1}}]
        t.items['CustomerImportLedger'] = [{'id': 'l', 'etag': 'e1', 'fields': {
            'Title': 'l', 'LedgerId': 'l', 'SourceRowKey': 'row', 'SourceRunId': 'SF-IMPORT-20260101',
            'TargetCustomerIdLookupId': '1', 'Action': 'pending',
            'ExpectedPriorImportVersion': 0, 'ExpectedNextImportVersion': 1}}]
        snapshot = {'lists': {'CustomersV1': [], 'Properties': [], 'WorkHistory': []}}
        with self.assertRaisesRegex(app.SafeError, 'ROLLBACK_UNRESOLVED_LEDGER'):
            app.rollback_run(t, snapshot, 'SF-IMPORT-20260101')
        t.items['CustomerImportLedger'][0]['fields']['Action'] = 'applied'
        t.items['Properties'] = []
        with self.assertRaisesRegex(app.SafeError, 'ROLLBACK_NEW_CUSTOMER_REQUIRES_MANUAL'):
            app.rollback_run(t, snapshot, 'SF-IMPORT-20260101')
        self.assertFalse(any(call[0] == 'DELETE' for call in t.calls))

    def test_rollback_preflights_new_rows_before_restoring_existing_rows(self):
        t = FakeTransport()
        t.items['CustomersV1'] = [
            {'id': '1', 'etag': 'e1', 'fields': {'CustomerId': 'C1', 'Title': 'new', 'ImportVersion': 2, 'RunId': 'SF-IMPORT-20260101'}},
            {'id': '2', 'etag': 'e1', 'fields': {'CustomerId': 'C2', 'Title': 'new2', 'ImportVersion': 1, 'RunId': 'SF-IMPORT-20260101'}}]
        t.items['CustomerImportLedger'] = [
            {'id': 'l1', 'etag': 'e1', 'fields': {'Title': 'l1', 'LedgerId': 'l1', 'SourceRowKey': 'r1',
             'SourceRunId': 'SF-IMPORT-20260101', 'TargetCustomerIdLookupId': '1', 'Action': 'applied', 'TargetImportVersion': 2}},
            {'id': 'l2', 'etag': 'e1', 'fields': {'Title': 'l2', 'LedgerId': 'l2', 'SourceRowKey': 'r2',
             'SourceRunId': 'SF-IMPORT-20260101', 'TargetCustomerIdLookupId': '2', 'Action': 'applied', 'TargetImportVersion': 1}}]
        snapshot = {'lists': {'CustomersV1': [{'id': '1', 'fields': {
            'CustomerId': 'C1', 'Title': 'old', 'ImportVersion': 1}}], 'Properties': [], 'WorkHistory': []}}
        with self.assertRaisesRegex(app.SafeError, 'ROLLBACK_NEW_CUSTOMER_REQUIRES_MANUAL'):
            app.rollback_run(t, snapshot, 'SF-IMPORT-20260101')
        self.assertEqual('new', t.items['CustomersV1'][0]['fields']['Title'])
        self.assertEqual([], [call for call in t.calls if call[0] == 'PATCH'])

    def test_backup_summary_is_generated_from_real_snapshot_without_pii(self):
        t = FakeTransport()
        t.items['CustomersV1'] = [{'id': '1', 'fields': {'CustomerId': 'TMP-1', 'Title': '合成PII'}}]
        snap = app.make_snapshot(t)
        summary = app.backup_summary(snap, 'a' * 64)
        encoded = json.dumps(summary, ensure_ascii=False)
        self.assertNotIn('合成PII', encoded)
        self.assertEqual(1, summary['existing_temporary_ids'])

    def test_graph_url_and_list_pin_guards(self):
        bad = 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa,bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb'
        with patch.dict('os.environ', {'CRM_SANDBOX_LIVE': app.LIVE}, clear=True):
            with self.assertRaisesRegex(app.SafeError, 'SITE_PIN_INVALID'):
                app.UrllibGraphTransport('token', bad, {})
        t = graph_transport()
        with self.assertRaisesRegex(app.SafeError, 'TRANSPORT_URL_INVALID'):
            t.request('GET', 'https://evil.example/v1.0', None, None)
        try:
            t.request('GET', 'https://evil.example/v1.0', None, None)
        except app.SafeError as exc:
            self.assertIsNone(exc.__cause__)
            self.assertIsNone(exc.__context__)
        t.disconnect()
        self.assertIsNone(t._token)
        self.assertFalse(any(isinstance(h, app.urllib.request.ProxyHandler)
                             for h in t._transport._opener.handlers))
        from tools.sandbox_client.graph_client import UrllibTransport
        self.assertTrue(any(isinstance(h, UrllibTransport._NoRedirect) for h in t._transport._opener.handlers))

    def test_graph_patch_and_delete_require_etags(self):
        t = graph_transport()
        with patch.object(t, 'request', side_effect=AssertionError('request must not be sent')):
            with self.assertRaisesRegex(app.SafeError, 'TRANSPORT_ETAG_REQUIRED'):
                t.patch('CustomersV1', '1', {'Title': 'synthetic'}, None)
            with self.assertRaisesRegex(app.SafeError, 'TRANSPORT_ETAG_REQUIRED'):
                t.delete('CustomersV1', '1', '')

    def test_lock_exception_codes_remain_distinguishable(self):
        from tools.sandbox_client import operator_lock
        class Busy:
            def __enter__(self):
                raise operator_lock.LockBusyError('busy')
            def __exit__(self, *args):
                return False
        with patch.object(app, 'execute_gate', return_value=(Busy(), {'url': 'https://example'})):
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(2, app.main(['backup', '--execute', '--output', str(self.root / 'x')]))
        self.assertIn('LOCK_BUSY', out.getvalue())
        class Cleanup:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                raise operator_lock.LockCleanupError('cleanup')
        with patch.object(app, 'execute_gate', return_value=(Cleanup(), {'url': 'https://example'})):
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(2, app.main(['backup', '--execute', '--output', str(self.root / 'x')]))
        self.assertIn('LOCK_CLEANUP_FAILED_ACTION_MAY_HAVE_COMPLETED', out.getvalue())

    def test_snapshot_validation_requires_format_health_and_all_lists(self):
        broken = dict(self.snapshot)
        broken['format'] = 'wrong'
        path = self.root / 'broken.json'
        path.write_text(json.dumps(broken), encoding='utf-8')
        with self.assertRaises(app.SafeError):
            app.safe_snapshot(path)

    def test_reconcile_rejects_bad_version_pair_and_duplicate_customer_key(self):
        t = FakeTransport()
        t.items['CustomersV1'] = [{'id': '1', 'etag': 'e1', 'fields': {'CustomerId': 'C1', 'ImportVersion': 5}}]
        t.items['CustomerImportLedger'] = [{'id': 'l', 'etag': 'e1', 'fields': {
            'Title': 'l', 'LedgerId': 'l', 'SourceRowKey': 'row', 'SourceRunId': 'SF-IMPORT-20260101',
            'TargetCustomerIdLookupId': '1', 'Action': 'pending',
            'ExpectedPriorImportVersion': 3, 'ExpectedNextImportVersion': 9}}]
        with self.assertRaisesRegex(app.SafeError, 'LEDGER_VERSION_INVALID'):
            app.reconcile(t, 'SF-IMPORT-20260101')
        t.items['CustomerImportLedger'] = []
        t.items['CustomersV1'].append({'id': '2', 'etag': 'e1', 'fields': {'CustomerId': 'C1', 'ImportVersion': 5}})
        with self.assertRaisesRegex(app.SafeError, 'CUSTOMER_KEY_DUPLICATE'):
            app.apply_rows(t, [], 'SF-IMPORT-20260101')

    def test_graph_site_and_list_pin_are_rechecked_with_service_identity(self):
        ids = {name: '%08d-%04d-%04d-%04d-%012d' % (i, 0, 0, 0, i)
               for i, name in enumerate(app.LISTS, 1)}
        t = graph_transport(ids=ids)
        names = {'CustomersV1': '顧客V1(検証用)', 'Properties': '物件', 'WorkHistory': '工事履歴',
                 'CustomerImportLedger': '顧客インポート照合台帳'}
        def good(method, url, payload=None, etag=None):
            if '/sites/' in url and '/lists/' not in url:
                return 200, {}, {'id': t.site_id, 'webUrl': 'https://example.sharepoint.com/sites/sandbox'}
            list_id = next(v for v in ids.values() if '/lists/' + v in url)
            key = next(k for k, v in ids.items() if v == list_id)
            return 200, {}, {'id': list_id, 'name': key, 'displayName': names[key],
                             'webUrl': 'https://example.sharepoint.com/sites/sandbox/Lists/' + key}
        t.request = good
        t.verify_site_and_lists('https://example.sharepoint.com/sites/sandbox')
        def wrong_list(method, url, payload=None, etag=None):
            status, hdr, obj = good(method, url, payload, etag)
            if '/lists/' in url:
                obj['id'] = 'ffffffff-ffff-ffff-ffff-ffffffffffff'
            return status, hdr, obj
        t.request = wrong_list
        with self.assertRaisesRegex(app.SafeError, 'LIST_PIN_MISMATCH'):
            t.verify_site_and_lists('https://example.sharepoint.com/sites/sandbox')


if __name__ == '__main__':
    unittest.main()
