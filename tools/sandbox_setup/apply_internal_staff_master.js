/**
 * 野島建設CRM 検証環境（nojima-crm-sandbox）専用・冪等セットアップスクリプト
 *
 * 対象サイト限定（本番・他サイトへの誤実行を fail-closed で拒否）:
 *   https://nojimak.sharepoint.com/sites/nojima-crm-sandbox
 *
 * 実施内容:
 *   1. 「社内担当者マスタ」（/Lists/InternalStaffMaster）を新設または更新し、
 *      担当者名(Title)・役割(Roles: MultiChoice 6役割)・有効(IsActive)・表示順(SortOrder)・備考(Notes) を構成。
 *      既存の Roles 列がある場合は既存選択肢を保持したまま不足選択肢（コンシェルジュ担当等）のみを冪等に追記。
 *   2. 商談リスト（/Lists/Opportunities）の既存 Text 列 SalesOwner を削除せず
 *      表示名「商談所有者(旧テキスト)」へ変更＋フォーム非表示とし、
 *      社内担当者マスタ(Title) を参照する Lookup 列 SalesOwnerLookup（表示名「商談所有者」）を追加。
 *      両ビュー（すべてのアイテム / 営業フェーズ別ボード）およびボード書式 JSON を SalesOwnerLookup へ切替。
 *   3. 設備メーカー仕様（/Lists/PropertyEquipment）のリスト・データには一切触れない。
 *
 * 実行方法:
 *   検証環境 SharePoint にサインイン済みのブラウザ DevTools Console で
 *   `await applyInternalStaffMaster({ seedSamples: false })` を実行する。
 *   （サンプル 5 名を初期投入する場合は `seedSamples: true` を指定。空リスト時のみ投入）
 *   ※ ホーム画面（SitePages/TopicHome.aspx）のクイックリンク変更および列順序（formEdt.aspx）は
 *      SharePoint 編集 UI から適用・再発行すること（手順は docs/home/SANDBOX_INTERNAL_STAFF_MASTER_UPDATE.md）。
 */
async function applyInternalStaffMaster({ seedSamples = false } = {}) {
  const ALLOWED_WEB_URL = 'https://nojimak.sharepoint.com/sites/nojima-crm-sandbox';
  const currentWebUrl = (window._spPageContextInfo?.webAbsoluteUrl || location.origin + '/sites/nojima-crm-sandbox').replace(/\/+$/, '');
  if (currentWebUrl.toLowerCase() !== ALLOWED_WEB_URL.toLowerCase()) {
    throw new Error(`ABORT: 許可された検証環境以外では実行できません (current=${currentWebUrl})`);
  }

  const base = ALLOWED_WEB_URL;
  const ctxRes = await fetch(base + '/_api/contextinfo', {
    method: 'POST',
    headers: { 'Accept': 'application/json;odata=verbose' },
    credentials: 'same-origin'
  });
  if (!ctxRes.ok) throw new Error(`contextinfo failed: ${ctxRes.status}`);
  const digest = (await ctxRes.json()).d.GetContextWebInformation.FormDigestValue;

  const spFetch = async (url, method = 'GET', body = null, extraHeaders = {}) => {
    const headers = {
      'Accept': 'application/json;odata=verbose',
      'X-RequestDigest': digest,
      ...extraHeaders
    };
    if (body !== null) {
      headers['Content-Type'] = 'application/json;odata=verbose';
    }
    const r = await fetch(base + url, {
      method,
      headers,
      body: body !== null ? JSON.stringify(body) : undefined,
      credentials: 'same-origin'
    });
    const text = await r.text();
    let json = null;
    try { json = text ? JSON.parse(text) : null; } catch (_) {}
    if (!r.ok) {
      throw new Error(`${method} ${url} -> ${r.status}: ${text.slice(0, 500)}`);
    }
    return { status: r.status, data: json };
  };

  // --- (1) 社内担当者マスタ（InternalStaffMaster）の作成・構成 ---
  const REQUIRED_ROLE_CHOICES = [
    '物件所有者',
    '営業担当',
    'プランナー担当',
    'デザイナー担当',
    'ディレクター担当',
    'コンシェルジュ担当'
  ];
  const STAFF_LIST_DESCRIPTION =
    '社内の担当者名および役割（物件所有者・営業担当・プランナー担当・デザイナー担当・ディレクター担当・コンシェルジュ担当）を管理するマスタ';
  const escapeXml = (s) =>
    String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

  let staffListId = null;
  const existingStaff = await spFetch(
    "/_api/web/lists?$filter=Title eq '社内担当者マスタ' or EntityTypeName eq 'InternalStaffMasterList'&$select=Id,Title,Description,EntityTypeName,RootFolder/ServerRelativeUrl&$expand=RootFolder"
  );
  if (existingStaff.data.d.results.length > 0) {
    staffListId = existingStaff.data.d.results[0].Id;
    if (existingStaff.data.d.results[0].Description !== STAFF_LIST_DESCRIPTION) {
      await spFetch(`/_api/web/lists(guid'${staffListId}')`, 'POST', {
        '__metadata': { 'type': 'SP.List' },
        'Description': STAFF_LIST_DESCRIPTION
      }, { 'IF-MATCH': '*', 'X-HTTP-Method': 'MERGE' });
    }
  } else {
    const created = await spFetch('/_api/web/lists', 'POST', {
      '__metadata': { 'type': 'SP.List' },
      'BaseTemplate': 100,
      'Title': 'InternalStaffMaster',
      'Description': STAFF_LIST_DESCRIPTION,
      'EnableVersioning': true
    });
    staffListId = created.data.d.Id;
    await spFetch(`/_api/web/lists(guid'${staffListId}')`, 'POST', {
      '__metadata': { 'type': 'SP.List' },
      'Title': '社内担当者マスタ'
    }, { 'IF-MATCH': '*', 'X-HTTP-Method': 'MERGE' });
  }

  // Title 列の表示名を「担当者名」へ設定
  await spFetch(`/_api/web/lists(guid'${staffListId}')/fields/getbyinternalnameortitle('Title')`, 'POST', {
    '__metadata': { 'type': 'SP.FieldText' },
    'Title': '担当者名'
  }, { 'IF-MATCH': '*', 'X-HTTP-Method': 'MERGE' });

  const curStaffFields = await spFetch(`/_api/web/lists(guid'${staffListId}')/fields?$select=InternalName`);
  const existingStaffNames = new Set(curStaffFields.data.d.results.map(f => f.InternalName));

  const rolesChoicesXml = REQUIRED_ROLE_CHOICES.map(c => `<CHOICE>${escapeXml(c)}</CHOICE>`).join('');
  const staffFieldDefs = [
    {
      name: 'Roles',
      xml: `<Field Type="MultiChoice" DisplayName="役割" Name="Roles" StaticName="Roles" Required="TRUE" FillInChoice="FALSE"><CHOICES>${rolesChoicesXml}</CHOICES></Field>`
    },
    {
      name: 'IsActive',
      xml: '<Field Type="Boolean" DisplayName="有効" Name="IsActive" StaticName="IsActive" Required="FALSE"><Default>1</Default></Field>'
    },
    {
      name: 'SortOrder',
      xml: '<Field Type="Number" DisplayName="表示順" Name="SortOrder" StaticName="SortOrder" Required="FALSE" Decimals="0" />'
    },
    {
      name: 'Notes',
      xml: '<Field Type="Note" DisplayName="備考" Name="Notes" StaticName="Notes" Required="FALSE" NumLines="3" RichText="FALSE" />'
    }
  ];

  for (const fd of staffFieldDefs) {
    if (!existingStaffNames.has(fd.name)) {
      await spFetch(`/_api/web/lists(guid'${staffListId}')/fields/createfieldasxml`, 'POST', {
        'parameters': {
          '__metadata': { 'type': 'SP.XmlSchemaFieldCreationInformation' },
          'SchemaXml': fd.xml,
          'Options': 25 // AddToDefaultContentType (1) + AddFieldInternalNameHint (8) + AddFieldToDefaultView (16)
        }
      });
    }
  }

  // 既存の Roles 列に対して不足選択肢を非破壊・冪等に追記（既存選択肢は削除・変更しない）
  const rolesFieldRes = await spFetch(
    `/_api/web/lists(guid'${staffListId}')/fields/getbyinternalnameortitle('Roles')?$select=InternalName,TypeAsString,Choices`
  );
  const rolesField = rolesFieldRes.data.d;
  if (rolesField.TypeAsString !== 'MultiChoice') {
    throw new Error(`ABORT: Roles 列の型が想定外です (expected=MultiChoice, actual=${rolesField.TypeAsString})`);
  }
  if (!Array.isArray(rolesField.Choices?.results)) {
    throw new Error('ABORT: Roles 列の既存選択肢を取得できませんでした');
  }
  const currentRoleChoices = rolesField.Choices.results;
  const rolesChoicesAdded = REQUIRED_ROLE_CHOICES.filter(c => !currentRoleChoices.includes(c));
  const mergedRoleChoices = [...currentRoleChoices, ...rolesChoicesAdded];
  if (rolesChoicesAdded.length > 0) {
    await spFetch(`/_api/web/lists(guid'${staffListId}')/fields/getbyinternalnameortitle('Roles')`, 'POST', {
      '__metadata': { 'type': 'SP.FieldMultiChoice' },
      'Choices': {
        '__metadata': { 'type': 'Collection(Edm.String)' },
        'results': mergedRoleChoices
      }
    }, { 'IF-MATCH': '*', 'X-HTTP-Method': 'MERGE' });
  }

  // 既定ビュー列順・ソート順（SortOrder 昇順 → ID 昇順）
  const staffViewRes = await spFetch(`/_api/web/lists(guid'${staffListId}')/DefaultView?$select=Id`);
  const staffViewId = staffViewRes.data.d.Id;
  await spFetch(`/_api/web/lists(guid'${staffListId}')/views(guid'${staffViewId}')/ViewFields/RemoveAllViewFields`, 'POST', {});
  for (const vf of ['LinkTitle', 'Roles', 'IsActive', 'SortOrder', 'Notes']) {
    await spFetch(`/_api/web/lists(guid'${staffListId}')/views(guid'${staffViewId}')/ViewFields/AddViewField('${vf}')`, 'POST', {});
  }
  await spFetch(`/_api/web/lists(guid'${staffListId}')/views(guid'${staffViewId}')`, 'POST', {
    '__metadata': { 'type': 'SP.View' },
    'ViewQuery': '<OrderBy><FieldRef Name="SortOrder" Ascending="TRUE" /><FieldRef Name="ID" Ascending="TRUE" /></OrderBy>'
  }, { 'IF-MATCH': '*', 'X-HTTP-Method': 'MERGE' });

  // 検証用合成サンプル投入（seedSamples=true かつ空リスト時のみ）
  const staffInfo = await spFetch(`/_api/web/lists(guid'${staffListId}')?$select=ItemCount,ListItemEntityTypeFullName`);
  if (seedSamples && staffInfo.data.d.ItemCount === 0) {
    const entityType = staffInfo.data.d.ListItemEntityTypeFullName;
    const samples = [
      { Title: '小川 美咲（検証サンプル）', Roles: ['物件所有者', '営業担当'], IsActive: true, SortOrder: 10, Notes: '検証環境用サンプルデータ' },
      { Title: '田村 誠（検証サンプル）', Roles: ['営業担当'], IsActive: true, SortOrder: 20, Notes: '検証環境用サンプルデータ' },
      { Title: '森本 健太（検証サンプル）', Roles: ['プランナー担当'], IsActive: true, SortOrder: 30, Notes: '検証環境用サンプルデータ' },
      { Title: '佐藤 一郎（検証サンプル）', Roles: ['デザイナー担当'], IsActive: true, SortOrder: 40, Notes: '検証環境用サンプルデータ' },
      { Title: '鈴木 花子（検証サンプル）', Roles: ['ディレクター担当'], IsActive: true, SortOrder: 50, Notes: '検証環境用サンプルデータ' }
    ];
    for (const s of samples) {
      await spFetch(`/_api/web/lists(guid'${staffListId}')/items`, 'POST', {
        '__metadata': { 'type': entityType },
        'Title': s.Title,
        'Roles': { '__metadata': { 'type': 'Collection(Edm.String)' }, 'results': s.Roles },
        'IsActive': s.IsActive,
        'SortOrder': s.SortOrder,
        'Notes': s.Notes
      });
    }
  }

  // --- (2) 商談リスト（Opportunities）の商談所有者を Lookup へ非破壊切替 ---
  const oppListRes = await spFetch("/_api/web/lists/getbytitle('商談')?$select=Id,ItemCount");
  const oppListId = oppListRes.data.d.Id;

  // 既存データ安全確認（SalesOwner に値があれば報告し、削除は一切しない）
  const oppItemsRes = await spFetch(`/_api/web/lists(guid'${oppListId}')/items?$select=Id,OpportunityId,SalesOwner&$top=5000`);
  const nonEmptyLegacyOwners = oppItemsRes.data.d.results
    .filter(it => it.SalesOwner && String(it.SalesOwner).trim() !== '')
    .map(it => ({ Id: it.Id, OpportunityId: it.OpportunityId }));

  // 旧テキスト列 SalesOwner を非破壊でリネーム＆フォーム非表示化
  const oppFieldsRes = await spFetch(`/_api/web/lists(guid'${oppListId}')/fields?$select=InternalName,Title,TypeAsString`);
  const oppFieldNames = new Set(oppFieldsRes.data.d.results.map(f => f.InternalName));

  if (oppFieldNames.has('SalesOwner')) {
    await spFetch(`/_api/web/lists(guid'${oppListId}')/fields/getbyinternalnameortitle('SalesOwner')`, 'POST', {
      '__metadata': { 'type': 'SP.FieldText' },
      'Title': '商談所有者(旧テキスト)'
    }, { 'IF-MATCH': '*', 'X-HTTP-Method': 'MERGE' });
    await spFetch(`/_api/web/lists(guid'${oppListId}')/fields/getbyinternalnameortitle('SalesOwner')/SetShowInNewForm(false)`, 'POST', {});
    await spFetch(`/_api/web/lists(guid'${oppListId}')/fields/getbyinternalnameortitle('SalesOwner')/SetShowInEditForm(false)`, 'POST', {});
    await spFetch(`/_api/web/lists(guid'${oppListId}')/fields/getbyinternalnameortitle('SalesOwner')/SetShowInDisplayForm(false)`, 'POST', {});
  }

  if (!oppFieldNames.has('SalesOwnerLookup')) {
    const schemaXml = `<Field Type="Lookup" DisplayName="商談所有者" Name="SalesOwnerLookup" StaticName="SalesOwnerLookup" Required="FALSE" List="{${staffListId}}" ShowField="Title" Indexed="TRUE" />`;
    await spFetch(`/_api/web/lists(guid'${oppListId}')/fields/createfieldasxml`, 'POST', {
      'parameters': {
        '__metadata': { 'type': 'SP.XmlSchemaFieldCreationInformation' },
        'SchemaXml': schemaXml,
        'Options': 9 // AddToDefaultContentType (1) + AddFieldInternalNameHint (8)
      }
    });
  }

  // 商談ビュー・ボード書式 JSON を SalesOwnerLookup へ更新
  const oppViewsRes = await spFetch(`/_api/web/lists(guid'${oppListId}')/views?$select=Id,Title,CustomFormatter,ViewFields/Items&$expand=ViewFields`);
  for (const v of oppViewsRes.data.d.results) {
    const vFields = v.ViewFields.Items.results;
    if (vFields.includes('SalesOwner') || !vFields.includes('SalesOwnerLookup')) {
      const nextFields = [];
      for (const f of vFields) {
        if (f === 'SalesOwner') {
          if (!nextFields.includes('SalesOwnerLookup')) nextFields.push('SalesOwnerLookup');
        } else if (f !== 'SalesOwnerLookup') {
          nextFields.push(f);
        }
      }
      await spFetch(`/_api/web/lists(guid'${oppListId}')/views(guid'${v.Id}')/ViewFields/RemoveAllViewFields`, 'POST', {});
      for (const nf of nextFields) {
        await spFetch(`/_api/web/lists(guid'${oppListId}')/views(guid'${v.Id}')/ViewFields/AddViewField('${nf}')`, 'POST', {});
      }
    }
    if (v.CustomFormatter && v.CustomFormatter.includes('SalesOwner')) {
      let cf = v.CustomFormatter;
      cf = cf.replace(/\[\$SalesOwner\]/g, '[$SalesOwnerLookup.lookupValue]');
      cf = cf.replace(/\[!SalesOwner\.DisplayName\]/g, '[!SalesOwnerLookup.DisplayName]');
      await spFetch(`/_api/web/lists(guid'${oppListId}')/views(guid'${v.Id}')`, 'POST', {
        '__metadata': { 'type': 'SP.View' },
        'CustomFormatter': cf
      }, { 'IF-MATCH': '*', 'X-HTTP-Method': 'MERGE' });
    }
  }

  return {
    site: base,
    staffListId,
    oppListId,
    rolesChoices: mergedRoleChoices,
    rolesChoicesAdded,
    oppItemCount: oppItemsRes.data.d.results.length,
    nonEmptyLegacyOwnersCount: nonEmptyLegacyOwners.length,
    nonEmptyLegacyOwners
  };
}
