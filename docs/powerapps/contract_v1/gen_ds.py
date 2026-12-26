import json, sys, copy, os
S = sys.argv[1]
GUID = "a2e71d8b-d8dc-405b-ab80-763a36dc44f2"
CHOICE_ID = "aa5a2ea4-60fc-46d2-9d41-9c8ee7b5b14a"
NAME = "契約"
# ---- data source
ds = json.load(open(f"{S}/DataSources/物件図面.json", encoding="utf-8"))
d = ds[0]
std = {k: v for k, v in d["ConnectedDataSourceInfoNameMapping"].items() if k.startswith("{") or k in (
    "Author","Author#Claims","CheckoutUser","CheckoutUser#Claims","ComplianceAssetId","Created","Editor","Editor#Claims","ID","Modified","OData__ColorTag","OData__DisplayName","OData__ExtendedDescription")}
custom = {
 "Title":"タイトル","ContractId":"ContractId","ClientRequestId":"ClientRequestId",
 "OData__x9867__x5ba2_ID":"顧客ID","OData__x5546__x8ac7_ID":"商談ID","OData__x7269__x4ef6_ID":"物件ID",
 "OData__x5951__x7d04__x65e5_":"契約日","OData__x5951__x7d04__x72b6__x614b_":"契約状態",
 "OData__x5951__x7d04__x72b6__x614b_#Id":"契約状態 Id","OData__x7a0e__x8fbc__x91d1__x984d_":"税込金額"}
m = dict(std); m.update(custom)
d["ConnectedDataSourceInfoNameMapping"] = dict(sorted(m.items()))
d["Name"] = NAME
json.dump(ds, open(f"{S}/DataSources/{NAME}.json","w",encoding="utf-8"), ensure_ascii=False, indent=2)
# ---- table definition
t = json.load(open(f"{S}/pkgs/TableDefinitions/物件図面.json", encoding="utf-8"))
old = t["TableName"]
meta = json.loads(list(t["DataEntityMetadataJson"].values())[0])
P = meta["schema"]["items"]["properties"]
def rw(title, typ, fmt=None, extra=None, caps=None):
    p = {"title":title,"type":typ}
    if fmt: p["format"]=fmt
    p["x-ms-permission"]="read-write"; p["x-ms-sort"]="asc,desc"
    p["x-ms-capabilities"]={"filterFunctions":caps or ["eq","startswith"]}
    if extra: p.update(extra)
    return p
choice = copy.deepcopy(P["DrawingCategory"]); choice["title"]="契約状態"
choice["properties"]["Value"]["x-ms-dynamic-values"]["parameters"]["id"]=CHOICE_ID
choiceId = copy.deepcopy(P["DrawingCategory#Id"]); choiceId["title"]="契約状態 Id"
newP = {}
for k in ("ID","Title","Modified","Editor#Claims","Editor"): newP[k]=copy.deepcopy(P[k])
newP["ContractId"]=rw("ContractId","string",extra={"maxLength":255})
newP["ClientRequestId"]=rw("ClientRequestId","string",extra={"maxLength":255})
newP["OData__x9867__x5ba2_ID"]=rw("顧客ID","string",extra={"maxLength":255})
newP["OData__x5546__x8ac7_ID"]=rw("商談ID","string",extra={"maxLength":255})
newP["OData__x7269__x4ef6_ID"]=rw("物件ID","string",extra={"maxLength":255})
newP["OData__x5951__x7d04__x65e5_"]=rw("契約日","string","date",caps=["eq","gt","ge","lt","le","ne"])
newP["OData__x5951__x7d04__x72b6__x614b_#Id"]=choiceId
newP["OData__x5951__x7d04__x72b6__x614b_"]=choice
newP["OData__x7a0e__x8fbc__x91d1__x984d_"]=rw("税込金額","number","double",caps=["eq","gt","ge","lt","le","ne"],extra={"maximum":999999999999,"minimum":1})
for k,v in P.items():
    if k not in newP and k in ("OData__ColorTag","ComplianceAssetId","Created","Author#Claims","Author","CheckoutUser#Claims","CheckoutUser","OData__DisplayName") or k.startswith("{"):
        newP.setdefault(k, v)
meta["schema"]["items"]["properties"]=newP
meta["name"]=GUID; meta["title"]=NAME
meta["referencedEntities"]={}
meta["webUrl"]="https://nojimak.sharepoint.com/sites/nojima-crm-sandbox/Lists/List4/AllItems.aspx"
# fix any leftover old guid
s = json.dumps(meta, ensure_ascii=False)
s = s.replace(old, GUID)
t2 = {"DataEntityMetadataJson":{GUID:s},"EntityName":NAME,"TableName":GUID}
json.dump(t2, open(f"{S}/pkgs/TableDefinitions/{NAME}.json","w",encoding="utf-8"), ensure_ascii=False, indent=2)
# ---- connections
cp = f"{S}/Connections/Connections.json"
c = json.load(open(cp, encoding="utf-8"))
for cid, conn in c.items():
    if "datasets" in conn:
        for ds_url, v in conn["datasets"].items():
            v["dataSources"][NAME]={"tableName":GUID}
            v["dataSources"]=dict(sorted(v["dataSources"].items()))
        if NAME not in conn["dataSources"]: conn["dataSources"].append(NAME)
json.dump(c, open(cp,"w",encoding="utf-8"), ensure_ascii=False, indent=2)
print("ok", old, [k for k in newP])
