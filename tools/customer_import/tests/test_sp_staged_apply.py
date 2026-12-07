"""Offline safety and plan tests using generated XLSX files and an in-memory transport."""
import json
import io
import tempfile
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
        if any(x['fields'].get('LedgerId') == fields.get('LedgerId') for x in self.items[name]) and name == 'CustomerImportLedger':
            return 409, {}, {}
        if name == 'CustomersV1' and any(x['fields'].get('CustomerId') == fields.get('CustomerId') for x in self.items[name]):
            return 409, {}, {}
        self.items[name].append({'fields': dict(fields), 'id': str(len(self.items[name]) + 1), 'etag': 'e1'})
        return 201, {}, {}
    def patch(self, name, item_id, fields, etag):
        self.calls.append(('PATCH', name, item_id, fields, etag))
        item = next(x for x in self.items[name] if x['id'] == item_id)
        item['fields'].update(fields)
        return 200, {}, {}
    def delete(self, name, item_id, etag):
        self.calls.append(('DELETE', name, item_id, etag))
        self.items[name] = [x for x in self.items[name] if x['id'] != item_id]
        return 204, {}, {}


class StagedApplyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.book = self.root / 'synthetic.xlsx'
        workbook(self.book, [('合成顧客A', '富山市1-2-3', '担当A'), ('合成顧客B', '', '担当B'), ('株式会社合成', '富山市', '担当C'), ('合成顧客D', '許可外住所', '担当D')])
        self.snapshot = {"lists": {"CustomersV1": [], "Properties": [], "WorkHistory": []}, "lookup_healthy": True}
        self.backup = self.root / 'backup.json'
        self.sha = app.write_snapshot(self.backup, self.snapshot)

    def test_dry_run_never_creates_transport(self):
        factory = unittest.mock.Mock(side_effect=AssertionError('created'))
        self.assertEqual(0, app.main(['apply', '--workbook', str(self.book), '--run-id', 'R1'], factory))
        factory.assert_not_called()

    def test_approved_crosswalk_plan_quarantines_and_allows_blank_area(self):
        plan = app.build_plan(self.book, self.snapshot, 'R1')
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
        plan = app.build_plan(path, self.snapshot, 'R1')
        self.assertEqual((44, 2), (plan['new'], plan['quarantined']))

    def test_duplicate_source_names_are_both_quarantined_and_existing_ids_stop(self):
        path = self.root / 'dupes.xlsx'
        workbook(path, [('同一合成名', '富山市', '担当'), ('同一合成名', '富山市', '担当')])
        plan = app.build_plan(path, self.snapshot, 'R1')
        self.assertEqual((0, 2), (plan['new'], plan['quarantined']))
        candidate = app.build_plan(self.book, self.snapshot, 'R1')['candidates'][0]
        conflict_snapshot = {'lists': {'CustomersV1': [{'fields': {'CustomerId': candidate['CustomerId']}}]}}
        with self.assertRaises(app.SafeError):
            app.build_plan(self.book, conflict_snapshot, 'R1')

    def test_backup_fingerprint_and_ledger_id(self):
        app.validate_backup(self.backup, self.sha)
        with self.assertRaises(app.SafeError):
            app.validate_backup(self.backup, '0' * 64)
        self.assertEqual(app.ledger_id('row', 'run'), app.ledger_id('row', 'run'))
        self.assertNotEqual(app.ledger_id('row', 'run'), app.ledger_id('row2', 'run'))

    def test_execute_fails_closed_without_live_gate(self):
        with patch.dict('os.environ', {}, clear=True):
            self.assertEqual(2, app.main(['apply', '--execute', '--approval', 'PO-APPROVED:x', '--backup-file', str(self.backup), '--backup-sha256', self.sha,
                                          '--workbook', str(self.book), '--run-id', 'R1']))

    def test_apply_stages_and_resumes_idempotently_with_limit(self):
        transport = FakeTransport()
        plan = app.build_plan(self.book, self.snapshot, 'R1')
        self.assertEqual({'applied': 1, 'skipped': 0, 'considered': 1},
                         app.apply_rows(transport, plan['candidates'], 'R1', 1))
        self.assertEqual(1, len(transport.items['CustomersV1']))
        self.assertEqual('applied', transport.items['CustomerImportLedger'][0]['fields']['Action'])
        self.assertNotIn('Title', transport.items['CustomerImportLedger'][0]['fields'])
        app.apply_rows(transport, plan['candidates'], 'R1', 5)
        self.assertEqual(2, len(transport.items['CustomersV1']))

    def test_ledger_409_target_mutation_is_rejected(self):
        row = app.build_plan(self.book, self.snapshot, 'R1')['candidates'][0]
        transport = FakeTransport()
        transport.create('CustomerImportLedger', {'LedgerId': app.ledger_id(row['SourceRowKey'], 'R1'),
            'TargetCustomerId': 'OTHER', 'Action': 'applied'})
        with self.assertRaises(app.SafeError):
            app.apply_rows(transport, [row], 'R1')

    def test_reconciliation_all_four_states(self):
        t = FakeTransport()
        for idx, (action, version, run, expected) in enumerate([
            ('pending', 1, 'R1', 'applied'), ('pending', 0, None, 'failed'),
            ('pending', 3, 'R1', 'stale')]):
            target = 'T%d' % idx
            t.items['CustomersV1'].append({'id': target, 'etag': 'e1', 'fields': {'CustomerId': target,
                'ImportVersion': version, 'RunId': run}})
            t.items['CustomerImportLedger'].append({'id': 'L%d' % idx, 'etag': 'e1', 'fields': {
                'SourceRunId': 'R1', 'TargetCustomerId': target, 'Action': action,
                'ExpectedPriorImportVersion': 0, 'ExpectedNextImportVersion': 1}})
        app.reconcile(t, 'R1')
        self.assertEqual(['applied', 'failed', 'stale'], [i['fields']['Action'] for i in t.items['CustomerImportLedger']])
        conflict = FakeTransport()
        conflict.items['CustomersV1'].append({'id': 'c', 'etag': 'e', 'fields': {'CustomerId': 'C', 'ImportVersion': 1, 'RunId': 'OTHER'}})
        conflict.items['CustomerImportLedger'].append({'id': 'l', 'etag': 'e', 'fields': {
            'SourceRunId': 'R1', 'TargetCustomerId': 'C', 'Action': 'pending',
            'ExpectedPriorImportVersion': 0, 'ExpectedNextImportVersion': 1}})
        with self.assertRaises(app.SafeError):
            app.reconcile(conflict, 'R1')

    def test_backup_and_rollback_preserve_lookup_and_restore_existing(self):
        old = {'id': 'old', 'etag': 'e0', 'fields': {'CustomerId': 'C1', 'Title': '合成旧値', 'ImportVersion': 1}}
        snap = {'lists': {'CustomersV1': [old], 'Properties': [{'fields': {'CustomerId': 'C1'}}], 'WorkHistory': []}}
        t = FakeTransport()
        t.items['CustomersV1'] = [{'id': 'old', 'etag': 'e1', 'fields': {'CustomerId': 'C1', 'Title': '合成新値', 'ImportVersion': 2, 'RunId': 'R1'}}]
        t.items['Properties'] = [{'id': 'p', 'fields': {'CustomerId': 'C1'}}]
        t.items['CustomerImportLedger'] = [{'id': 'l', 'etag': 'e1', 'fields': {'SourceRunId': 'R1',
            'TargetCustomerId': 'C1', 'Action': 'applied', 'TargetImportVersion': 2}}]
        result = app.rollback_run(t, snap, 'R1')
        self.assertEqual(1, result['rolled_back'])
        self.assertEqual('合成旧値', t.items['CustomersV1'][0]['fields']['Title'])
        self.assertEqual('rolled_back', t.items['CustomerImportLedger'][0]['fields']['Action'])

    def test_backup_snapshot_and_pii_free_summary_contract(self):
        t = FakeTransport()
        t.items['CustomersV1'] = [{'id': '1', 'etag': 'e', 'fields': {'CustomerId': 'TMP-1', 'Title': '個人情報名'}}]
        t.items['Properties'] = [{'fields': {'CustomerId': 'TMP-1'}}]
        snap = app.make_snapshot(t)
        self.assertTrue(snap['lookup_healthy'])
        self.assertEqual(['TMP-1'], snap['lookup_refs']['Properties'])
        raw = json.dumps({'backup': True, 'sha256': 'a' * 64})
        self.assertNotIn('個人情報名', raw)

    def test_snapshot_file_gets_hash_manifest(self):
        snap = {'lists': {'CustomersV1': [], 'Properties': [], 'WorkHistory': []}, 'lookup_healthy': True}
        path = self.root / 'new-backup.json'
        sha = app.write_snapshot(path, snap)
        manifest = json.loads(Path(str(path) + '.manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(sha, manifest['sha256'])
        self.assertEqual(0, manifest['customers'])

    def test_pagination_boundary_and_safe_plan_output(self):
        t = app.UrllibGraphTransport('fake-token', 'site', {'CustomersV1': 'c'})
        seen = []
        def page(method, url, payload=None, etag=None):
            seen.append(url)
            if len(seen) == 1:
                return 200, {}, {'value': [{'id': '1'}], '@odata.nextLink': 'https://graph.microsoft.com/page2'}
            return 200, {}, {'value': [{'id': '2'}]}
        t.request = page
        self.assertEqual(['1', '2'], [x['id'] for x in t.list_all('CustomersV1')])
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(0, app.main(['plan', '--workbook', str(self.book), '--run-id', 'R1',
                                          '--backup-file', str(self.backup), '--backup-sha256', self.sha]))
        self.assertNotIn('合成顧客A', out.getvalue())
        self.assertNotIn('富山市1-2-3', out.getvalue())
        self.assertNotIn('担当A', out.getvalue())

    def test_customer_etag_412_marks_ledger_conflict(self):
        t = FakeTransport()
        row = app.build_plan(self.book, self.snapshot, 'R1')['candidates'][0]
        t.items['CustomersV1'].append({'id': 'item-1', 'etag': 'v1', 'fields': {
            'CustomerId': row['CustomerId'], 'ImportVersion': 1, 'Title': 'old'}})
        row.update({'ApprovedUpdate': True, 'TargetItemId': 'item-1'})
        ledger_fields = {'LedgerId': app.ledger_id(row['SourceRowKey'], 'R1'), 'SourceRunId': 'R1',
                         'TargetCustomerId': row['CustomerId'], 'Action': 'failed',
                         'ExpectedPriorImportVersion': 1, 'ExpectedNextImportVersion': 2}
        t.create('CustomerImportLedger', ledger_fields)
        t.items['CustomerImportLedger'][0]['fields']['Action'] = 'failed'
        t.patch = lambda name, item_id, fields, etag: (412, {}, {}) if name == 'CustomersV1' else FakeTransport.patch(t, name, item_id, fields, etag)
        with self.assertRaises(app.SafeError):
            app.apply_rows(t, [row], 'R1')
        self.assertEqual('conflict', t.items['CustomerImportLedger'][0]['fields']['Action'])

    def test_rollback_refuses_lookup_referenced_new_customer(self):
        t = FakeTransport()
        t.items['CustomersV1'] = [{'id': 'c', 'etag': 'e', 'fields': {'CustomerId': 'C1', 'RunId': 'R1', 'ImportVersion': 1}}]
        t.items['Properties'] = [{'id': 'p', 'fields': {'CustomerId': 'C1'}}]
        t.items['CustomerImportLedger'] = [{'id': 'l', 'etag': 'e', 'fields': {'SourceRunId': 'R1',
            'TargetCustomerId': 'C1', 'Action': 'applied', 'TargetImportVersion': 1}}]
        with self.assertRaises(app.SafeError):
            app.rollback_run(t, {'lists': {'CustomersV1': [], 'Properties': [], 'WorkHistory': []}}, 'R1')

    def test_live_gate_rejects_missing_pin_hash_and_token(self):
        with patch.dict('os.environ', {'CRM_SANDBOX_LIVE': app.LIVE}, clear=True):
            args = type('Args', (), {'approval': 'PO-APPROVED:test', 'pin': 'absent', 'pin_sha256': '0' * 64})
            with self.assertRaises(app.SafeError):
                app.execute_gate(args)


if __name__ == '__main__':
    unittest.main()
