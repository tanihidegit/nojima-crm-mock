"""Synthetic-only tests for enriched staged apply; no network or customer workbook."""
import json
import copy
import os
import tempfile
import unittest
import zipfile
from unittest.mock import patch
from pathlib import Path

from tools.customer_import import sp_enriched_apply as app
from tools.customer_import.sp_staged_apply import SafeError


def synthetic_xlsx(path, people=1, blank_area=False, vendor="株式会社架空工務店", equipment=True, name_prefix="架空顧客"):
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
        data = {0: '%s%03d' % (name_prefix, n), 1: '' if blank_area else '富山市1-2-3', 2: '000-000-0000',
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
        self.choices = ["法人", "個人事業主", "未確認"]
    def vendor_type_choices(self):
        self.calls.append(('CHOICES',)); return list(self.choices)
    def list_all(self, name):
        self.calls.append(('GET', name)); return self.items[name]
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
        self.calls.append(('DELETE', name, item_id, etag))
        if not etag: raise SafeError('ETAG_REQUIRED')
        self.items[name][:] = [i for i in self.items[name] if i['id'] != str(item_id)]
        return 204, {}, {}


class EnrichedApplyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.book = Path(self.tmp.name) / 'synthetic.xlsx'
        synthetic_xlsx(self.book)
        self.plan = app.build_plan(self.book, 'CRM-STAGED-20260101-01', default_vendor_type='個人事業主')

    def test_plan_is_pii_free(self):
        output = app.render(self.plan)
        for secret in ('架空顧客', '000-000-0000', '富山市1-2-3', '架空工務店', '架空メーカー', '架空型番'):
            self.assertNotIn(secret, output)

    def test_japanese_title_helpers_normalize_suffixes_and_truncate(self):
        self.assertEqual('山田 太郎様邸', app.format_residence_title('  山田　太郎様  '))
        self.assertEqual('山田 太郎様邸', app.format_residence_title('山田 太郎様邸'))
        self.assertEqual('山田 太郎様邸', app.format_residence_title('山田 太郎'))
        self.assertEqual('', app.format_residence_title('   '))
        self.assertEqual(255, len(app.format_residence_title('あ' * 300)))
        self.assertTrue(app.format_residence_title('あ' * 300).endswith('様邸'))
        long_residence = '様邸' + ('あ' * 300)
        self.assertEqual(255, len(app.format_assignment_title(long_residence, '大工', '業者')))
        self.assertEqual(255, len(app.format_equipment_title(long_residence, 'キッチン')))
        self.assertEqual('様邸 / キッチン', app.format_equipment_title('様邸', 'キッチン'))

    def test_business_id_sequence_uses_existing_maxima_and_plan_matches_apply(self):
        existing = {name: [] for name in app.LISTS}
        existing['CustomersV1'] = [{'id':str(i),'fields':{'CustomerId':f'C{i}'}} for i in range(1001,1031)]
        existing['Properties'] = [{'id':str(i),'fields':{'PropertyId':f'B{i:04d}','CustomerCode':f'C{1000+i}'}} for i in range(1,31)]
        existing['Vendors'] = [{'id':'1','fields':{'VendorId':'V0007','VendorNameNormalized':'other'}}]
        existing['SubcontractAssignments'] = [{'id':'1','fields':{'AssignmentId':'SA-0008','PropertyCode':'B0001','TradeSubcategory':'other','VendorCode':'V0007'}}]
        existing['PropertyEquipment'] = [{'id':'1','fields':{'EquipmentId':'EQ-0009','PropertyCode':'B0001','EquipmentCategory':'other'}}]
        plan = app.build_plan(self.book, 'CRM-APPLY-20260101', default_vendor_type='個人事業主', existing_lists=existing)
        self.assertEqual(['C1031'], plan['customer_keys'])
        self.assertEqual(['B0031'], plan['property_keys'])
        self.assertEqual(['V0008'], plan['vendor_keys'])
        self.assertEqual(['SA-0009'], plan['assignment_keys'])
        self.assertEqual(['EQ-0010'], plan['equipment_keys'])
        self.assertEqual('C1031', plan['plan_rows'][0]['customer']['CustomerId'])
        t=FakeTransport(); t.items={name:list(items) for name,items in existing.items()}
        app.apply_plan(t,plan,'CRM-APPLY-20260101','個人事業主')
        self.assertEqual(plan['customer_keys'], sorted(x['fields']['CustomerId'] for x in t.items['CustomersV1'] if x['fields'].get('CustomerId')=='C1031'))
        self.assertEqual(plan['property_keys'], sorted(x['fields']['PropertyId'] for x in t.items['Properties'] if x['fields'].get('PropertyId')=='B0031'))
        self.assertEqual(plan['vendor_keys'], sorted(x['fields']['VendorId'] for x in t.items['Vendors'] if x['fields'].get('VendorId')=='V0008'))
        self.assertEqual(plan['assignment_keys'], sorted(x['fields']['AssignmentId'] for x in t.items['SubcontractAssignments'] if x['fields'].get('AssignmentId')=='SA-0009'))
        self.assertEqual(plan['equipment_keys'], sorted(x['fields']['EquipmentId'] for x in t.items['PropertyEquipment'] if x['fields'].get('EquipmentId')=='EQ-0010'))

    def test_customer_source_row_key_ledger_reuses_customer_across_runs(self):
        t=FakeTransport(); app.apply_plan(t,self.plan,'CRM-STAGED-20260101-01','個人事業主')
        customer=t.items['CustomersV1'][0]
        source=self.plan['plan_rows'][0]['customer']['SourceRowKey']
        self.assertTrue(any(x['fields']['SourceRowKey']==source and x['fields']['Action']=='applied' for x in t.items['CustomerImportLedger']))
        second=app.build_plan(self.book,'CRM-STAGED-20260101-02',default_vendor_type='個人事業主',existing_lists=t.items)
        self.assertEqual('C1001',second['customer_keys'][0])
        result=app.apply_plan(t,second,'CRM-STAGED-20260101-02','個人事業主')
        self.assertEqual(1,len(t.items['CustomersV1']))
        self.assertEqual(customer['id'],str(t.items['CustomerImportLedger'][-1]['fields']['TargetCustomerIdLookupId']))
        self.assertEqual(1,result['skipped'])

    def test_multiple_vendors_get_consistent_plan_and_apply_ids(self):
        synthetic_xlsx(self.book, vendor='株式会社架空A/株式会社架空B')
        plan=app.build_plan(self.book,'CRM-APPLY-20260102',default_vendor_type='法人')
        self.assertEqual(['V0001','V0002'],plan['vendor_keys'])
        self.assertEqual(['SA-0001','SA-0002'],plan['assignment_keys'])
        rows=plan['plan_rows'][0]
        self.assertTrue(all(row['Title'].endswith(('株式会社架空A','株式会社架空B')) for row in rows['assignment_rows']))
        t=FakeTransport(); app.apply_plan(t,plan,'CRM-APPLY-20260102','法人')
        self.assertEqual(plan['vendor_keys'],sorted(i['fields']['VendorId'] for i in t.items['Vendors']))
        self.assertEqual(plan['assignment_keys'],sorted(i['fields']['AssignmentId'] for i in t.items['SubcontractAssignments']))

    def test_existing_vendor_is_reused_without_default_type_on_second_run(self):
        synthetic_xlsx(self.book, vendor='一人親方架空')
        t=FakeTransport()
        first=app.build_plan(self.book,'CRM-APPLY-20260103',default_vendor_type='個人事業主')
        app.apply_plan(t,first,'CRM-APPLY-20260103','個人事業主')
        second=app.build_plan(self.book,'CRM-APPLY-20260104',existing_lists=t.items)
        self.assertEqual(1,second['assignments'])
        result=app.apply_plan(t,second,'CRM-APPLY-20260104')
        self.assertEqual(0,result['vendor_type_review'])
        self.assertEqual(1,len(t.items['Vendors']))

    def test_existing_unincorporated_vendor_and_new_corporate_vendor_preflight(self):
        synthetic_xlsx(self.book, people=1, vendor='一人親方架空')
        t=FakeTransport()
        first=app.build_plan(self.book,'CRM-APPLY-20260103',default_vendor_type='個人事業主')
        app.apply_plan(t,first,'CRM-APPLY-20260103','個人事業主')
        synthetic_xlsx(self.book, people=1, vendor='一人親方架空/株式会社新規法人', name_prefix='新規顧客')
        second=app.build_plan(self.book,'CRM-APPLY-20260104',existing_lists=t.items)
        self.assertEqual(['V0001','V0002'],second['vendor_keys'])
        self.assertEqual(['SA-0002','SA-0003'],second['assignment_keys'])
        result=app.apply_plan(t,second,'CRM-APPLY-20260104')
        self.assertEqual(1,result['customers_created'])
        self.assertEqual(1,result['vendors_created'])
        self.assertEqual(2,result['assignments_created'])

    def test_unresolved_vendor_count_is_distinct_names(self):
        synthetic_xlsx(self.book, vendor='架空A/架空B/架空C')
        plan=app.build_plan(self.book,'CRM-APPLY-20260105')
        self.assertEqual(3,plan['vendor_type_review'])
        result=app.apply_plan(FakeTransport(),plan,'CRM-APPLY-20260105')
        self.assertEqual(3,result['vendor_type_review'])

    def test_unrelated_customer_with_multiple_properties_does_not_block_plan_or_apply(self):
        existing={name:[] for name in app.LISTS}
        existing['CustomersV1'].append({'id':'4','fields':{'CustomerId':'C1004','RunId':None}})
        existing['Properties'].extend([
            {'id':'4','fields':{'PropertyId':'B0004','CustomerCode':'C1004','RunId':None}},
            {'id':'5','fields':{'PropertyId':'B0005','CustomerCode':'C1004','RunId':None}}])
        plan=app.build_plan(self.book,'CRM-APPLY-20260106',default_vendor_type='個人事業主',existing_lists=existing)
        t=FakeTransport(); t.items={n:list(items) for n,items in existing.items()}
        app.apply_plan(t,plan,'CRM-APPLY-20260106','個人事業主')
        self.assertEqual({'B0004','B0005','B0006'},{item['fields']['PropertyId'] for item in t.items['Properties']})

    def test_failed_ledger_row_is_rejected_before_any_write(self):
        t=FakeTransport()
        key=self.plan['plan_rows'][0]['customer']['SourceRowKey']
        t.items['CustomerImportLedger'].append({'id':'9','fields':{'LedgerId':'CIL-'+'A'*32,'SourceRowKey':key,'Action':'failed'}})
        with self.assertRaisesRegex(SafeError,'LEDGER_FAILED_UNRESOLVED'):
            app.build_plan(self.book,'CRM-STAGED-20260101-01',default_vendor_type='個人事業主',existing_lists=t.items)
        with self.assertRaisesRegex(SafeError,'LEDGER_FAILED_UNRESOLVED'):
            app.apply_plan(t,self.plan,'CRM-STAGED-20260101-01','個人事業主')
        self.assertFalse(any(call[0] in ('POST','PATCH','DELETE') for call in t.calls))

    def test_ledger_cannot_authorize_baseline_customer_without_run_id(self):
        c=self.plan['plan_rows'][0]['customer']; t=FakeTransport()
        t.items['CustomersV1'].append({'id':'1','etag':'e1','fields':{'CustomerId':c['CustomerId'],'Title':c['Title'],'ImportVersion':1,'RunId':None}})
        t.items['CustomerImportLedger'].append({'id':'1','fields':{'LedgerId':app.ledger_id(c['SourceRowKey'],'CRM-APPLY-20260112'),
            'SourceRowKey':c['SourceRowKey'],'SourceRunId':'old','TargetCustomerIdLookupId':'1','Action':'applied'}})
        with self.assertRaisesRegex(SafeError,'PROTECTED_EXISTING_RECORD'):
            app.apply_plan(t,self.plan,'CRM-APPLY-20260111','個人事業主')
        self.assertFalse(any(call[0] in ('POST','PATCH','DELETE') for call in t.calls))

    def test_title_validation_requires_nonempty_and_at_most_255_chars(self):
        with self.assertRaises(SafeError): app._validate_payload('Vendors',{'Title':''})
        with self.assertRaises(SafeError): app._validate_payload('Vendors',{'Title':'あ'*256})

    def test_plan_limit_matches_next_apply_batch_with_backup(self):
        synthetic_xlsx(self.book, people=10)
        existing={name:[] for name in app.LISTS}
        existing['CustomersV1']=[{'id':str(i),'fields':{'CustomerId':f'C{i}','RunId':None}} for i in range(1001,1031)]
        existing['Properties']=[{'id':str(i),'fields':{'PropertyId':f'B{i:04d}','CustomerCode':f'C{1000+i}','RunId':None}} for i in range(1,31)]
        t=FakeTransport(); t.items={n:list(items) for n,items in existing.items()}
        first=app.build_plan(self.book,'CRM-APPLY-20260107',limit=5,default_vendor_type='個人事業主',existing_lists=t.items)
        app.apply_plan(t,first,'CRM-APPLY-20260107','個人事業主',limit=5)
        second=app.build_plan(self.book,'CRM-APPLY-20260107',limit=5,default_vendor_type='個人事業主',existing_lists=t.items)
        self.assertEqual(['C1036','C1037','C1038','C1039','C1040'],second['customer_keys'])
        self.assertEqual(second['customer_keys'],[row['customer']['CustomerId'] for row in second['plan_rows']])
        app.apply_plan(t,second,'CRM-APPLY-20260107','個人事業主',limit=5)
        self.assertTrue(set(second['customer_keys']).issubset({x['fields']['CustomerId'] for x in t.items['CustomersV1']}))

    def test_baseline_customer_and_property_id_collisions_fail_closed_before_writes(self):
        t=FakeTransport()
        t.items['CustomersV1'].append({'id':'1','etag':'e1','fields':{'CustomerId':'C1001','RunId':None,'ImportVersion':1}})
        plan=dict(self.plan); plan['plan_rows']=[dict(self.plan['plan_rows'][0],customer=dict(self.plan['plan_rows'][0]['customer'],CustomerId='C1001'))]
        with self.assertRaisesRegex(SafeError,'PROTECTED_EXISTING_RECORD'):
            app.apply_plan(t,plan,'SF-ENRICHED-20260101','個人事業主')
        self.assertEqual([],[c for c in t.calls if c[0] in ('POST','PATCH','DELETE')])

    def test_baseline_property_for_target_customer_is_rejected_in_plan(self):
        existing={name:[] for name in app.LISTS}
        existing['Properties'].append({'id':'1','fields':{'PropertyId':'B0099','CustomerCode':'C1001','RunId':None}})
        with self.assertRaisesRegex(SafeError,'PROTECTED_EXISTING_RECORD'):
            app.build_plan(self.book,'CRM-APPLY-20260108',default_vendor_type='個人事業主',existing_lists=existing)
        t=FakeTransport()
        t.items['Properties'].append({'id':'1','fields':{'PropertyId':'B0001','CustomerCode':'C9999','RunId':None}})
        plan=dict(self.plan); row=dict(self.plan['plan_rows'][0]); row['property']=dict(row['property'],PropertyId='B0001'); plan['plan_rows']=[row]
        with self.assertRaisesRegex(SafeError,'PROTECTED_EXISTING_RECORD'):
            app.apply_plan(t,plan,'SF-ENRICHED-20260101','個人事業主')
        self.assertEqual([],[c for c in t.calls if c[0] in ('POST','PATCH','DELETE')])

    def test_rendered_plan_never_contains_residence_title(self):
        output=app.render(self.plan)
        self.assertNotIn('様邸',output)
        self.assertNotIn('架空顧客000',output)

    def test_customer_key_matches_crosswalk_algorithm(self):
        row = app.xw._convert_row(next((v for n,v in app.xw._read_rows(self.book) if n == 4)), app.xw._headers(app.xw._read_rows(self.book)))
        self.assertEqual('C1001', self.plan['customer_keys'][0])
        self.assertEqual(row['CustomerId'], self.plan['plan_rows'][0]['customer']['SourceRowKey'])

    def test_plan_exposes_only_business_id_patterns(self):
        report = json.loads(app.render(self.plan))
        self.assertEqual('C1001', report['customer_keys'][0])
        self.assertEqual('B0001', report['property_keys'][0])

    def test_limit_selects_customers(self):
        synthetic_xlsx(self.book, people=5)
        self.assertEqual(2, app.build_plan(self.book, 'SF-ENRICHED-20260101', limit=2)['customers'])

    def test_blank_area_is_quarantined_from_property_creation(self):
        synthetic_xlsx(self.book, blank_area=True)
        self.assertEqual(1, app.build_plan(self.book, 'SF-ENRICHED-20260101')['properties_city_missing_review'])

    def test_apply_creates_five_list_records_and_lookup_ids(self):
        t = FakeTransport(); result = app.apply_plan(t, self.plan, 'CRM-STAGED-20260101-01', '個人事業主')
        self.assertEqual(1, result['customers_created'])
        self.assertEqual(1, result['properties_created'])
        self.assertEqual(1, result['vendors_created'])
        self.assertEqual(1, result['assignments_created'])
        self.assertEqual(1, result['equipment_created'])
        self.assertEqual('1', t.items['Properties'][0]['fields']['CustomerLookupId'].__str__())
        self.assertEqual('架空顧客000様邸',t.items['Properties'][0]['fields']['Title'])
        self.assertEqual('架空顧客000',t.items['CustomersV1'][0]['fields']['Title'])
        self.assertEqual(self.plan['plan_rows'][0]['assignment_rows'][0]['Title'],t.items['SubcontractAssignments'][0]['fields']['Title'])
        self.assertEqual('架空顧客000様邸 / キッチン',t.items['PropertyEquipment'][0]['fields']['Title'])

    def test_customer_post_and_patch_include_all_contacts_and_no_inferred_fields(self):
        synthetic_xlsx(self.book, people=1)
        plan = app.build_plan(self.book, 'SF-ENRICHED-20260101', default_vendor_type='個人事業主')
        contacts = {'PostalCode', 'Address', 'Phone', 'MobilePhone', 'CustomerNotes'}
        forbidden = {'CustomerType', 'CustomerStatus', 'ContractedFlag', 'RegisteredOn', 'LastContactOn',
                     'LastContactNote', 'MergedIntoId', 'ReferredByCustomerId'}
        t = FakeTransport(); app.apply_plan(t, plan, 'SF-ENRICHED-20260101', '個人事業主')
        post = next(call[2] for call in t.calls if call[:2] == ('POST', 'CustomersV1'))
        self.assertTrue(contacts.issubset(post)); self.assertTrue(forbidden.isdisjoint(post))
        t = FakeTransport(); c = plan['plan_rows'][0]['customer']
        t.items['CustomersV1'].append({'id':'1','etag':'v1','fields':{'CustomerId':c['CustomerId'],'Title':c['Title'],'ImportVersion':1,'RunId':'old'}})
        t.items['CustomerImportLedger'].append({'id':'1','etag':'l1','fields':{'LedgerId':app.ledger_id(c['SourceRowKey'],'CRM-APPLY-20260112'),
            'SourceRowKey':c['SourceRowKey'],'SourceRunId':'old','TargetCustomerIdLookupId':'1','Action':'applied'}})
        app.apply_plan(t, plan, 'SF-ENRICHED-20260101', '個人事業主')
        patch_call = next(call for call in t.calls if call[:2] == ('PATCH', 'CustomersV1'))
        self.assertTrue(contacts.issubset(patch_call[3])); self.assertTrue(forbidden.isdisjoint(patch_call[3]))

    def test_five_existing_customers_are_etag_patched_and_ledgered(self):
        synthetic_xlsx(self.book, people=5)
        plan = app.build_plan(self.book, 'CRM-STAGED-20260101-05', default_vendor_type='個人事業主')
        t = FakeTransport()
        for i, row in enumerate(plan['plan_rows'], 1):
            c = row['customer']
            t.items['CustomersV1'].append({'id': str(i), 'etag': 'e1', 'fields': {
                'CustomerId': c['CustomerId'], 'Title': c['Title'], 'NameNormalized': c['NameNormalized'],
                'ImportVersion': 1, 'RunId': 'prior', '@odata.etag':'sys-etag','id':str(i),
                'ContentType':'Item','Modified':'2025-01-01T00:00:00Z','Created':'2024-01-01T00:00:00Z',
                'AuthorLookupId':9,'EditorLookupId':9,'_UIVersionString':'1.0','Attachments':False}})
            t.items['CustomerImportLedger'].append({'id':str(i),'etag':'le1','fields':{'LedgerId':app.ledger_id(c['SourceRowKey'],'CRM-APPLY-20260113'),
                'SourceRowKey':c['SourceRowKey'],'SourceRunId':'prior','TargetCustomerIdLookupId':str(i),'Action':'applied'}})
        result = app.apply_plan(t, plan, 'CRM-STAGED-20260101-05', '個人事業主')
        self.assertEqual(5, result['customers_updated'])
        patches = [call for call in t.calls if call[0] == 'PATCH' and call[1] == 'CustomersV1']
        self.assertEqual(5, len(patches)); self.assertTrue(all(call[4] == 'e1' for call in patches))
        current_ledger=[x['fields'] for x in t.items['CustomerImportLedger'] if x['fields'].get('SourceRunId')=='CRM-STAGED-20260101-05']
        self.assertEqual(['更新'] * 5, [f['PlannedAction'] for f in current_ledger])
        self.assertEqual([(1, 2)] * 5, [(f['ExpectedPriorImportVersion'], f['ExpectedNextImportVersion']) for f in current_ledger])

    def test_patch_payload_validation_precedes_write_ahead_ledger(self):
        c=self.plan['plan_rows'][0]['customer']; t=FakeTransport()
        t.items['CustomersV1'].append({'id':'1','etag':'e1','fields':{'CustomerId':c['CustomerId'],'Title':c['Title'],'ImportVersion':1,'RunId':'old'}})
        t.items['CustomerImportLedger'].append({'id':'1','etag':'le1','fields':{'LedgerId':app.ledger_id(c['SourceRowKey'],'CRM-APPLY-20260112'),
            'SourceRowKey':c['SourceRowKey'],'SourceRunId':'old','TargetCustomerIdLookupId':'1','Action':'applied'}})
        original=app._validate_payload
        def reject_patch(list_name,payload,partial=False):
            if partial: raise SafeError('PAYLOAD_TYPE_INVALID')
            return original(list_name,payload,partial)
        with patch.object(app,'_validate_payload',side_effect=reject_patch):
            with self.assertRaises(SafeError): app.apply_plan(t,self.plan,'CRM-STAGED-20260101-01','個人事業主')
        self.assertEqual(1,len(t.items['CustomerImportLedger']))
        self.assertEqual('applied',t.items['CustomerImportLedger'][0]['fields']['Action'])

    def test_apply_is_idempotent_on_same_run(self):
        t = FakeTransport(); app.apply_plan(t, self.plan, 'CRM-STAGED-20260101-01', '個人事業主')
        result = app.apply_plan(t, self.plan, 'CRM-STAGED-20260101-01', '個人事業主')
        self.assertEqual(1, result['skipped'])

    def test_rerun_pair_customer_id_is_immutable_and_other_pair_is_created(self):
        t = FakeTransport()
        app.apply_plan(t, self.plan, 'CRM-STAGED-20260101-01', '個人事業主')

        # Same source/run pair and destination skips all list writes.
        t.calls.clear()
        result = app.apply_plan(t, self.plan, 'CRM-STAGED-20260101-01', '個人事業主')
        self.assertEqual(1, result['skipped'])
        writes = [call for call in t.calls if call[0] in ('POST', 'PATCH', 'MERGE')]
        self.assertEqual([], writes)

        # Repointing the same pair to a different CustomerId must be rejected before writes.
        changed_plan = copy.deepcopy(self.plan)
        changed_plan['plan_rows'][0]['customer']['CustomerId'] = 'C9999'
        t.calls.clear()
        with self.assertRaisesRegex(SafeError, 'PROTECTED_EXISTING_RECORD'):
            app.apply_plan(t, changed_plan, 'CRM-STAGED-20260101-01', '個人事業主')
        writes = [call for call in t.calls if call[0] in ('POST', 'PATCH', 'MERGE')]
        self.assertEqual([], writes)

        # A different source/run pair is allowed to create another customer.
        synthetic_xlsx(self.book, name_prefix='架空別顧客')
        other_plan = app.build_plan(self.book, 'CRM-STAGED-20260101-02', default_vendor_type='個人事業主', existing_lists=t.items)
        t.calls.clear()
        other_result = app.apply_plan(t, other_plan, 'CRM-STAGED-20260101-02', '個人事業主')
        self.assertEqual(1, other_result['customers_created'])
        self.assertEqual(1, len([call for call in t.calls if call[0] == 'POST' and call[1] == 'CustomersV1']))

    def test_limit_advances_over_already_applied_rows(self):
        synthetic_xlsx(self.book, people=3)
        plan=app.build_plan(self.book,'CRM-APPLY-20260109',default_vendor_type='個人事業主')
        t=FakeTransport()
        first=app.apply_plan(t,plan,'CRM-APPLY-20260109','個人事業主',limit=1)
        second=app.apply_plan(t,plan,'CRM-APPLY-20260109','個人事業主',limit=1)
        self.assertEqual(1,first['customers_created']); self.assertEqual(1,second['customers_created'])
        self.assertEqual(2,len(t.items['CustomersV1']))

    def test_new_run_with_no_contact_delta_does_not_patch_customer(self):
        t=FakeTransport(); app.apply_plan(t,self.plan,'CRM-STAGED-20260101-01','個人事業主')
        t.calls.clear()
        new_plan=app.build_plan(self.book,'CRM-STAGED-20260101-02',default_vendor_type='個人事業主')
        app.apply_plan(t,new_plan,'CRM-STAGED-20260101-02','個人事業主')
        self.assertFalse(any(c[:2] == ('PATCH','CustomersV1') for c in t.calls))
        self.assertEqual('スキップ',t.items['CustomerImportLedger'][-1]['fields']['PlannedAction'])

    def test_pending_and_conflict_ledger_rows_fail_closed(self):
        for state in ('pending','conflict','stale'):
            t=FakeTransport(); app.apply_plan(t,self.plan,'CRM-STAGED-20260101-01','個人事業主')
            t.items['CustomerImportLedger'][0]['fields']['Action']=state
            with self.assertRaises(SafeError): app.apply_plan(t,self.plan,'CRM-STAGED-20260101-01','個人事業主')

    def test_applied_ledger_target_must_match_customer_lookup(self):
        t=FakeTransport(); app.apply_plan(t,self.plan,'CRM-STAGED-20260101-01','個人事業主')
        t.items['CustomerImportLedger'][0]['fields']['TargetCustomerIdLookupId']=999
        with self.assertRaises(SafeError): app.apply_plan(t,self.plan,'CRM-STAGED-20260101-01','個人事業主')

    def test_duplicate_existing_customer_keys_fail_closed(self):
        t=FakeTransport(); t.items['CustomersV1'].extend([
            {'id':'1','fields':{'CustomerId':'XW1-'+'A'*20}},
            {'id':'2','fields':{'CustomerId':'XW1-'+'A'*20}}])
        with self.assertRaises(SafeError): app.apply_plan(t,self.plan,'CRM-STAGED-20260101-01','個人事業主')

    def test_create_409_is_reconciled_to_real_item(self):
        class ExistingConflict(FakeTransport):
            def create(self,name,fields):
                if name == 'Vendors': return 409,{},{}
                return super().create(name,fields)
        t=ExistingConflict(); norm='name'; key='V0001'
        existing_item={'id':'81','etag':'e1','fields':{'VendorId':key,'VendorNameNormalized':norm,'VendorName':'架空業者'}}
        t.items['Vendors'].append(existing_item)
        payload={'Title':'架空業者','VendorId':key,'VendorName':'架空業者','VendorNameNormalized':norm,
                 'VendorType':'法人','Status':'有効'}
        action,item=app._upsert(t,'Vendors','VendorId',payload,[])
        self.assertEqual('skipped',action); self.assertEqual('81',item['id'])

    def test_existing_customer_patch_requires_etag(self):
        key = self.plan['customer_keys'][0]
        t = FakeTransport(); t.items['CustomersV1'].append({'id':'1','fields':{'CustomerId':key,'ImportVersion':1},'etag':None})
        c=self.plan['plan_rows'][0]['customer']
        t.items['CustomerImportLedger'].append({'id':'1','fields':{'LedgerId':app.ledger_id(c['SourceRowKey'],'CRM-APPLY-20260112'),
            'SourceRowKey':c['SourceRowKey'],'SourceRunId':'old','TargetCustomerIdLookupId':'1','Action':'applied'}})
        with self.assertRaises(SafeError): app.apply_plan(t, self.plan, 'CRM-STAGED-20260101-01', '法人')

    def test_vendor_type_unknown_is_reviewed(self):
        synthetic_xlsx(self.book, vendor='一人親方架空')
        plan = app.build_plan(self.book, 'SF-ENRICHED-20260101')
        t = FakeTransport(); result = app.apply_plan(t, plan, 'SF-ENRICHED-20260101')
        self.assertEqual(1, result['vendor_type_review'])
        self.assertEqual(0, len(t.items['Vendors']))

    def test_vendor_type_explicit_default_allows_unknown_vendor(self):
        synthetic_xlsx(self.book, vendor='一人親方架空')
        t = FakeTransport(); app.apply_plan(t, app.build_plan(self.book, 'SF-ENRICHED-20260101', default_vendor_type='個人事業主'), 'SF-ENRICHED-20260101', '個人事業主')
        self.assertEqual('個人事業主', t.items['Vendors'][0]['fields']['VendorType'])

    def test_unconfirmed_policy_imports_abbreviated_vendor_idempotently(self):
        synthetic_xlsx(self.book, vendor='略称業者')
        t=FakeTransport()
        plan=app.build_plan(self.book,'CRM-APPLY-20260110',vendor_policy='unconfirmed')
        self.assertEqual(['V0001'],plan['vendor_keys'])
        self.assertEqual(['SA-0001'],plan['assignment_keys'])
        app.apply_plan(t,plan,'CRM-APPLY-20260110',vendor_policy='unconfirmed')
        self.assertEqual('未確認',t.items['Vendors'][0]['fields']['VendorType'])
        self.assertEqual('有効',t.items['Vendors'][0]['fields']['Status'])
        self.assertEqual('協力業者',t.items['Vendors'][0]['fields']['VendorRole'])
        writes=sum(call[0] in ('POST','PATCH','DELETE') for call in t.calls)
        result=app.apply_plan(t,plan,'CRM-APPLY-20260110',vendor_policy='unconfirmed')
        self.assertEqual(0,result['vendors_created'])
        self.assertEqual(0,result['assignments_created'])
        self.assertEqual(writes,sum(call[0] in ('POST','PATCH','DELETE') for call in t.calls))

    def test_unconfirmed_policy_fails_closed_before_writes_without_choice(self):
        t=FakeTransport(); t.choices=['法人','個人事業主']
        with self.assertRaisesRegex(SafeError,'VENDOR_TYPE_CHOICE_UNAVAILABLE'):
            app.apply_plan(t,app.build_plan(self.book,'CRM-APPLY-20260110',vendor_policy='unconfirmed'),'CRM-APPLY-20260110',vendor_policy='unconfirmed')
        self.assertFalse(any(call[0] in ('POST','PATCH','DELETE') for call in t.calls))

    def test_vendor_type_options_reject_conflicting_default_and_unconfirmed_policy(self):
        with self.assertRaisesRegex(SafeError, 'VENDOR_TYPE_POLICY_CONFLICT'):
            app.build_plan(self.book, 'CRM-ENRICHED-20260102', default_vendor_type='法人', vendor_policy='unconfirmed')
        import io
        out = io.StringIO()
        with patch('sys.stdout', out):
            self.assertEqual(2, app.main(['plan', '--workbook', str(self.book), '--run-id', 'CRM-ENRICHED-20260102',
                                          '--default-vendor-type', '法人', '--vendor-policy', 'unconfirmed']))
        self.assertEqual({'status': 'failed_closed', 'error_codes': ['VENDOR_TYPE_POLICY_CONFLICT']},
                         json.loads(out.getvalue()))

    def test_existing_virtual_customer_is_never_patched(self):
        synthetic_xlsx(self.book, people=1)
        t = FakeTransport(); t.items['CustomersV1'].append({'id':'1','fields':{'CustomerId':'C1001','ImportVersion':1},'etag':'e1'})
        self.plan['plan_rows'][0]['customer']['CustomerId'] = 'C1001'
        with self.assertRaises(SafeError): app.apply_plan(t, self.plan, 'SF-ENRICHED-20260101', '法人')

    def test_source_row_key_remains_opaque_ledger_key(self):
        key=self.plan['plan_rows'][0]['customer']['SourceRowKey']
        self.assertRegex(key,r'^XW1-[0-9A-F]{20}$')
    def test_output_guard_rejects_extra_field(self):
        with self.assertRaises(SafeError): app.render({**{k:v for k,v in app._safe_public(self.plan).items()}, 'name':'PII'})
    def test_output_guard_rejects_pii_as_id(self):
        report = app._safe_public(self.plan); report['customer_keys'] = ['架空顧客']
        with self.assertRaises(SafeError): app.render(report)
    def test_delete_without_etag_fails_closed(self):
        with self.assertRaises(SafeError): FakeTransport().delete('CustomersV1','1',None)
    def test_plan_command_never_creates_transport(self):
        t = FakeTransport()
        self.assertEqual(0, app.main(['plan','--workbook',str(self.book),'--run-id','SF-ENRICHED-20260101'], lambda *a: t))
        self.assertEqual([], t.calls)

    def test_plan_cli_reads_existing_maxima_from_backup_file(self):
        t=FakeTransport()
        t.items['CustomersV1']=[{'id':str(i),'fields':{'CustomerId':f'C{i}'}} for i in range(1001,1031)]
        t.items['Properties']=[{'id':str(i),'fields':{'PropertyId':f'B{i:04d}','CustomerCode':f'C{1000+i}'}} for i in range(1,31)]
        backup=Path(self.tmp.name)/'synthetic-backup.json'; backup.write_text('{}',encoding='utf-8')
        import io
        out=io.StringIO()
        with patch.object(app,'validate_enriched_backup',return_value={'lists':t.items}) as validate, patch('sys.stdout',out):
            self.assertEqual(0,app.main(['plan','--workbook',str(self.book),'--run-id','SF-ENRICHED-20260101','--backup-file',str(backup),'--backup-sha256','c'*64]))
        validate.assert_called_once_with(str(backup),'c'*64)
        result=json.loads(out.getvalue())
        self.assertEqual(['C1031'],result['customer_keys'])
        self.assertEqual(['B0031'],result['property_keys'])
        self.assertNotIn('様邸',out.getvalue())
    def test_execute_flag_required_for_backup(self):
        self.assertEqual(2, app.main(['backup']))
    def test_ci_environment_blocks_execute(self):
        with patch.dict(os.environ, {'CI':'true'}): self.assertEqual(2, app.main(['backup','--execute']))
    def test_unapproved_environment_blocks_execute(self):
        with patch.dict(os.environ, {}, clear=True): self.assertEqual(2, app.main(['backup','--execute']))
    def test_customer_limit_must_be_positive(self):
        self.assertEqual(2, app.main(['plan','--workbook',str(self.book),'--run-id','SF-ENRICHED-20260101','--limit','0']))
    def test_backup_integrity_requires_lookup_health(self):
        with self.assertRaises(SafeError):
            app.make_snapshot(type('Broken', (), {'list_all': lambda self, name: [{'id':'1','fields':{'CustomerLookupId':'99'}}] if name == 'Properties' else []})())

    def test_corporate_suffixes_are_normalized_and_recognized(self):
        for suffix in ('㈱', '（株）', '㈲', '(有)'):
            self.assertEqual('法人', app._vendor_type('架空' + suffix))

    def test_render_rejects_bool_dict_and_wrong_group_prefix(self):
        base = app._safe_public(self.plan)
        for candidate in (True, [], {'customers': 1}):
            with self.assertRaises(SafeError): app.render(candidate)
        bad = dict(base); bad['customers'] = True
        with self.assertRaises(SafeError): app.render(bad)
        bad = dict(base); bad['vendor_keys'] = {'V0001'}
        with self.assertRaises(SafeError): app.render(bad)
        bad = dict(base); bad['vendor_keys'] = {'V0001':'LEAKED_PII'}
        with self.assertRaises(SafeError): app.render(bad)
        bad = dict(base); bad['property_keys'] = ['XW1-' + 'A' * 20]
        with self.assertRaises(SafeError): app.render(bad)

    def test_plan_and_apply_keys_match_after_real_apply(self):
        t = FakeTransport(); app.apply_plan(t, self.plan, 'CRM-STAGED-20260101-01', '個人事業主')
        actual = {
            'property_keys': sorted(x['fields']['PropertyId'] for x in t.items['Properties']),
            'vendor_keys': sorted(x['fields']['VendorId'] for x in t.items['Vendors']),
            'assignment_keys': sorted(x['fields']['AssignmentId'] for x in t.items['SubcontractAssignments']),
            'equipment_keys': sorted(x['fields']['EquipmentId'] for x in t.items['PropertyEquipment'])}
        for key in actual: self.assertEqual(self.plan[key], actual[key])

    def test_enriched_transport_rejects_invalid_duplicate_and_non_string_guids(self):
        ids = {n: '%08d-1111-2222-3333-444444444444' % (i+1) for i,n in enumerate(app.LISTS)}
        for invalid in ({**ids, 'Vendors': ids['CustomersV1']}, {**ids, 'Vendors': None}):
            with self.assertRaises(SafeError): app.EnrichedTransport('x', 's', invalid)

    def test_vendor_type_choices_returns_vendor_type_column_choices(self):
        transport = object.__new__(app.EnrichedTransport)
        transport._url = lambda name: 'https://graph.microsoft.com/v1.0/sites/s/lists/v/items'
        calls = []
        def request(method, url):
            calls.append((method, url))
            return 200, {}, {'value': [
                {'name': 'Status', 'choice': {'choices': ['有効']}},
                {'name': 'VendorType', 'choice': {'choices': ['法人', '個人事業主', '未確認']}}]}
        transport.request = request
        self.assertEqual(['法人', '個人事業主', '未確認'], transport.vendor_type_choices())
        self.assertEqual([('GET', 'https://graph.microsoft.com/v1.0/sites/s/lists/v/columns?$select=name,choice')], calls)

    def test_vendor_type_choices_fails_closed_for_unavailable_or_malformed_metadata(self):
        transport = object.__new__(app.EnrichedTransport)
        transport._url = lambda name: 'https://graph.microsoft.com/v1.0/sites/s/lists/v/items'
        cases = (
            (503, {'value': []}),
            (200, []),
            (200, {'value': [{'name': 'VendorType', 'choice': {'choices': 'unexpected'}}]}),
            (200, {'value': [{'name': 'VendorType', 'choice': {'choices': ['法人', 1]}}]}),
        )
        for status, payload in cases:
            transport.request = lambda method, url, status=status, payload=payload: (status, {}, payload)
            with self.subTest(status=status, payload=payload), self.assertRaisesRegex(SafeError, 'VENDOR_TYPE_CHOICE_UNAVAILABLE'):
                transport.vendor_type_choices()

    def test_etag_blank_whitespace_is_rejected(self):
        with self.assertRaises(SafeError): app._require_etag({'etag':'   '})

    def test_version_accepts_integral_float_and_rejects_invalid_values(self):
        self.assertEqual(1,app._version({'ImportVersion':1.0}))
        for value in (1.5,True,None,float('nan'),float('inf')):
            with self.assertRaises(SafeError): app._version({'ImportVersion':value})

    def test_payload_validation_enforces_lookup_suffix_and_finite_numbers(self):
        valid={'Title':'p','PropertyId':'B0001','CustomerLookupId':1,'CustomerCode':'C1001','City':'市'}
        app._validate_payload('Properties',valid)
        with self.assertRaises(SafeError): app._validate_payload('Properties',{**valid,'RunIdLookupId':1})
        with self.assertRaises(SafeError): app._validate_payload('Properties',{**valid,'TotalFloorAreaTsubo':float('inf')})

    def test_enriched_transport_delete_etag_and_pagination_are_exercised(self):
        ids={n:'%08d-1111-2222-3333-444444444444' % (i+1) for i,n in enumerate(app.LISTS)}
        with patch.dict(os.environ, {'CRM_SANDBOX_LIVE':'I_UNDERSTAND_THIS_CONTACTS_THE_SANDBOX'}, clear=True):
            tr=app.EnrichedTransport('synthetic','example.invalid,11111111-1111-1111-1111-111111111111,22222222-2222-2222-2222-222222222222',ids)
        seen=[]
        def request(method,url,body=None,etag=None):
            seen.append((method,url,body,etag))
            if method == 'GET':
                if len([x for x in seen if x[0]=='GET']) == 1:
                    return 200,{}, {'value':[{'id':'1'}], '@odata.nextLink':'https://graph.microsoft.com/v1.0/sites/example.invalid,11111111-1111-1111-1111-111111111111,22222222-2222-2222-2222-222222222222/lists/'+ids['CustomersV1']+'/items?$skiptoken=x'}
                return 200,{}, {'value':[{'id':'2'}]}
            return 204,{},{}
        tr.request=request
        self.assertEqual(['1','2'],[x['id'] for x in tr.list_all('CustomersV1')])
        with self.assertRaises(SafeError): tr.delete('CustomersV1','1','   ')
        self.assertEqual(204,tr.delete('CustomersV1','1','etag').__getitem__(0))
        self.assertEqual('etag',seen[-1][3])

    def test_enriched_transport_verifies_site_and_every_list_guid(self):
        ids={n:'%08d-1111-2222-3333-444444444444' % (i+1) for i,n in enumerate(app.LISTS)}
        site_id='example.invalid,11111111-1111-1111-1111-111111111111,22222222-2222-2222-2222-222222222222'
        with patch.dict(os.environ, {'CRM_SANDBOX_LIVE':'I_UNDERSTAND_THIS_CONTACTS_THE_SANDBOX'}, clear=True):
            tr=app.EnrichedTransport('synthetic',site_id,ids)
        calls=[]
        def request(method,url,body=None,etag=None):
            calls.append(url)
            if '/sites/' in url and '/lists/' not in url:
                return 200,{}, {'id':site_id,'webUrl':'https://example.invalid/sites/test'}
            for name,guid in ids.items():
                if '/lists/'+guid+'?' in url:
                    return 200,{}, {'id':guid,'name':name,'webUrl':'https://example.invalid/sites/test/lists/'+guid}
            raise AssertionError('unexpected synthetic URL')
        tr.request=request
        tr.verify_site_and_lists('https://example.invalid/sites/test')
        self.assertEqual(1+len(app.LISTS),len(calls))

    def test_upsert_never_fabricates_id_when_create_unconfirmed(self):
        class NoId(FakeTransport):
            def create(self, name, fields): self.calls.append(('POST',name,fields)); return 201, {}, {}
        with self.assertRaises(SafeError): app._upsert(NoId(), 'Vendors', 'VendorId',
            {'Title':'x','VendorId':'V0001','VendorName':'x','VendorNameNormalized':'x',
            'VendorType':'法人','Status':'有効'}, [])

    def test_conflict_without_reconciled_record_fails_closed(self):
        class Conflict(FakeTransport):
            def create(self, name, fields): return 409, {}, {}
        key='V0001'
        with self.assertRaises(SafeError): app._upsert(Conflict(), 'Vendors', 'VendorId',
            {'Title':'x','VendorId':key,'VendorName':'x','VendorNameNormalized':'x','VendorType':'法人','Status':'有効'}, [])

    def test_customer_409_cannot_adopt_unledgered_record(self):
        class Conflict(FakeTransport):
            def create(self, name, fields):
                if name == 'CustomersV1': return 409, {}, {}
                return super().create(name, fields)
        with self.assertRaisesRegex(SafeError,'CREATE_CONFLICT_UNRESOLVED'):
            app._upsert(Conflict(),'CustomersV1','CustomerId',{'CustomerId':'C1001','Title':'synthetic'},[])

    def test_backup_snapshot_requires_all_seven_lists_and_baseline(self):
        empty = FakeTransport()
        with self.assertRaises(SafeError): app.make_snapshot(empty)

    def test_optional_workhistory_property_lookup_may_be_none(self):
        t=FakeTransport()
        t.items['CustomersV1'].extend({'id':str(i),'fields':{'CustomerId':'C%04d'%i}} for i in range(1001,1031))
        t.items['Properties'].extend({'id':str(i),'fields':{'PropertyId':'B%04d'%i,'CustomerLookupId':'1001','City':'未確定'}} for i in range(1,31))
        t.items['WorkHistory'].append({'id':'1','fields':{'CustomerLookupId':'1001','PropertyLookupId':None}})
        self.assertTrue(app.make_snapshot(t)['lookup_healthy'])

    def test_assignment_work_lookup_must_resolve_to_workhistory_item(self):
        def source(work_id):
            t=FakeTransport()
            t.items['CustomersV1'].extend({'id':str(i),'fields':{'CustomerId':'C%04d'%i}} for i in range(1001,1031))
            t.items['Properties'].extend({'id':str(i),'fields':{'PropertyId':'B%04d'%i,'CustomerLookupId':'1001','City':'未確定'}} for i in range(1,31))
            t.items['Vendors'].append({'id':'70','fields':{'VendorId':'V0070'}})
            t.items['WorkHistory'].append({'id':'50','fields':{'CustomerLookupId':'1001'}})
            t.items['SubcontractAssignments'].append({'id':'80','fields':{
                'PropertyLookupId':'1','VendorLookupId':'70','WorkLookupId':str(work_id)}})
            return t
        self.assertTrue(app.make_snapshot(source(50))['lookup_healthy'])
        with self.assertRaises(SafeError): app.make_snapshot(source(51))

    def test_backup_manifest_roundtrip_verifies_seven_lists(self):
        t=FakeTransport()
        t.items['CustomersV1'].extend({'id':str(i),'fields':{'CustomerId':'C%04d'%i}} for i in range(1001,1031))
        t.items['Properties'].extend({'id':str(i),'fields':{'PropertyId':'B%04d'%i,'CustomerLookupId':'1001','City':'未確定'}} for i in range(1,31))
        snap=app.make_snapshot(t); target=Path(self.tmp.name)/'snapshot.json'
        from contextlib import contextmanager
        @contextmanager
        def exclusive(path, required, handles, text=False):
            mode='x' if text else 'xb'
            with open(path, mode, encoding='utf-8' if text else None) as stream: yield stream
        with patch.object(app, '_exclusive_open', exclusive), patch.object(os, 'name', 'posix'):
            sha=app.write_enriched_backup(target,snap)
        loaded=app.validate_enriched_backup(target,sha)
        self.assertEqual(set(app.LISTS),set(loaded['lists']))

    def test_backup_manifest_failure_removes_pii_snapshot(self):
        t=FakeTransport()
        t.items['CustomersV1'].extend({'id':str(i),'fields':{'CustomerId':'C%04d'%i}} for i in range(1001,1031))
        t.items['Properties'].extend({'id':str(i),'fields':{'PropertyId':'B%04d'%i,'CustomerLookupId':'1001','City':'未確定'}} for i in range(1,31))
        snap=app.make_snapshot(t); target=Path(self.tmp.name)/'partial.json'; manifest=Path(str(target)+'.manifest.json')
        from contextlib import contextmanager
        calls=[]
        @contextmanager
        def fail_manifest(path, required, handles, text=False):
            calls.append(path)
            if len(calls)==2: raise OSError('synthetic manifest write failure')
            with open(path,'x' if text else 'xb',encoding='utf-8' if text else None) as stream: yield stream
        with patch.object(app,'_exclusive_open',fail_manifest), patch.object(os,'name','posix'):
            with self.assertRaises(SafeError): app.write_enriched_backup(target,snap)
        self.assertFalse(target.exists()); self.assertFalse(manifest.exists())

    def test_main_backup_mock_transport_uses_guarded_summary(self):
        import contextlib, io
        t=FakeTransport()
        t.items['CustomersV1'].extend({'id':str(i),'fields':{'CustomerId':'C%04d'%i}} for i in range(1001,1031))
        t.items['Properties'].extend({'id':str(i),'fields':{'PropertyId':'B%04d'%i,'CustomerLookupId':'1001','City':'未確定'}} for i in range(1,31))
        ids=['%08d-1111-2222-3333-444444444444' % (i+1) for i in range(7)]
        args=['backup','--execute','--pin','p','--pin-sha256','a'*64,'--approval','PO-APPROVED:test',
              '--backup-file',str(Path(self.tmp.name)/'out.json')]
        for flag,value in zip(('--customers-list-id','--properties-list-id','--history-list-id','--ledger-list-id',
                               '--vendors-list-id','--assignments-list-id','--equipment-list-id'),ids): args.extend((flag,value))
        out=io.StringIO()
        with patch.dict(os.environ, {'CRM_SANDBOX_LIVE':'I_UNDERSTAND_THIS_CONTACTS_THE_SANDBOX','CRM_GRAPH_TOKEN':'synthetic-token'}, clear=False), \
             patch.object(app, 'execute_gate', return_value=(contextlib.nullcontext(), {'url':'https://example.invalid','site_guid':'11111111-1111-1111-1111-111111111111','web_guid':'22222222-2222-2222-2222-222222222222'})), \
             patch.object(app, 'EnrichedTransport', return_value=t), patch.object(t,'verify_site_and_lists',create=True), \
             patch.object(app, 'write_enriched_backup', return_value='a'*64), patch('sys.stdout',out):
            self.assertEqual(0,app.main(args, lambda *unused: t),out.getvalue())
        result=json.loads(out.getvalue())
        self.assertEqual(set(app.LISTS),set(result['list_counts']))

    def test_main_apply_mock_transport_uses_guarded_summary(self):
        import contextlib, io
        t=FakeTransport(); plan=app.build_plan(self.book,'CRM-ENRICHED-20260101',default_vendor_type='個人事業主')
        ids=['%08d-1111-2222-3333-444444444444' % (i+1) for i in range(7)]
        args=['apply','--execute','--pin','p','--pin-sha256','a'*64,'--approval','PO-APPROVED:test',
              '--backup-file','synthetic-backup','--backup-sha256','b'*64,'--workbook',str(self.book),
              '--run-id','CRM-ENRICHED-20260101','--default-vendor-type','個人事業主','--input-sha256',plan['input_sha256']]
        for flag,value in zip(('--customers-list-id','--properties-list-id','--history-list-id','--ledger-list-id',
                               '--vendors-list-id','--assignments-list-id','--equipment-list-id'),ids): args.extend((flag,value))
        out=io.StringIO()
        with patch.dict(os.environ, {'CRM_SANDBOX_LIVE':'I_UNDERSTAND_THIS_CONTACTS_THE_SANDBOX','CRM_GRAPH_TOKEN':'synthetic-token'}, clear=False), \
             patch.object(app, 'execute_gate', return_value=(contextlib.nullcontext(), {'url':'https://example.invalid','site_guid':'11111111-1111-1111-1111-111111111111','web_guid':'22222222-2222-2222-2222-222222222222'})), \
             patch.object(app, 'validate_enriched_backup', return_value={'lists':t.items}), patch.object(t,'verify_site_and_lists',create=True), patch('sys.stdout',out):
            self.assertEqual(0,app.main(args,lambda *unused:t),out.getvalue())
        result=json.loads(out.getvalue())
        self.assertEqual('completed',result['status']); self.assertNotIn('架空顧客',out.getvalue())

    def test_ci_and_live_env_tests_restore_environment(self):
        with patch.dict(os.environ, {'CI':'true'}): self.assertEqual(2, app.main(['backup','--execute']))
        with patch.dict(os.environ, {'CRM_SANDBOX_LIVE':'I_UNDERSTAND_THIS_CONTACTS_THE_SANDBOX'}):
            self.assertEqual(2, app.main(['backup','--execute']))




PII_VALUES = (
    "yamada.taro@example.test", "090-1234-5678", "09012345678", "山田太郎", "Yamada Taro", "YAMADA-TARO-20261228",
    "Bearer eyJhbGciOiJSUzI1NiJ9.synthetic", "client_secret=TOPSECRET12345", "C:\\Users\\admin\\run.csv",
    "/tmp/run_20261228.csv", "SF-IMPORT-20261228 ", "",
)


class EnrichedLedgerPiiGuardTests(unittest.TestCase):
    def test_cli_rejects_pii_run_id_before_any_io(self):
        import io
        from contextlib import redirect_stdout
        for command, extra in (("plan", []), ("apply", ["--execute"])):
            for bad in PII_VALUES:
                with self.subTest(command=command, bad=bad):
                    factory = unittest.mock.Mock(side_effect=AssertionError("transport created"))
                    out, err = io.StringIO(), io.StringIO()
                    with redirect_stdout(out), patch("sys.stderr", err):
                        rc = app.main([command, "--workbook", "missing.xlsx", "--run-id", bad] + extra, factory)
                    self.assertNotEqual(0, rc)
                    shown = out.getvalue() + err.getvalue()
                    self.assertIn("RUN_ID_FORMAT", shown)
                    if bad.strip():
                        self.assertNotIn(bad.strip(), shown)
                    factory.assert_not_called()

    def test_library_entry_points_and_ledger_payloads_reject_pii(self):
        for bad in PII_VALUES:
            with self.assertRaises(SafeError) as cm:
                app.build_plan("missing.xlsx", bad)
            self.assertEqual("RUN_ID_FORMAT", str(cm.exception))
            with self.assertRaises(SafeError) as cm:
                app.apply_plan(None, {}, bad)
            self.assertEqual("RUN_ID_FORMAT", str(cm.exception))
        lid = "CIL-" + "B" * 32
        good = {"Title": lid, "LedgerId": lid, "SourceRowKey": "XW1-0123456789ABCDEF0123",
                "SourceRunId": "SF-ENRICHED-20261228", "TargetCustomerIdLookupId": 1, "Action": "pending"}
        app._validate_payload("CustomerImportLedger", good)
        for field in ("Title", "SourceRowKey", "SourceRunId", "Notes"):
            for bad in PII_VALUES:
                with self.subTest(field=field, bad=bad):
                    with self.assertRaises(SafeError) as cm:
                        app._validate_payload("CustomerImportLedger", dict(good, **{field: bad}))
                    self.assertNotIn(bad.strip() or "\0", str(cm.exception))


class EnrichedLedgerPairGuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.book = Path(self.tmp.name) / 'synthetic.xlsx'
        synthetic_xlsx(self.book)
        self.run = 'CRM-ENRICHED-20260301'
        self.plan = app.build_plan(self.book, self.run, default_vendor_type='個人事業主')
        self.key = self.plan['plan_rows'][0]['customer']['SourceRowKey']

    def _ledger(self, t, n, key=None, run=None, lid=None, **extra):
        fields = {'LedgerId': lid or 'CIL-%032X' % n, 'SourceRowKey': key, 'SourceRunId': run, 'Action': 'applied'}
        fields.update(extra)
        t.items['CustomerImportLedger'].append({'id': str(n), 'etag': 'e1', 'fields': fields})

    def _dup_batch_plan(self):
        plan = copy.deepcopy(self.plan)
        plan['plan_rows'].append(copy.deepcopy(plan['plan_rows'][0]))
        return plan

    def test_duplicate_batch_has_zero_transport_io_even_with_unconfirmed_policy(self):
        for policy in (None, 'unconfirmed'):
            t = FakeTransport()
            with self.assertRaisesRegex(SafeError, 'LEDGER_PAIR_DUPLICATE'):
                app.apply_plan(t, self._dup_batch_plan(), self.run, None if policy else '個人事業主', vendor_policy=policy)
            self.assertEqual([], t.calls)

    def test_invalid_limit_has_zero_transport_io_with_unconfirmed_policy(self):
        t = FakeTransport()
        with self.assertRaisesRegex(SafeError, 'LIMIT_INVALID'):
            app.apply_plan(t, self.plan, self.run, None, limit=0, vendor_policy='unconfirmed')
        self.assertEqual([], t.calls)

    def test_duplicate_existing_pair_stops_after_reads_only(self):
        t = FakeTransport()
        self._ledger(t, 1, self.key, self.run); self._ledger(t, 2, self.key, self.run)
        with self.assertRaisesRegex(SafeError, 'LEDGER_PAIR_DUPLICATE'):
            app.apply_plan(t, self.plan, self.run, '個人事業主')
        self.assertTrue(t.calls and all(c[0] == 'GET' for c in t.calls), t.calls)

    def test_existing_pair_with_foreign_ledger_id_conflicts_with_incoming(self):
        t = FakeTransport()
        self._ledger(t, 1, self.key, self.run, lid='CIL-' + 'F' * 32)
        with self.assertRaisesRegex(SafeError, 'LEDGER_PAIR_DUPLICATE'):
            app.apply_plan(t, self.plan, self.run, '個人事業主')
        self.assertTrue(all(c[0] == 'GET' for c in t.calls), t.calls)

    def test_unrelated_duplicate_pairs_are_still_rejected_but_legacy_blanks_are_tolerated(self):
        t = FakeTransport()
        self._ledger(t, 1, 'C0001', 'SF-IMPORT-20260101'); self._ledger(t, 2, 'C0001', 'SF-IMPORT-20260101')
        with self.assertRaisesRegex(SafeError, 'LEDGER_PAIR_DUPLICATE'):
            app.apply_plan(t, self.plan, self.run, '個人事業主')
        self.assertTrue(all(c[0] == 'GET' for c in t.calls), t.calls)
        # partial legacy rows with blank pair parts (even repeated) never trip the pair guard
        legacy = FakeTransport()
        self._ledger(legacy, 1, None, None); self._ledger(legacy, 2, None, None)
        self._ledger(legacy, 3, 'C0002', None); self._ledger(legacy, 4, 'C0002', None)
        self._ledger(legacy, 5, '', ''); self._ledger(legacy, 6, '', '')
        app._check_existing_ledger_pairs(legacy.items['CustomerImportLedger'], self.plan, self.run)
        # the applied same-pair row owned by the incoming LedgerId is the normal idempotent case
        ok = FakeTransport()
        self._ledger(ok, 1, self.key, self.run, lid=app.ledger_id(self.key, self.run))
        app._check_existing_ledger_pairs(ok.items['CustomerImportLedger'], self.plan, self.run)

    def test_mutants_without_pair_checks_are_killed(self):
        import types
        src = Path(app.__file__).read_text(encoding='utf-8')
        n1 = '    _check_plan_ledger_pairs(plan, run_id)  # before any transport I/O\n'
        n2 = '    _check_existing_ledger_pairs(lists["CustomerImportLedger"], plan, run_id)  # full-list pair check before any write\n'
        def mutant_for(needle):
            self.assertEqual(1, src.count(needle))
            m = types.ModuleType('mutant_enriched'); m.__file__ = app.__file__
            exec(compile(src.replace(needle, ''), 'mutant_enriched', 'exec'), m.__dict__)
            return m
        def run(m, t, plan, policy=None):
            try:
                m.apply_plan(t, plan, self.run, None if policy else '個人事業主', vendor_policy=policy)
            except Exception as exc:
                return str(exc)
            return None
        # batch guard removed: the mutant touches the transport / does not raise the duplicate code
        for policy in (None, 'unconfirmed'):
            t = FakeTransport()
            self.assertNotEqual('LEDGER_PAIR_DUPLICATE', run(mutant_for(n1), t, self._dup_batch_plan(), policy))
            self.assertTrue(t.calls, 'mutant must perform transport I/O, proving zero-I/O test detects removal')
        # existing-ledger guard removed: duplicate / foreign-id rows get past the check and reach writes
        for rows in ([(1, None), (2, None)], [(1, 'CIL-' + 'F' * 32)]):
            t = FakeTransport()
            for n, lid in rows:
                self._ledger(t, n, self.key, self.run, lid=lid)
            err = run(mutant_for(n2), t, self.plan)
            self.assertNotEqual('LEDGER_PAIR_DUPLICATE', err)
            self.assertTrue(any(c[0] in ('POST', 'PATCH', 'DELETE') for c in t.calls) or err is not None)


if __name__ == '__main__': unittest.main()
