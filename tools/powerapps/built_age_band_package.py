"""Build + verify the unmanaged Power Automate solution package for BuiltAgeBand flow09/flow10.

Offline only (stdlib). Reads docs/notifications/flows/flow09/flow10 reference JSON (PR #360) and
emits dist/flows/NojimaBuiltAgeBandRemediation_1_0_0_3.zip. Never contacts SharePoint/Power Automate.

Package guarantees (checked by verify_package):
  * unmanaged solution (v1.0.0.3); both workflows are Draft (StateCode 0 = Off) on import
  * no embedded tenant connection ids: connections are bound through connection references
    (admin maps them to sandbox-owned connections at import)
  * every SharePoint dataset == sandbox site, every table == existing 物件 list GUID
  * dryRun=true, allowLegacyValueMigration=false, maxUpdatesPerRun=50 defaults
  * BuiltAgeBand choices in flow == provisioning/schema/lists.json (SSOT, never modified here)
  * every ZIP part name and Workflow JsonFileName is an ASCII-only OPC-compliant Part URI
Usage: python -X utf8 tools/powerapps/built_age_band_package.py [--build] [--verify ZIP | --verify-deployment ZIP]
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import sys
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from tools.powerapps import built_age_band_sync as sync  # noqa: E402

SANDBOX_SITE = "https://nojimak.sharepoint.com/sites/nojima-crm-sandbox"
PROPERTIES_LIST_GUID = "274d16a4-25c7-426c-9df6-236f291cb48e"
SOLUTION_NAME = "NojimaBuiltAgeBandRemediation"
VERSION = "1.0.0.3"
ZIP_PATH = ROOT / "dist" / "flows" / "NojimaBuiltAgeBandRemediation_1_0_0_3.zip"
FLOWS_DIR = ROOT / "docs" / "notifications" / "flows"
# Fixed GUIDs keep the zip reproducible and re-import an upgrade of the same flows.
FLOWS = [
    ("flow09_property_built_age_band_sync.json", "A7C1D2E3-0901-4B5A-9C11-6F0A5D3E0901"),
    ("flow10_property_built_age_band_annual_sweep.json", "A7C1D2E3-1001-4B5A-9C11-6F0A5D3E1001"),
]
CONN_REFS = {
    "shared_sharepointonline": "nojima_sharedsharepointonline_builtageband",
    "shared_office365": "nojima_sharedoffice365_builtageband",
}
CONN_DISPLAY = {
    "shared_sharepointonline": "SharePoint (BuiltAgeBand sandbox)",
    "shared_office365": "Office 365 Outlook (BuiltAgeBand sandbox)",
}
ZIP_DATE = (2026, 12, 31, 0, 0, 0)
GUID_RE = re.compile(r"^[0-9A-F]{8}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{12}$")
OPC_SEGMENT_RE = re.compile(r"^[A-Za-z0-9._-]+$")
OPC_CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"


def validate_opc_part_uri(part_uri: str) -> Optional[str]:
    """Return an error reason if part_uri violates ECMA-376 Part 2 OPC rules (strict ASCII subset)."""
    if not isinstance(part_uri, str) or not part_uri:
        return "empty part URI"
    if not part_uri.startswith("/"):
        return "part URI must start with '/'"
    if part_uri.endswith("/"):
        return "part URI must not end with '/'"
    if "\\" in part_uri:
        return "part URI must not contain backslash"
    if any(ord(ch) < 0x20 or ord(ch) >= 0x7F for ch in part_uri):
        return "part URI contains non-ASCII or control characters"
    if len(part_uri) > 200:
        return f"part URI too long ({len(part_uri)} > 200)"
    for seg in part_uri[1:].split("/"):
        if not seg:
            return "part URI contains empty segment"
        if seg in (".", ".."):
            return f"part URI contains relative segment {seg!r}"
        if seg.endswith("."):
            return f"part URI segment {seg!r} must not end with '.'"
        if not OPC_SEGMENT_RE.match(seg):
            return f"part URI segment {seg!r} contains disallowed OPC/URI characters"
    return None


def _wf_file(source_fname: str, guid: str) -> str:
    """Return an ASCII-only OPC-compliant workflow part path under Workflows/."""
    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", Path(source_fname).stem).strip("._-")
    if not stem:
        stem = "workflow"
    return f"Workflows/{stem}-{guid}.json"


def to_solution_workflow(flow: Dict[str, Any]) -> Dict[str, Any]:
    """Convert reference flow JSON into solution clientdata (connection references, no embedded ids)."""
    props = flow["properties"]
    defn = copy.deepcopy(props["definition"])
    defn["parameters"]["$connections"] = {"defaultValue": {}, "type": "Object"}
    refs = {
        k: {
            "runtimeSource": "embedded",
            "connection": {"connectionReferenceLogicalName": CONN_REFS[k]},
            "api": {"name": k},
        }
        for k in props["connectionReferences"]
    }
    return {"properties": {"connectionReferences": refs, "definition": defn, "templateName": None}, "schemaVersion": "1.0.0.0"}


def _customizations(wf: List[Dict[str, str]]) -> str:
    out = ['<?xml version="1.0" encoding="utf-8"?>', '<ImportExportXml xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">',
           "  <Entities></Entities>", "  <Roles></Roles>", "  <Workflows>"]
    for w in wf:
        xml_name = escape(w["name"], {'"': "&quot;"})
        out += [
            f'    <Workflow WorkflowId="{{{w["guid"].lower()}}}" Name="{xml_name}">',
            f'      <JsonFileName>/{w["file"]}</JsonFileName>',
            "      <Type>1</Type><Subtype>0</Subtype><Category>5</Category><Mode>0</Mode><Scope>4</Scope>",
            "      <OnDemand>0</OnDemand><TriggerOnCreate>0</TriggerOnCreate><TriggerOnDelete>0</TriggerOnDelete>",
            "      <AsyncAutodelete>0</AsyncAutodelete><SyncWorkflowLogOnFailure>0</SyncWorkflowLogOnFailure>",
            "      <StateCode>0</StateCode><StatusCode>1</StatusCode><RunAs>1</RunAs><IsTransacted>1</IsTransacted>",
            "      <IntroducedVersion>1.0</IntroducedVersion><IsCustomizable>1</IsCustomizable><BusinessProcessType>0</BusinessProcessType>",
            "      <IsCustomProcessingStepAllowedForOtherPublishers>1</IsCustomProcessingStepAllowedForOtherPublishers>",
            "      <PrimaryEntity>none</PrimaryEntity>",
            f'      <LocalizedNames><LocalizedName languagecode="1033" description="{xml_name}" /></LocalizedNames>',
            "    </Workflow>",
        ]
    out += ["  </Workflows>", "  <connectionreferences>"]
    for k, logical in CONN_REFS.items():
        out += [
            f'    <connectionreference connectionreferencelogicalname="{logical}">',
            f"      <connectionreferencedisplayname>{CONN_DISPLAY[k]}</connectionreferencedisplayname>",
            f"      <connectorid>/providers/Microsoft.PowerApps/apis/{k}</connectorid>",
            "      <iscustomizable>1</iscustomizable><statecode>0</statecode><statuscode>1</statuscode>",
            "    </connectionreference>",
        ]
    out += ["  </connectionreferences>", "  <Languages><Language>1041</Language></Languages>", "</ImportExportXml>"]
    return "\n".join(out) + "\n"


def _solution_xml(wf: List[Dict[str, str]]) -> str:
    roots = "\n".join(f'      <RootComponent type="29" id="{{{w["guid"].lower()}}}" behavior="0" />' for w in wf)
    return f"""<?xml version="1.0" encoding="utf-8"?>
<ImportExportXml version="9.2.0.0" SolutionPackageVersion="9.2" languagecode="1041" generatedBy="CrmLive" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <SolutionManifest>
    <UniqueName>{SOLUTION_NAME}</UniqueName>
    <LocalizedNames><LocalizedName description="Nojima CRM BuiltAgeBand Remediation (sandbox)" languagecode="1033" /></LocalizedNames>
    <Descriptions><Description description="Disabled-on-import flow09/flow10 BuiltAgeBand remediation. Sandbox site only." languagecode="1033" /></Descriptions>
    <Version>{VERSION}</Version>
    <Managed>0</Managed>
    <Publisher>
      <UniqueName>nojima</UniqueName>
      <LocalizedNames><LocalizedName description="Nojima" languagecode="1033" /></LocalizedNames>
      <Descriptions />
      <EMailAddress xsi:nil="true"></EMailAddress>
      <SupportingWebsiteUrl xsi:nil="true"></SupportingWebsiteUrl>
      <CustomizationPrefix>nojima</CustomizationPrefix>
      <CustomizationOptionValuePrefix>10870</CustomizationOptionValuePrefix>
      <Addresses />
    </Publisher>
    <RootComponents>
{roots}
    </RootComponents>
    <MissingDependencies />
  </SolutionManifest>
</ImportExportXml>
"""


_CONTENT_TYPES = ('<?xml version="1.0" encoding="utf-8"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                  '<Default Extension="xml" ContentType="application/octet-stream" /><Default Extension="json" ContentType="application/octet-stream" /></Types>\n')


def build_files() -> Dict[str, bytes]:
    files: Dict[str, bytes] = {}
    wf: List[Dict[str, str]] = []
    for fname, guid in FLOWS:
        flow = json.loads((FLOWS_DIR / fname).read_text(encoding="utf-8"))
        name = flow["properties"]["displayName"]
        rel = _wf_file(fname, guid)
        files[rel] = (json.dumps(to_solution_workflow(flow), ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        wf.append({"name": name, "guid": guid, "file": rel})
    files["[Content_Types].xml"] = _CONTENT_TYPES.encode("utf-8")
    files["solution.xml"] = _solution_xml(wf).encode("utf-8")
    files["customizations.xml"] = _customizations(wf).encode("utf-8")
    return files


def build(zip_path: Path = ZIP_PATH) -> Path:
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in sorted(build_files().items()):
            zi = zipfile.ZipInfo(name, ZIP_DATE)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            z.writestr(zi, data)
    return zip_path


def _walk(o: Any):
    if isinstance(o, dict):
        for k, v in o.items():
            yield k, v
            yield from _walk(v)
    elif isinstance(o, list):
        for v in o:
            yield from _walk(v)


def verify_package(zip_path: Path, root: Path = ROOT) -> List[Dict[str, str]]:
    v: List[Dict[str, str]] = []

    def fail(code: str, msg: str) -> None:
        v.append({"code": code, "message": msg})

    if not zip_path.is_file():
        return [{"code": "PKG_MISSING", "message": str(zip_path)}]
    with zipfile.ZipFile(zip_path) as z:
        if z.testzip() is not None:
            fail("PKG_CORRUPT", "zip CRC failure")
        names = set(z.namelist())
        for req in ("[Content_Types].xml", "solution.xml", "customizations.xml"):
            if req not in names:
                fail("PKG_MISSING_PART", req)
        if v:
            return v
        ssot = sync.load_ssot_built_age_band_choices(root / "provisioning" / "schema" / "lists.json")
        try:
            ct = ET.fromstring(z.read("[Content_Types].xml"))
            sol = ET.fromstring(z.read("solution.xml"))
            cust = ET.fromstring(z.read("customizations.xml"))
        except ET.ParseError as e:
            return [{"code": "PKG_XML_INVALID", "message": str(e)}]
        default_exts = {
            (el.get("Extension") or "").lower()
            for el in ct.findall(f"{{{OPC_CT_NS}}}Default")
            if el.get("Extension")
        }
        override_parts = {
            (el.get("PartName") or "").lower()
            for el in ct.findall(f"{{{OPC_CT_NS}}}Override")
            if el.get("PartName")
        }
        seen_ci: set[str] = set()
        for zi in z.infolist():
            entry = zi.filename
            low = entry.lower()
            if low in seen_ci:
                fail("PKG_OPC_DUPLICATE_PART", f"duplicate case-insensitive OPC entry: {entry}")
            seen_ci.add(low)
            if entry == "[Content_Types].xml":
                continue
            if entry.startswith("/") or entry.endswith("/") or "\\" in entry:
                fail("PKG_OPC_URI_INVALID", f"invalid ZIP OPC entry path: {entry!r}")
                continue
            uri_err = validate_opc_part_uri("/" + entry)
            if uri_err:
                fail("PKG_OPC_URI_INVALID", f"{entry!r}: {uri_err}")
            if zi.flag_bits & 0x800:
                fail("PKG_OPC_URI_INVALID", f"{entry!r}: UTF-8 filename flag set (part name must be ASCII)")
            ext = Path(entry).suffix.lstrip(".").lower()
            if ext not in default_exts and ("/" + entry).lower() not in override_parts:
                fail("PKG_OPC_CONTENT_TYPE_MISSING", f"{entry!r}: no [Content_Types].xml mapping for .{ext}")
        if sol.findtext(".//SolutionManifest/UniqueName") != SOLUTION_NAME:
            fail("SOL_NAME", "unexpected solution unique name")
        if sol.findtext(".//SolutionManifest/Version") != VERSION:
            fail("SOL_VERSION", f"unexpected solution version {sol.findtext('.//SolutionManifest/Version')!r} != {VERSION!r}")
        if sol.findtext(".//SolutionManifest/Managed") != "0":
            fail("SOL_MANAGED", "solution must be unmanaged (Managed=0)")
        roots = {r.get("id", "").strip("{}").upper() for r in sol.findall(".//RootComponent") if r.get("type") == "29"}
        wf_nodes = cust.findall(".//Workflows/Workflow")
        cust_ids = {w.get("WorkflowId", "").strip("{}").upper() for w in wf_nodes}
        expected_by_guid = {g: "/" + _wf_file(fname, g) for fname, g in FLOWS}
        expected = set(expected_by_guid)
        if roots != expected or cust_ids != expected:
            fail("SOL_WORKFLOW_SET", f"root={sorted(roots)} customizations={sorted(cust_ids)} expected={sorted(expected)}")
        for w in wf_nodes:
            if w.findtext("StateCode") != "0":
                fail("WF_NOT_OFF", f"{w.get('Name')} StateCode must be 0 (Draft/Off)")
            if w.findtext("Category") != "5":
                fail("WF_CATEGORY", f"{w.get('Name')} must be Category 5 (modern flow)")
            raw_jf = w.findtext("JsonFileName") or ""
            jf_err = validate_opc_part_uri(raw_jf)
            if jf_err:
                fail("WF_JSON_URI_INVALID", f"{w.get('Name')}: {raw_jf!r} ({jf_err})")
            wf_guid = (w.get("WorkflowId") or "").strip("{}").upper()
            expected_jf = expected_by_guid.get(wf_guid)
            if expected_jf and raw_jf != expected_jf:
                fail("WF_JSON_URI_MISMATCH", f"{w.get('Name')}: {raw_jf!r} != expected {expected_jf!r}")
            jf = raw_jf.lstrip("/")
            if jf not in names:
                fail("WF_JSON_MISSING", jf)
        refs = {c.get("connectionreferencelogicalname"): c.findtext("connectorid") for c in cust.findall(".//connectionreferences/connectionreference")}
        if set(refs) != set(CONN_REFS.values()):
            fail("CONNREF_SET", f"connection references {sorted(refs)}")
        for k, logical in CONN_REFS.items():
            if refs.get(logical) != f"/providers/Microsoft.PowerApps/apis/{k}":
                fail("CONNREF_CONNECTOR", f"{logical} -> {refs.get(logical)}")

        flows: Dict[str, Dict[str, Any]] = {}
        for fname, guid in FLOWS:
            rel = _wf_file(fname, guid)
            if rel not in names:
                fail("WF_FILE_MISSING", rel)
                continue
            raw = z.read(rel).decode("utf-8")
            doc = json.loads(raw)
            flows[fname] = doc
            p = doc.get("properties", {})
            defn = p.get("definition", {})
            if "state" in p:
                fail("WF_STATE_IN_JSON", f"{fname}: state must not be in clientdata; Off comes from customizations StateCode 0")
            if re.search(r"[0-9a-f]{32}", raw):
                fail("WF_EMBEDDED_CONNECTION_ID", f"{fname}: 32-hex connection id embedded")
            for k, ref_ in p.get("connectionReferences", {}).items():
                if ref_.get("connection", {}).get("connectionReferenceLogicalName") != CONN_REFS.get(k) or ref_.get("runtimeSource") != "embedded":
                    fail("WF_CONNREF_BINDING", f"{fname}: {k} not bound to package connection reference")
            prm = defn.get("parameters", {})
            if prm.get("dryRun", {}).get("defaultValue") is not True:
                fail("WF_DRYRUN_DEFAULT", fname)
            if prm.get("allowLegacyValueMigration", {}).get("defaultValue") is not False:
                fail("WF_LEGACY_DEFAULT", fname)
            if "maxUpdatesPerRun" in prm and prm["maxUpdatesPerRun"].get("defaultValue") != 50:
                fail("WF_CAP_DEFAULT", fname)
            seen_sp = 0
            for k, val in _walk(defn):
                if k == "dataset":
                    seen_sp += 1
                    if val != SANDBOX_SITE:
                        fail("WF_SITE_BINDING", f"{fname}: dataset {val!r} != sandbox site")
                if k == "table" and val != PROPERTIES_LIST_GUID:
                    fail("WF_LIST_BINDING", f"{fname}: table {val!r} != 物件 list {PROPERTIES_LIST_GUID}")
                if isinstance(val, str) and re.search(r"sharepoint\.com", val) and not val.startswith(SANDBOX_SITE):
                    fail("WF_FOREIGN_SITE", f"{fname}: {val}")
            if seen_sp == 0:
                fail("WF_NO_SP_BINDING", fname)
            for k, val in _walk(defn):
                if k == "operationId" and val in ("PostItem", "DeleteItem", "DeleteFile"):
                    fail("WF_DESTRUCTIVE_OP", f"{fname}: {val}")
            # Behavioural static invariants reused from PR #360 verifier (state re-injected as Stopped).
            shim = {"properties": {**p, "state": "Stopped"}}
            fn = sync.verify_flow09 if fname.startswith("flow09") else sync.verify_flow10
            for x in fn(shim, ssot):
                fail("REUSED_" + x["code"], x["message"])
            blob = json.dumps(defn, ensure_ascii=False)
            for c in ssot:
                if c not in blob:
                    fail("WF_SSOT_CHOICE_MISSING", f"{fname}: {c}")
        if ssot != sync.SSOT_ALL_BANDS:
            fail("SSOT_DRIFT", f"{ssot}")
    return v


def verify_deployment(zip_path: Path) -> List[Dict[str, str]]:
    """Only the current canonical filename and exact reviewed source parts may deploy.

    Structural --verify remains available for PAC round trips. Historical ZIPs
    are retained for evidence; renaming one does not make it deployable.
    """
    violations = verify_package(zip_path)
    if zip_path.name != ZIP_PATH.name:
        violations.append({"code": "DEPLOY_FILENAME", "message": f"deploy only {ZIP_PATH.name}; older archives are deprecated"})
    if not violations:
        with zipfile.ZipFile(zip_path) as archive:
            actual = {name: archive.read(name) for name in archive.namelist()}
        if actual != build_files():
            violations.append({"code": "DEPLOY_SOURCE_MISMATCH", "message": "ZIP parts differ from current sources; version alone is insufficient"})
    return violations


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--build", action="store_true", help="rebuild the zip, then verify it")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--verify", type=Path, help="structural validation, including offline PAC round trips")
    mode.add_argument("--verify-deployment", type=Path, help="require current canonical filename and exact source parts; use before approved deployment")
    a = ap.parse_args(argv)
    target = a.verify_deployment or a.verify or ZIP_PATH
    if a.build:
        sys.stdout.write(f"built {build(target)}\n")
    viol = verify_deployment(target) if a.verify_deployment else verify_package(target)
    for x in viol:
        sys.stdout.write(f"FAIL [{x['code']}]: {x['message']}\n")
    if not viol:
        sys.stdout.write(f"OK: {target.name} passes BuiltAgeBand package checks (unmanaged, flows Off, sandbox-only).\n")
    return 1 if viol else 0


if __name__ == "__main__":
    raise SystemExit(main())
