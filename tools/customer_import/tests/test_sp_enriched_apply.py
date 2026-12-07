"""Synthetic-only tests for enriched staged apply; no network or customer workbook."""
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from tools.customer_import import sp_enriched_apply as app
from tools.customer_import.sp_staged_apply import SafeError


def synthetic_xlsx(path, people=1, blank_area=False, vendor="株式会社架空工務店", equipment=True):
    ns = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
    rel = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
    pkg = 'http://schemas.openxmlformats.org/package/2006/relationships'
    def col_name(index):
        out = ''
        index += 1
        while index:
            index, rem = divmod(index - 1, 26)
            out = chr(65 + rem) + out
        return out
    def cell(col, row, value):
        import xml.sax.saxutils as xu
        return '<c r="%s%d" t="inlineStr"><is><t>%s</t></is></c>' % (col, row, xu.escape(value))
    headers = {0: '氏名', 1: '住所', 2: '電話番号', 3: '携帯電話', 4: '郵便番号', 5: '備考', 6: '営業',
               7: '延床面積', 8: 'UA値', 9: 'Q値', 10: 'AC換算値', 11: 'SR台数', 12: '玄関向', 13: '工法', 14: '保険', 15: '特記事項'}
    for j, trade in enumerate(app.enriched.TRADES): headers[18 + j] = trade
    headers[60] = 'キッチン'; headers[61] = '仕様'
    for index in range(62, 78): headers[index] = '未確定%d' % index
    rows = ['<row r="2">%s</row>' % (cell('BI', 2, 'キッチン') + cell('BJ', 2, '仕様')),
            '<row r="3">%s</row>' % ''.join(cell(col_name(i), 3, v) for i,v in headers.items())]
    for n in range(people):
        row = n + 4
        data = {0: '架空顧客%03d' % n, 1: '' if blank_area else '富山市1-2-3', 2: '000-000-0000',
                3: '090-0000-0000', 4: '9300000', 5: '架空メモ', 6: '担当架空', 7: '30.5坪', 8: '0.46',
                9: '2.1', 10: '4', 11: '1', 12: '南', 13: '木造', 14: '架空保険', 15: '仕様架空', 18: vendor}
        if equipment: data.update({60: '架空メーカー', 61: '架空型番'})
        rows.append('<row r="%d">%s</row>' % (row, ''.join(cell(col_name(i), row, v) for i,v in data.items())))
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('xl/workbook.xml', '<workbook xmlns="%s" xmlns:r="%s"><sheets><sheet name="令和5年度" sheetId="1" r:id="rId1"/></sheets></workbook>' % (ns, rel))
        z.writestr('xl/_rels/workbook.xml.rels', '<Relationships xmlns="%s"><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>' % pkg)
        z.writestr('xl/worksheets/sheet1.xml', '<worksheet xmlns="%s"><sheetData>%s</sheetData></worksheet>' % (ns, ''.join(rows)))


class FakeTransport:
    def __init__(self):
        self.items = {name: [] for name in app.LISTS}
        self.calls = []
    def list_all(self, name): return self.items[name]
    def create(self, name, fields):
        self.calls.append(('POST', name, fields))
        item = {'id': str(len(self.items[name])+1), 'etag': 'e1', 'fields': dict(fields)}
        self.items[name].append(item); return 201, {}, item
    def patch(self, name, item_id, fields, etag):
        self.calls.append(('PATCH', name, item_id, dict(fields), etag))
        if not etag: raise SafeError('ETAG_REQUIRED')
        item = next(i for i in self.items[name] if i['id'] == str(item_id))
        if etag != item['etag']: return 412, {}, {}
        item['fields'].update(fields); item['etag'] = 'e2'; return 204, {}, {}
    def delete(self, name, item_id, etag):
        if not etag: raise SafeError('ETAG_REQUIRED')
        self.items[name][:] = [i for i in self.items[name] if i['id'] != str(item_id)]
        return 204, {}, {}


class EnrichedApplyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.book = Path(self.tmp.name) / 'synthetic.xlsx'
        synthetic_xlsx(self.book)
        self.plan = app.build_plan(self.book, 'run-1', default_vendor_type='個人事業主')

    def test_plan_is_pii_free(self):
        output = app.render(self.plan)
        for secret in ('架空顧客', '000-000-0000', '富山市1-2-3', '架空工務店', '架空メーカー', '架空型番'):
            self.assertNotIn(secret, output)

    def test_customer_key_matches_crosswalk_algorithm(self):
        row = app.xw._convert_row(next((v for n,v in app.xw._read_rows(self.book) if n == 4)), app.xw._headers(app.xw._read_rows(self.book)))
        self.assertEqual(self.plan['customer_keys'][0], row['CustomerId'])

    def test_plan_exposes_only_opaque_key_prefixes(self):
        report = json.loads(app.render(self.plan))
        self.assertTrue(report['customer_keys'][0].startswith('XW1-'))
        self.assertTrue(report['property_keys'][0].startswith('PRW1-'))

    def test_limit_selects_customers(self):
        synthetic_xlsx(self.book, people=5)
        self.assertEqual(2, app.build_plan(self.book, 'r', limit=2)['customers'])

    def test_blank_area_is_quarantined_from_property_creation(self):
        synthetic_xlsx(self.book, blank_area=True)
        self.assertEqual(1, app.build_plan(self.book, 'r')['properties_city_missing_review'])

    def test_apply_creates_five_list_records_and_lookup_ids(self):
        t = FakeTransport(); result = app.apply_plan(t, self.plan, 'run-1', '個人事業主')
        self.assertEqual(1, result['customers_created'])
        self.assertEqual(1, result['properties_created'])
        self.assertEqual(1, result['vendors_created'])
        self.assertEqual(1, result['assignments_created'])
        self.assertEqual(1, result['equipment_created'])
        self.assertEqual('1', t.items['Properties'][0]['fields']['CustomerLookupId'].__str__())

    def test_five_existing_customers_are_etag_patched_and_ledgered(self):
        synthetic_xlsx(self.book, people=5)
        plan = app.build_plan(self.book, 'run-5', default_vendor_type='個人事業主')
        t = FakeTransport()
        for i, row in enumerate(plan['plan_rows'], 1):
            c = row['customer']
            t.items['CustomersV1'].append({'id': str(i), 'etag': 'e1', 'fields': {
                'CustomerId': c['CustomerId'], 'Title': c['Title'], 'NameNormalized': c['NameNormalized'],
                'ImportVersion': 1, 'RunId': 'prior'}})
        result = app.apply_plan(t, plan, 'run-5', '個人事業主')
        self.assertEqual(5, result['customers_updated'])
        patches = [call for call in t.calls if call[0] == 'PATCH' and call[1] == 'CustomersV1']
        self.assertEqual(5, len(patches)); self.assertTrue(all(call[4] == 'e1' for call in patches))
        self.assertEqual(['更新'] * 5, [_fields['fields']['PlannedAction'] for _fields in t.items['CustomerImportLedger']])
        self.assertEqual([(1, 2)] * 5, [(_fields['fields']['ExpectedPriorImportVersion'], _fields['fields']['ExpectedNextImportVersion']) for _fields in t.items['CustomerImportLedger']])

    def test_apply_is_idempotent_on_same_run(self):
        t = FakeTransport(); app.apply_plan(t, self.plan, 'run-1', '個人事業主')
        result = app.apply_plan(t, self.plan, 'run-1', '個人事業主')
        self.assertEqual(1, result['skipped'])

    def test_existing_customer_patch_requires_etag(self):
        key = self.plan['customer_keys'][0]
        t = FakeTransport(); t.items['CustomersV1'].append({'id':'1','fields':{'CustomerId':key,'ImportVersion':1},'etag':None})
        with self.assertRaises(SafeError): app.apply_plan(t, self.plan, 'run-1', '法人')

    def test_vendor_type_unknown_is_reviewed(self):
        synthetic_xlsx(self.book, vendor='一人親方架空')
        plan = app.build_plan(self.book, 'r')
        t = FakeTransport(); result = app.apply_plan(t, plan, 'r')
        self.assertEqual(1, result['vendor_type_review'])
        self.assertEqual(0, len(t.items['Vendors']))

    def test_vendor_type_explicit_default_allows_unknown_vendor(self):
        synthetic_xlsx(self.book, vendor='一人親方架空')
        t = FakeTransport(); app.apply_plan(t, app.build_plan(self.book, 'r'), 'r', '個人事業主')
        self.assertEqual('個人事業主', t.items['Vendors'][0]['fields']['VendorType'])

    def test_existing_virtual_customer_is_never_patched(self):
        synthetic_xlsx(self.book, people=1)
        t = FakeTransport(); t.items['CustomersV1'].append({'id':'1','fields':{'CustomerId':'C1001','ImportVersion':1},'etag':'e1'})
        self.plan['plan_rows'][0]['customer']['CustomerId'] = 'C1001'
        with self.assertRaises(SafeError): app.apply_plan(t, self.plan, 'r', '法人')

    def test_opaque_hash_deterministic(self): self.assertEqual(app.opaque('PRW1-', 'k'), app.opaque('PRW1-', 'k'))
    def test_opaque_hash_changes_by_input(self): self.assertNotEqual(app.opaque('PRW1-', 'a'), app.opaque('PRW1-', 'b'))
    def test_unknown_prefix_rejected(self):
        with self.assertRaises(SafeError): app.opaque('bad', 'x')
    def test_output_guard_rejects_extra_field(self):
        with self.assertRaises(SafeError): app.render({**{k:v for k,v in app._safe_public(self.plan).items()}, 'name':'PII'})
    def test_output_guard_rejects_pii_as_id(self):
        report = app._safe_public(self.plan); report['customer_keys'] = ['架空顧客']
        with self.assertRaises(SafeError): app.render(report)
    def test_delete_without_etag_fails_closed(self):
        with self.assertRaises(SafeError): FakeTransport().delete('CustomersV1','1',None)
    def test_plan_command_never_creates_transport(self):
        t = FakeTransport()
        self.assertEqual(0, app.main(['plan','--workbook',str(self.book),'--run-id','r'], lambda *a: t))
        self.assertEqual([], t.calls)
    def test_execute_flag_required_for_backup(self):
        self.assertEqual(2, app.main(['backup']))
    def test_ci_environment_blocks_execute(self):
        import os
        old = os.environ.get('CI'); os.environ['CI'] = 'true'
        try: self.assertEqual(2, app.main(['backup','--execute']))
        finally:
            if old is None: os.environ.pop('CI', None)
            else: os.environ['CI'] = old
    def test_unapproved_environment_blocks_execute(self):
        import os
        os.environ.pop('CRM_SANDBOX_LIVE', None)
        self.assertEqual(2, app.main(['backup','--execute']))
    def test_customer_limit_must_be_positive(self):
        self.assertEqual(2, app.main(['plan','--workbook',str(self.book),'--run-id','r','--limit','0']))
    def test_backup_integrity_requires_lookup_health(self):
        with self.assertRaises(SafeError):
            app.make_snapshot(type('Broken', (), {'list_all': lambda self, name: [{'id':'1','fields':{'CustomerLookupId':'99'}}] if name == 'Properties' else []})())


def _opaque_test(n):
    def test(self):
        key = app.opaque('EQW1-', str(n))
        self.assertRegex(key, r'^EQW1-[0-9A-F]{20}$')
    return test


for _n in range(10):
    setattr(EnrichedApplyTests, 'test_opaque_shape_%02d' % _n, _opaque_test(_n))


if __name__ == '__main__': unittest.main()
