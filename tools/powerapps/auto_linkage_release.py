"""Generate the Flow07/08 review candidates offline; never deploy or enable flows.

Defaults: Stopped, dryRun=true, dataScope=synthetic. Business mode removes the
test-title dependency but requires a separate, reviewed Off-state deployment.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FLOWS = ROOT / "docs/notifications/flows"
SITE = "https://nojimak.sharepoint.com/sites/nojima-crm-sandbox"
LISTS = {
    "Contracts": "a2e71d8b-d8dc-405b-ab80-763a36dc44f2",
    "Opportunities": "a4717e2c-6ae4-4927-abcb-416e927bc396",
    "Properties": "274d16a4-25c7-426c-9df6-236f291cb48e",
    "WorkHistory": "37f87192-e9ee-43cc-9260-83211c84a63e",
    "AfterService": "6d279634-c169-4acd-9e54-212dd861bd5a",
}
PREFIX = "[AUTO-LINK-TEST]"
SCAN_LIMIT = 5000  # Power Automate Low profile; reaching the limit is a stop, never completeness.
WORK_ID_LIMIT = 230  # synthetic Title: 17-char prefix + 8-char label + WorkId <= 255
CONTRACT_STATUS = "OData__x5951__x7d04__x72b6__x614b_"
CONTRACT_CUSTOMER = "OData__x9867__x5ba2_ID"
CONTRACT_OPP = "OData__x5546__x8ac7_ID"
CONTRACT_PROPERTY = "OData__x7269__x4ef6_ID"
FILES = ("flow07_contract_to_opportunity_won.json", "flow08_work_handover_to_afterservice.json")


def ref(action, field):
    return f"body('{action}')?['{field}']"


def nonblank(value):
    return f"not(empty(trim(string(coalesce({value},'')))))"


def token(value):
    return f"trim(string(coalesce({value},'')))"


def valid_etag(value):
    value = token(value)
    return "and(" + ",".join((f"greater(length({value}),2)", f"startsWith({value},'\"')",
        f"endsWith({value},'\"')", f"equals(sub(length({value}),length(replace({value},'\"',''))),2)",
        *(f"not(contains(uriComponent({value}),'{ch}'))" for ch in ("%0", "%1", "%20", "%7F")))) + ")"


def scope(value):
    test = f"startsWith({token(value)},'{PREFIX}')"
    return f"or(and(equals(parameters('dataScope'),'synthetic'),{test}),and(equals(parameters('dataScope'),'business'),not({test})))"


def conjunction(*clauses):
    if len(clauses) == 1:
        return "@" + clauses[0]
    return "@and(" + ",".join(clauses) + ")"


def after(name=None):
    return {name: ["Succeeded"]} if name else {}


def api(operation, table, params=None, previous=None, pagination=False):
    result = {"type": "OpenApiConnection", "inputs": {
        "host": {"connectionName": "shared_sharepointonline",
                 "apiId": "/providers/Microsoft.PowerApps/apis/shared_sharepointonline", "operationId": operation},
        "parameters": {"dataset": SITE, "table": LISTS[table], **(params or {})},
        "authentication": "@parameters('$authentication')", "retryPolicy": {"type": "none"}},
        "runtimeConfiguration": {"secureData": {"properties": ["inputs", "outputs"]}}, "runAfter": after(previous)}
    if pagination:
        result["runtimeConfiguration"]["paginationPolicy"] = {"minimumItemCount": SCAN_LIMIT}
    return result


def query(table, key, value, previous=None):
    return api("GetItems", table, {"$filter": f"@concat('{key} eq ''',replace(coalesce({value},''),'''',''''''),'''')", "$top": 2}, previous)


def compose(value, previous=None):
    return {"type": "Compose", "inputs": value, "runAfter": after(previous)}


def condition(expression, actions, previous=None, reason="INELIGIBLE", else_eligible=0):
    return {"type": "If", "expression": expression, "actions": actions,
            "else": {"actions": {"Summary_" + reason: compose({"eligibleCount": else_eligible, "writeCount": 0, "reason": reason})}},
            "runAfter": after(previous)}


def unique(*actions):
    return conjunction(*(f"equals(length(coalesce(body('{a}')?['value'],json('[]'))),1)" for a in actions))


def latest_gate(action, fields):
    trigger_etag = token("triggerBody()?['@odata.etag']")
    return conjunction(f"equals({ref(action,'ID')},triggerBody()?['ID'])",
                       nonblank(ref(action, "Modified")),
                       f"equals({ref(action,'Modified')},triggerBody()?['Modified'])",
                       valid_etag(ref(action, "@odata.etag")), valid_etag("triggerBody()?['@odata.etag']"),
                       f"equals({token(ref(action,'@odata.etag'))},{trigger_etag})",
                       scope(ref(action, "Title")), *fields)


def base(name, trigger_name, table, trigger_conditions, actions):
    trigger = api("GetOnUpdatedItems", table)
    trigger.pop("runAfter")
    trigger.update({"splitOn": "@triggerOutputs()?['body/value']",
                    "recurrence": {"frequency": "Minute", "interval": 5},
                    "conditions": [{"expression": x} for x in trigger_conditions]})
    trigger["runtimeConfiguration"]["concurrency"] = {"runs": 1}
    return {"_note": "Item306 review candidate. Off/dry-run/synthetic defaults. Business writes require independent review, schema preflight and separate owner approval; no deployment by this generator.",
            "properties": {"displayName": name, "state": "Stopped", "connectionReferences": {
                "shared_sharepointonline": {"connectionName": "da13587112b84606911abfd361a96fe4", "source": "Embedded",
                                             "id": "/providers/Microsoft.PowerApps/apis/shared_sharepointonline"}},
                "definition": {"$schema": "https://schema.management.azure.com/providers/Microsoft.Logic/schemas/2016-06-01/workflowdefinition.json#",
                               "contentVersion": "2.0.0.0", "parameters": {
                                   "$authentication": {"defaultValue": {}, "type": "SecureObject"},
                                   "dryRun": {"defaultValue": True, "type": "Bool"},
                                   "dataScope": {"defaultValue": "synthetic", "type": "String"}},
                               "triggers": {trigger_name: trigger}, "actions": actions}}}


def build07():
    c = lambda f: ref("Get_Latest_Contract", f)
    o = lambda f: ref("Get_Latest_Opportunity", f)
    p = lambda f: f"first(body('Get_Property')?['value'])?['{f}']"
    schema = json.loads((ROOT / "provisioning/schema/lists.json").read_text(encoding="utf-8"))
    phases = next(f["choices"] for l in schema["lists"] if l["internalName"] == "Opportunities" for f in l["fields"] if f["internalName"] == "Phase")
    phase_values = ",".join("'" + v.replace("'", "''") + "'" for v in phases)
    merge = api("HttpRequest", "Opportunities", previous=None)
    merge["inputs"]["parameters"].pop("table")
    merge["inputs"]["parameters"].update({
        "parameters/method": "POST",
        "parameters/uri": "@concat('_api/web/lists(guid''" + LISTS["Opportunities"] + "'')/items(',string(" + o("ID") + "),')')",
        "parameters/headers": {"Accept": "application/json;odata=nometadata", "Content-Type": "application/json;odata=nometadata",
                               "X-HTTP-Method": "MERGE", "IF-MATCH": "@" + token(o("@odata.etag"))},
        "parameters/body": '{"Phase":"7.契約","Outcome":"成約"}'})
    eligible = conjunction(
        f"equals({o('OpportunityId')},{c(CONTRACT_OPP)})", f"equals({o('CustomerCode')},{c(CONTRACT_CUSTOMER)})",
        f"equals({o('PropertyCode')},{c(CONTRACT_PROPERTY)})", f"equals({p('CustomerCode')},{c(CONTRACT_CUSTOMER)})",
        f"equals(string(coalesce({o('Property')}?['Id'],{o('Property#Id')},{o('PropertyId')},'')),string({p('ID')}))",
        f"empty(string(coalesce({o('WorkId')},{o('WorkId#Id')},{o('WorkIdId')},'')))",
        f"contains(createArray('進行中','成約'),{o('Outcome')}?['Value'])",
        f"contains(createArray({phase_values}),{o('Phase')}?['Value'])",
        f"not(and(equals({o('Phase')}?['Value'],'7.契約'),equals({o('Outcome')}?['Value'],'成約')))",
        valid_etag(o("@odata.etag")), scope(o("Title")), scope(p("Title")))
    unique_actions = {
        "Get_Latest_Opportunity": api("GetItem", "Opportunities", {"id": "@first(body('Get_Opportunity')?['value'])?['ID']"}),
        "Condition_Canonical_Links_And_Eligible_Opportunity": condition(eligible, {
            "Plan_07": compose({"eligibleCount": 1, "writeCount": 0}),
            "Apply_07": condition("@equals(parameters('dryRun'),false)", {
                "Update_Opportunity_To_Won": merge,
                "Summary_07_Applied": compose({"eligibleCount": 1, "writeCount": 1}, "Update_Opportunity_To_Won")},
                "Plan_07", "DRY_RUN_07", else_eligible=1)}, "Get_Latest_Opportunity", "CANONICAL_LINKS_OR_STATE")}
    current_actions = {
        "Get_Opportunity": query("Opportunities", "OpportunityId", c(CONTRACT_OPP)),
        "Get_Property": query("Properties", "PropertyId", c(CONTRACT_PROPERTY), "Get_Opportunity"),
        "Condition_Unique_Parents": condition(unique("Get_Opportunity", "Get_Property"), unique_actions, "Get_Property", "PARENT_CARDINALITY")}
    current = latest_gate("Get_Latest_Contract", [f"equals({c(CONTRACT_STATUS)}?['Value'],'契約済')",
                                                  *(nonblank(c(f)) for f in (CONTRACT_CUSTOMER, CONTRACT_OPP, CONTRACT_PROPERTY))])
    trigger = ["@equals(triggerBody()?['" + CONTRACT_STATUS + "']?['Value'],'契約済')", "@" + scope("triggerBody()?['Title']"),
               conjunction(*(nonblank("triggerBody()?['" + f + "']") for f in ("ID", CONTRACT_CUSTOMER, CONTRACT_OPP, CONTRACT_PROPERTY)))]
    return base("CRM自動連携_07_契約済みを成約へ同期", "When_contract_created_or_modified", "Contracts", trigger, {
        "Get_Latest_Contract": api("GetItem", "Contracts", {"id": "@triggerBody()?['ID']"}),
        "Condition_Current_Contract": condition(current, current_actions, "Get_Latest_Contract", "STALE_CONTRACT")})


def build08():
    w = lambda f: ref("Get_Latest_Work", f)
    p = lambda f: f"first(body('Get_Property')?['value'])?['{f}']"
    # Retain AS-numeric IDs for existing clients. The separate unique request key,
    # not the max+1 allocator or trigger concurrency, prevents duplicate handovers.
    def list_metadata(previous=None):
        read = api("HttpRequest", "AfterService", previous=previous)
        read["inputs"]["parameters"] = {"dataset": SITE, "parameters/method": "GET",
            "parameters/uri": "_api/web/lists(guid'" + LISTS["AfterService"] + "')?$select=ItemCount,LastItemModifiedDate",
            "parameters/headers": {"Accept": "application/json;odata=nometadata"}}
        return read
    scan = api("GetItems", "AfterService", {"$top": SCAN_LIMIT}, previous="Get_AfterService_List_Before", pagination=True)
    valid = {"type": "Query", "runtimeConfiguration": {"secureData": {"properties": ["inputs", "outputs"]}}, "inputs": {"from": "@coalesce(body('Get_All_AfterServiceIds')?['value'],json('[]'))",
              "where": "@and(startsWith(coalesce(item()?['AfterServiceId'],''),'AS-'),greater(length(coalesce(item()?['AfterServiceId'],'')),3),isInt(substring(if(greater(length(coalesce(item()?['AfterServiceId'],'')),3),coalesce(item()?['AfterServiceId'],''),'AS-X'),3)))"}, "runAfter": after("Get_AfterService_List_After")}
    suffix = {"type": "Select", "runtimeConfiguration": {"secureData": {"properties": ["inputs", "outputs"]}}, "inputs": {"from": "@body('Filter_Valid_AfterServiceIds')", "select": "@int(substring(item()?['AfterServiceId'],3))"}, "runAfter": after("Filter_Valid_AfterServiceIds")}
    create = api("PostItem", "AfterService", {
        "item/Title": "@concat(if(equals(parameters('dataScope'),'synthetic'),'[AUTO-LINK-TEST] ',''),'引渡後アフター '," + w("WorkId") + ")",
        "item/AfterServiceId": "@concat('AS-',formatNumber(add(max(union(createArray(0),body('Select_NumericSuffix'))),1),'0000'))",
        "item/HandoverRequestKey": "@concat('FLOW08-HANDOVER:'," + w("WorkId") + ")",
        "item/CustomerCode": "@" + w("CustomerCode"), "item/PropertyCode": "@" + w("PropertyCode"), "item/RelatedWorkCode": "@" + w("WorkId"),
        "item/Status/Value": "未対応", "item/Category/Value": "定期点検", "item/InspectionClass/Value": "1ヶ月点検", "item/IsBillable/Value": "無償",
        "item/ReceivedOn": "@formatDateTime(convertTimeZone(utcNow(),'UTC','Tokyo Standard Time'),'yyyy-MM-dd')",
        "item/ScheduledOn": "@formatDateTime(addToTime(convertTimeZone(" + token(w("CompletedOn")) + ",'UTC','Tokyo Standard Time'),1,'Month'),'yyyy-MM-dd')",
        "item/Summary": "初回アフター（引渡工事から自動起票）"})
    values = "coalesce(body('Get_All_AfterServiceIds')?['value'],json('[]'))"
    fresh = conjunction(f"equals({token(ref('Get_Work_Before_Create','@odata.etag'))},{token(w('@odata.etag'))})",
                        valid_etag(w("@odata.etag")), valid_etag(ref("Get_Work_Before_Create", "@odata.etag")),
                        f"less(length({values}),{SCAN_LIMIT})",
                        f"equals(length({values}),body('Get_AfterService_List_Before')?['ItemCount'])",
                        "equals(body('Get_AfterService_List_Before')?['ItemCount'],body('Get_AfterService_List_After')?['ItemCount'])",
                        nonblank(ref("Get_AfterService_List_Before", "LastItemModifiedDate")),
                        "equals(body('Get_AfterService_List_Before')?['LastItemModifiedDate'],body('Get_AfterService_List_After')?['LastItemModifiedDate'])",
                        "empty(coalesce(body('Get_All_AfterServiceIds')?['@odata.nextLink'],body('Get_All_AfterServiceIds')?['odata.nextLink'],body('Get_All_AfterServiceIds')?['__next'],''))",
                        "less(max(union(createArray(0),body('Select_NumericSuffix'))),9223372036854775807)")
    allocator = {"Get_AfterService_List_Before": list_metadata(), "Get_All_AfterServiceIds": scan,
                 "Get_AfterService_List_After": list_metadata("Get_All_AfterServiceIds"),
                 "Filter_Valid_AfterServiceIds": valid, "Select_NumericSuffix": suffix,
                 "Get_Work_Before_Create": api("GetItem", "WorkHistory", {"id": "@" + w("ID")}, "Select_NumericSuffix"),
                 "Condition_Fresh_Work_And_Complete_Allocation": condition(fresh, {
                     "Plan_08": compose({"eligibleCount": 1, "writeCount": 0}),
                     "Apply_08": condition("@equals(parameters('dryRun'),false)", {
                         "Create_Handover_AfterService": create,
                         "Summary_08_Applied": compose({"eligibleCount": 1, "writeCount": 1}, "Create_Handover_AfterService")}, "Plan_08", "DRY_RUN_08", else_eligible=1)},
                     "Get_Work_Before_Create", "STALE_WORK_OR_SCAN_CAP")}
    parents = condition(conjunction(f"equals({p('CustomerCode')},{w('CustomerCode')})", scope(p("Title"))), {
        "Get_Existing_AfterService": query("AfterService", "RelatedWorkCode", w("WorkId")),
        "Get_Existing_Request": query("AfterService", "HandoverRequestKey", "concat('FLOW08-HANDOVER:'," + w("WorkId") + ")", "Get_Existing_AfterService"),
        "Condition_Not_Already_Linked": condition(conjunction(
            "equals(length(coalesce(body('Get_Existing_AfterService')?['value'],json('[]'))),0)",
            "equals(length(coalesce(body('Get_Existing_Request')?['value'],json('[]'))),0)"), allocator,
            "Get_Existing_Request", "EXISTING_AFTERSERVICE_OR_REQUEST")}, reason="PROPERTY_CUSTOMER_OR_SCOPE")
    actions = {"Get_Property": query("Properties", "PropertyId", w("PropertyCode")),
               "Condition_Unique_Property": condition(unique("Get_Property"), {"Condition_Canonical_Work_Property": parents}, "Get_Property", "PROPERTY_CARDINALITY")}
    current = latest_gate("Get_Latest_Work", [f"equals({w('WorkStatus')}?['Value'],'引き渡し')", nonblank(w("CompletedOn")),
                                             *(nonblank(w(f)) for f in ("WorkId", "CustomerCode", "PropertyCode")),
                                             f"lessOrEquals(length(string(coalesce({w('WorkId')},''))),{WORK_ID_LIMIT})"])
    date_gate = conjunction(f"lessOrEquals(formatDateTime(convertTimeZone({token(w('CompletedOn'))},'UTC','Tokyo Standard Time'),'yyyy-MM-dd'),formatDateTime(convertTimeZone(utcNow(),'UTC','Tokyo Standard Time'),'yyyy-MM-dd'))")
    trigger = ["@equals(triggerBody()?['WorkStatus']?['Value'],'引き渡し')", "@" + scope("triggerBody()?['Title']"),
               conjunction(*(nonblank("triggerBody()?['" + f + "']") for f in ("ID", "WorkId", "CustomerCode", "PropertyCode", "CompletedOn")))]
    guarded_actions = {
        "Get_Latest_Work": api("GetItem", "WorkHistory", {"id": "@triggerBody()?['ID']"}),
        "Condition_Current_Work": condition(current, {"Condition_Completed_Date": condition(date_gate, actions, reason="FUTURE_COMPLETED_DATE")}, "Get_Latest_Work", "STALE_OR_INVALID_WORK")}
    schema_actions = {}
    for field, previous in (("HandoverRequestKey", None), ("AfterServiceId", "Get_HandoverRequestKey_Schema")):
        read = api("HttpRequest", "AfterService", previous=previous)
        read["inputs"]["parameters"] = {"dataset": SITE, "parameters/method": "GET",
            "parameters/uri": "_api/web/lists(guid'" + LISTS["AfterService"] + "')/fields/getbyinternalnameortitle('" + field + "')?$select=InternalName,EnforceUniqueValues,Indexed,TypeAsString",
            "parameters/headers": {"Accept": "application/json;odata=nometadata"}}
        schema_actions["Get_" + field + "_Schema"] = read
    schema_actions["Condition_Unique_Keys_Ready"] = condition(conjunction(*(
        f"and(equals(body('Get_{field}_Schema')?['InternalName'],'{field}'),equals(body('Get_{field}_Schema')?['EnforceUniqueValues'],true),equals(body('Get_{field}_Schema')?['Indexed'],true),equals(body('Get_{field}_Schema')?['TypeAsString'],'Text'))"
        for field in ("HandoverRequestKey", "AfterServiceId"))), guarded_actions, "Get_AfterServiceId_Schema", "UNIQUE_KEYS_NOT_READY")
    return base("CRM自動連携_08_引渡工事からアフターを起票", "When_work_created_or_modified", "WorkHistory", trigger, schema_actions)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Regenerate only the two tracked reference JSON files")
    args = parser.parse_args(argv)
    differences = 0
    for name, flow in zip(FILES, (build07(), build08())):
        text = json.dumps(flow, ensure_ascii=False, indent=2) + "\n"
        path = FLOWS / name
        if args.write:
            path.write_text(text, encoding="utf-8", newline="\n")
        elif path.read_text(encoding="utf-8") != text:
            differences += 1
    print(f"Flow07/08 generated definitions: {differences} differ")
    return int(differences != 0)


if __name__ == "__main__":
    raise SystemExit(main())
