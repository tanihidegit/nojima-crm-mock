import sys
S = sys.argv[1]
out = []
z = [1]
def block(name, typ, props):
    z[0] += 1
    out.append(f"    {name} As {typ}:")
    for k, v in props.items():
        if "\n" in v or "#" in v:
            out.append(f"        {k}: |-")
            for ln in v.split("\n"):
                out.append("            " + ln)
        else:
            out.append(f"        {k}: {v}")
    out.append(f"        ZIndex: ={z[0]}")
    out.append("")
def rect(name, x, y, w, h, fill):
    block(name, "rectangle", {"BorderColor": "=App.Theme.Colors.Darker40", "Fill": f"={fill}", "Height": f"={h}", "Width": f"={w}", "X": f"={x}", "Y": f"={y}"})
def label(name, text, x, y, w, h=22, size=11, color="RGBA(51, 65, 85, 1)", bold=False, extra=None, vis=None):
    p = {"AccessibleLabel": f'={text}' if text.startswith('"') or text.startswith('=') else f'=""',
         "BorderColor": "=App.Theme.Colors.Darker40", "Color": f"={color}", "Font": "=App.Theme.Font"}
    if bold: p["FontWeight"] = "=FontWeight.Bold"
    p.update({"Height": f"={h}", "Size": f"={size}", "Text": text if text.startswith("=") else f'="{text}"', "Width": f"={w}", "X": f"={x}", "Y": f"={y}"})
    if vis: p["Visible"] = f"={vis}"
    if extra: p.update(extra)
    p["AccessibleLabel"] = p["Text"]
    block(name, "label", p)
def button(name, text, x, y, w, onselect, fill="RGBA(24, 54, 96, 1)", color="RGBA(255, 255, 255, 1)", h=44, mode=None, size=13, vis=None):
    p = {"AccessibleLabel": text if text.startswith("=") else f'="{text}"', "BorderColor": "=App.Theme.Colors.Darker40", "BorderThickness": "=1", "Color": f"={color}",
         "DisabledBorderColor": "=RGBA(203, 213, 225, 1)", "DisabledFill": "=RGBA(203, 213, 225, 1)"}
    if mode: p["DisplayMode"] = "=" + mode
    p.update({"Fill": f"={fill}", "Font": "=App.Theme.Font", "FontWeight": "=FontWeight.Bold", "Height": f"={h}", "HoverFill": "=App.Theme.Colors.Darker10",
         "OnSelect": "=" + onselect, "RadiusBottomLeft": "=6", "RadiusBottomRight": "=6", "RadiusTopLeft": "=6", "RadiusTopRight": "=6",
         "Size": f"={size}", "Text": text if text.startswith("=") else f'="{text}"', "Width": f"={w}", "X": f"={x}", "Y": f"={y}"})
    if vis: p["Visible"] = f"={vis}"
    block(name, "button", p)
def combo(name, items, disp, x, y, w, acc):
    block(name, "combobox", {"AccessibleLabel": f'="{acc}"', "BorderColor": "=RGBA(148, 163, 184, 1)", "DefaultSelectedItems": "=Blank()", "DisplayFields": "=" + disp,
        "Font": "=App.Theme.Font", "Height": "=44", "InputTextPlaceholder": '="検索して選択"', "Items": "=" + items, "SearchFields": "=" + disp,
        "SelectMultiple": "=false", "Size": "=13", "Width": f"={w}", "X": f"={x}", "Y": f"={y}"})
def text(name, x, y, w, default, hint, acc, mode=None, h=44, extra=None):
    p = {"AccessibleLabel": f'="{acc}"', "BorderColor": "=RGBA(148, 163, 184, 1)", "BorderThickness": "=1.5", "Default": "=" + default}
    if mode: p["DisplayMode"] = "=" + mode
    p.update({"DisabledBorderColor": "=RGBA(203, 213, 225, 1)", "DisabledColor": "=RGBA(15, 23, 42, 1)", "DisabledFill": "=RGBA(241, 245, 249, 1)",
        "Font": "=App.Theme.Font", "Height": f"={h}", "HintText": f'="{hint}"', "Size": "=14", "Width": f"={w}", "X": f"={x}", "Y": f"={y}"})
    if extra: p.update(extra)
    block(name, "text", p)

# ---------- layout ----------
rect("rectCtHeader", 0, 0, 1366, 68, "RGBA(24, 54, 96, 1)")
button("btnCtBackHeader", "← 顧客カルテへ戻る", 20, 14, 196, 'Set(varCtError, ""); Navigate(Screen1, ScreenTransition.None)', fill="RGBA(255, 255, 255, 0.12)", h=40, size=13)
label("lblCtHeaderTitle", "契約 新規登録", 234, 8, 420, 32, 19, "RGBA(255, 255, 255, 1)", True)
label("lblCtHeaderSub", "顧客・商談・物件を紐づけて契約リストへ登録します（契約IDは自動採番／検証環境）", 234, 40, 900, 22, 11, "RGBA(205, 224, 248, 1)")
rect("rectCtBody", 24, 84, 1318, 640, "RGBA(255, 255, 255, 1)")
# left column: relations
label("lblCtSecRel", "① 紐づけ（顧客 → 商談 / 物件）", 48, 96, 560, 26, 14, "RGBA(24, 54, 96, 1)", True)
label("lblCtCust", "顧客（必須）", 48, 130, 300, 22, 11, bold=True)
combo("cbCtCustomer", "'顧客V1(検証用)'", '["顧客ID", "タイトル"]', 48, 154, 560, "顧客")
label("lblCtOpp", "商談（必須・選択した顧客の商談のみ）", 48, 214, 520, 22, 11, bold=True)
combo("cbCtOpportunity", "Filter(商談, '顧客ID(文字列)' = cbCtCustomer.Selected.顧客ID)", '["商談ID", "タイトル"]', 48, 238, 560, "商談")
label("lblCtProp", "物件（必須・選択した顧客の物件のみ）", 48, 298, 520, 22, 11, bold=True)
combo("cbCtProperty", "Filter(物件, '顧客ID(文字列)' = cbCtCustomer.Selected.顧客ID)", '["物件ID", "タイトル"]', 48, 322, 560, "物件")
label("lblCtRelHint", "顧客を変更すると商談・物件の候補が絞り込まれます。", 48, 376, 560, 22, 10, "RGBA(100, 116, 139, 1)")
# right column: contract data
label("lblCtSecData", "② 契約内容", 680, 96, 560, 26, 14, "RGBA(24, 54, 96, 1)", True)
label("lblCtId", "契約ID（自動採番）", 680, 130, 300, 22, 11, bold=True)
text("txtCtIdAuto", 680, 154, 300, 'Coalesce(varCtNextId, "算出中...")', "", "契約ID", mode="DisplayMode.Disabled")
label("lblCtStatus", "契約状態（新規は起案中固定）", 1000, 130, 300, 22, 11, bold=True)
text("txtCtStatusFixed", 1000, 154, 300, '"起案中"', "", "契約状態", mode="DisplayMode.Disabled")
label("lblCtTitle", "契約名（必須）", 680, 214, 300, 22, 11, bold=True)
text("txtCtTitle", 680, 238, 620, '""', "例：野島邸 新築工事請負契約", "契約名")
label("lblCtDate", "契約日（必須・未来日不可）", 680, 298, 300, 22, 11, bold=True)
block("dpCtDate", "datepicker", {"AccessibleLabel": '="契約日"', "BorderColor": "=RGBA(148, 163, 184, 1)", "DefaultDate": "=Today()", "Font": "=App.Theme.Font", "Format": '="yyyy/mm/dd"',
    "Height": "=44", "IconBackground": "=App.Theme.Colors.Primary", "IconFill": "=App.Theme.Colors.PrimaryForeground", "Size": "=13", "Width": "=300", "X": "=680", "Y": "=322"})
label("lblCtAmount", "税込金額（必須・1〜999,999,999,999の整数円）", 1000, 298, 330, 22, 11, bold=True)
text("txtCtAmount", 1000, 322, 300, '""', "例：35000000", "税込金額", extra={"Format": "=TextFormat.Number"})
label("lblCtAmountView", '="¥" & Text(Value(Coalesce(Trim(txtCtAmount.Text), "0")), "#,##0")', 1000, 370, 300, 22, 11, "RGBA(100, 116, 139, 1)")
# validation messages
label("lblCtValidation", '=If(varCtSaving, "", If(IsBlank(cbCtCustomer.Selected), "顧客を選択してください。", If(IsBlank(cbCtOpportunity.Selected), "商談を選択してください。", If(IsBlank(cbCtProperty.Selected), "物件を選択してください。", If(IsBlank(Trim(txtCtTitle.Text)), "契約名を入力してください。", If(dpCtDate.SelectedDate > Today(), "契約日は未来日にできません。", If(!IsMatch(Trim(txtCtAmount.Text), "^[1-9][0-9]{0,11}$"), "税込金額は1〜999,999,999,999の整数円で入力してください。", "")))))))', 48, 600, 1250, 24, 11, "RGBA(180, 83, 9, 1)", True)
label("lblCtError", "=varCtError", 48, 626, 1250, 44, 11, "RGBA(185, 28, 28, 1)", True, vis="!IsBlank(varCtError)")
SAVE_ENABLE = 'If(varCtSaving || !IsBlank(lblCtValidation.Text) || varCtSaved, DisplayMode.Disabled, DisplayMode.Edit)'
SAVE = ('Set(varCtSaving, true); Set(varCtError, "");\n'
 'With({_last: First(SortByColumns(契約, "ID", SortOrder.Descending))},\n'
 'With({_newId: "CT-" & Text(Coalesce(IfError(Value(Mid(_last.ContractId, 4)), 0), 0) + 1, "000000")},\n'
 'IfError(\n'
 '    Set(varCtSavedRec, Patch(契約, Defaults(契約), {タイトル: Trim(txtCtTitle.Text), ContractId: _newId, ClientRequestId: varCtRequestId, 顧客ID: cbCtCustomer.Selected.顧客ID, 商談ID: cbCtOpportunity.Selected.商談ID, 物件ID: cbCtProperty.Selected.物件ID, 契約日: dpCtDate.SelectedDate, 契約状態: LookUp(Choices(契約.契約状態), Value = "起案中"), 税込金額: Value(Trim(txtCtAmount.Text))}));\n'
 '    Set(varCtSaved, true);\n'
 '    Notify("契約（" & _newId & "）を登録しました", NotificationType.Success),\n'
 '    Set(varCtError, "保存に失敗しました：" & FirstError.Message & "（契約IDが競合した場合は、もう一度保存してください）")\n'
 ')));\n'
 'Set(varCtSaving, false)')
button("btnCtSave", '=If(varCtSaving, "登録中...", If(varCtSaved, "登録済み", "契約を登録する"))', 1040, 672, 280, SAVE, mode=SAVE_ENABLE, h=44)
button("btnCtClear", "入力をクリア", 840, 672, 180, 'Reset(cbCtCustomer); Reset(cbCtOpportunity); Reset(cbCtProperty); Reset(txtCtTitle); Reset(dpCtDate); Reset(txtCtAmount); Set(varCtError, ""); Set(varCtSaved, false); Set(varCtSavedRec, Blank()); Set(varCtRequestId, GUID())', fill="RGBA(100, 116, 139, 1)", mode="If(varCtSaving, DisplayMode.Disabled, DisplayMode.Edit)")
# saved panel + status transitions
rect("rectCtSaved", 48, 410, 1250, 180, "RGBA(238, 244, 251, 1)")
label("lblCtSavedTitle", '=If(varCtSaved, "登録結果と契約状態の更新", "登録後、ここで契約状態を更新できます（起案中 → 契約済 / 取消、契約済 → 取消）")', 64, 418, 1200, 26, 13, "RGBA(24, 54, 96, 1)", True)
label("lblCtSavedInfo", '=If(varCtSaved, "契約ID：" & varCtSavedRec.ContractId & "　／　状態：" & varCtSavedRec.契約状態.Value & "　／　税込金額：¥" & Text(varCtSavedRec.税込金額, "#,##0"), "")', 64, 452, 1200, 26, 12, "RGBA(15, 23, 42, 1)", True)
TRANS_ENABLE = lambda ok: f'If(varCtSaved && varCtBusy = false && ({ok}), DisplayMode.Edit, DisplayMode.Disabled)'
def trans(target, cond):
    return ('Set(varCtBusy, true); Set(varCtError, "");\n'
     'With({_cur: LookUp(契約, ID = varCtSavedRec.ID)},\n'
     f'If({cond.replace("CUR", "_cur.契約状態.Value")},\n'
     '    IfError(\n'
     f'        Set(varCtSavedRec, Patch(契約, _cur, {{契約状態: LookUp(Choices(契約.契約状態), Value = "{target}")}}));\n'
     f'        Notify("契約状態を「{target}」に更新しました", NotificationType.Success),\n'
     '        Set(varCtError, "状態の更新に失敗しました：" & FirstError.Message)\n'
     '    ),\n'
     f'    Set(varCtError, "現在の状態（" & _cur.契約状態.Value & "）から「{target}」へは遷移できません。")\n'
     '));\n'
     'Set(varCtBusy, false)')
button("btnCtToContracted", "契約確定（起案中 → 契約済）", 64, 494, 300, trans("契約済", 'CUR = "起案中"'), fill="RGBA(21, 128, 61, 1)", mode=TRANS_ENABLE('varCtSavedRec.契約状態.Value = "起案中"'))
button("btnCtToCancelled", "取消（→ 取消）", 384, 494, 220, trans("取消", 'CUR = "起案中" || CUR = "契約済"'), fill="RGBA(185, 28, 28, 1)", mode=TRANS_ENABLE('varCtSavedRec.契約状態.Value = "起案中" || varCtSavedRec.契約状態.Value = "契約済"'))
button("btnCtBackAfterSave", "顧客カルテへ戻る", 624, 494, 220, 'Navigate(Screen1, ScreenTransition.None)', fill="RGBA(29, 78, 216, 1)", mode='If(varCtSaved, DisplayMode.Edit, DisplayMode.Disabled)')
label("lblCtTransHint", "取消は終端状態です（取消後は変更できません）。状態更新は最新の状態を再取得して検証してから行います。", 64, 548, 1200, 22, 10, "RGBA(100, 116, 139, 1)")

head = '''scrContractRegister As screen:
    ContentLanguage: =""
    CopilotContext: |-
        ={ ScreenName: Self.Name }
    CopilotPromptSuggestions: =[]
    Fill: =RGBA(241, 245, 249, 1)
    LoadingSpinnerColor: =RGBA(24, 54, 96, 1)
    OnVisible: |-
        =Set(varCtSaving, false); Set(varCtBusy, false); Set(varCtError, ""); Set(varCtSaved, false); Set(varCtSavedRec, Blank()); Set(varCtRequestId, GUID()); Refresh(契約); Set(varCtNextId, "CT-" & Text(Coalesce(IfError(Value(Mid(First(SortByColumns(契約, "ID", SortOrder.Descending)).ContractId, 4)), 0), 0) + 1, "000000")); Reset(cbCtCustomer); Reset(cbCtOpportunity); Reset(cbCtProperty); Reset(txtCtTitle); Reset(dpCtDate); Reset(txtCtAmount)

'''
open(f"{S}/Src/scrContractRegister.fx.yaml", "w", encoding="utf-8").write(head + "\n".join(out))
# editor state order + button on Screen1
p = f"{S}/Other/Src/_EditorState.pa.yaml"
t = open(p, encoding="utf-8").read()
if "scrContractRegister" not in t:
    t = t.rstrip("\n") + "\n    - scrContractRegister\n"
    open(p, "w", encoding="utf-8").write(t)
print("screen ok", len(out))
