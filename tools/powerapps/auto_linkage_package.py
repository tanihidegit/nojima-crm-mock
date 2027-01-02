"""Build + verify the unmanaged in-place update Solution ZIP for CRM auto-linkage Flow07/Flow08.

Offline only (stdlib). Never contacts Dataverse/SharePoint/Power Automate and never imports anything.
Target facts (read-only `pac env fetch`, Default environment 6688ec74-1f29-4f33-b0d1-95b704a57218, 2027-01-02):
  * solution NojimaCRM_AutoLinkage_Sandbox v1.0.0.0, unmanaged, publisher DefaultPublisherorg6d54f206 (prefix new, 10000)
  * Flow07 c99aca1e-6d61-56d0-88e2-9f4821f41839 and Flow08 2600939b-4909-5543-92c8-24a07723eae5 are
    unmanaged Draft workflows already members of that solution (no other solution owns them)
  * connection reference new_sharedsharepointonline_9c18c (shared_sharepointonline) is a member of it
Importing this package with the same UniqueName / WorkflowIds therefore updates the two existing flows in place
(no duplicate flow). Flows stay Draft (StateCode 0) on import; turning them On is a separate manual approval.

Modes (definition-level parameter defaults only):
  default         dryRun=true  dataScope=synthetic  -> dist/flows/ (tracked, initial import)
  synthetic-live  dryRun=false dataScope=synthetic  -> external --out only
  business-dryrun dryRun=true  dataScope=business   -> external --out only
  business-live   dryRun=false dataScope=business   -> external --out only, needs --confirm-business-write
Usage:
  python -X utf8 tools/powerapps/auto_linkage_package.py --build
  python -X utf8 tools/powerapps/auto_linkage_package.py --verify [ZIP] [--mode M]
  python -X utf8 tools/powerapps/auto_linkage_package.py --verify-deployment [ZIP] [--mode M]
  python -X utf8 tools/powerapps/auto_linkage_package.py --build --mode synthetic-live --out C:/outside/repo/x.zip
"""
from __future__ import annotations

import argparse
import copy
import hashlib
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
from tools.powerapps import auto_linkage_release as rel  # noqa: E402
from tools.powerapps.built_age_band_package import OPC_CT_NS, validate_opc_part_uri  # noqa: E402

ENVIRONMENT_ID = "6688ec74-1f29-4f33-b0d1-95b704a57218"
SOLUTION_NAME = "NojimaCRM_AutoLinkage_Sandbox"
SOLUTION_DISPLAY = "NojimaCRM_AutoLinkage_Sandbox"
VERSION = "1.0.0.1"
PUBLISHER = {"unique": "DefaultPublisherorg6d54f206", "prefix": "new", "option_prefix": "10000"}
CONN_KEY = "shared_sharepointonline"
CONN_LOGICAL = "new_sharedsharepointonline_9c18c"
CONN_DISPLAY = "SharePoint NojimaCRM_AutoLinkage_Sandbox-9c18c"
FLOWS_DIR = rel.FLOWS
# (source file, existing Dataverse WorkflowId as found by pac env fetch)
FLOWS = [
    ("flow07_contract_to_opportunity_won.json", "c99aca1e-6d61-56d0-88e2-9f4821f41839"),
    ("flow08_work_handover_to_afterservice.json", "2600939b-4909-5543-92c8-24a07723eae5"),
]
MODES = {
    "default": (True, "synthetic"),
    "synthetic-live": (False, "synthetic"),
    "business-dryrun": (True, "business"),
    "business-live": (False, "business"),
}
DEFAULT_MODE = "default"
ZIP_PATH = ROOT / "dist" / "flows" / "NojimaCRM_AutoLinkage_Sandbox_1_0_0_1.zip"
ZIP_DATE = (2027, 1, 1, 0, 0, 0)
ALLOWED_TABLES = set(rel.LISTS.values())
FORBIDDEN_OPS = {"DeleteItem", "DeleteFile"}
_ZIP_REQUIRED = ("[Content_Types].xml", "solution.xml", "customizations.xml")
_CONTENT_TYPES = ('<?xml version="1.0" encoding="utf-8"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                  '<Default Extension="xml" ContentType="application/octet-stream" /><Default Extension="json" ContentType="application/octet-stream" /></Types>\n')


def wf_file(source_fname: str, guid: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", Path(source_fname).stem).strip("._-") or "workflow"
    return f"Workflows/{stem}-{guid.upper()}.json"


def is_inside_repo(path: Path) -> bool:
    try:
        Path(path).resolve().relative_to(ROOT.resolve())
        return True
    except ValueError:
        return False


def _walk(o: Any):
    if isinstance(o, dict):
        for k, v in o.items():
            yield k, v
            yield from _walk(v)
    elif isinstance(o, list):
        for v in o:
            yield from _walk(v)


def to_solution_workflow(flow: Dict[str, Any], mode: str = DEFAULT_MODE) -> Dict[str, Any]:
    """Source reference JSON -> solution clientdata: connection reference binding, no tenant connection id, mode defaults."""
    dry, scope = MODES[mode]
    props = flow["properties"]
    defn = copy.deepcopy(props["definition"])
    prm = defn["parameters"]
    prm["$connections"] = {"defaultValue": {}, "type": "Object"}
    prm["dryRun"]["defaultValue"] = dry
    prm["dataScope"]["defaultValue"] = scope
    refs = {k: {"runtimeSource": "embedded", "connection": {"connectionReferenceLogicalName": CONN_LOGICAL}, "api": {"name": k}}
            for k in props["connectionReferences"]}
    return {"properties": {"connectionReferences": refs, "definition": defn, "templateName": None}, "schemaVersion": "1.0.0.0"}


def _customizations(wf: List[Dict[str, str]]) -> str:
    out = ['<?xml version="1.0" encoding="utf-8"?>', '<ImportExportXml xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">',
           "  <Entities></Entities>", "  <Roles></Roles>", "  <Workflows>"]
    for w in wf:
        n = escape(w["name"], {'"': "&quot;"})
        out += [
            f'    <Workflow WorkflowId="{{{w["guid"].lower()}}}" Name="{n}">',
            f'      <JsonFileName>/{w["file"]}</JsonFileName>',
            "      <Type>1</Type><Subtype>0</Subtype><Category>5</Category><Mode>0</Mode><Scope>4</Scope>",
            "      <OnDemand>0</OnDemand><TriggerOnCreate>0</TriggerOnCreate><TriggerOnDelete>0</TriggerOnDelete>",
            "      <AsyncAutodelete>0</AsyncAutodelete><SyncWorkflowLogOnFailure>0</SyncWorkflowLogOnFailure>",
            "      <StateCode>0</StateCode><StatusCode>1</StatusCode><RunAs>1</RunAs><IsTransacted>1</IsTransacted>",
            "      <IntroducedVersion>1.0</IntroducedVersion><IsCustomizable>1</IsCustomizable><BusinessProcessType>0</BusinessProcessType>",
            "      <IsCustomProcessingStepAllowedForOtherPublishers>1</IsCustomProcessingStepAllowedForOtherPublishers>",
            "      <PrimaryEntity>none</PrimaryEntity>",
            f'      <LocalizedNames><LocalizedName languagecode="1033" description="{n}" /></LocalizedNames>',
            "    </Workflow>",
        ]
    out += ["  </Workflows>", "  <connectionreferences>",
            f'    <connectionreference connectionreferencelogicalname="{CONN_LOGICAL}">',
            f"      <connectionreferencedisplayname>{CONN_DISPLAY}</connectionreferencedisplayname>",
            f"      <connectorid>/providers/Microsoft.PowerApps/apis/{CONN_KEY}</connectorid>",
            "      <iscustomizable>1</iscustomizable><statecode>0</statecode><statuscode>1</statuscode>",
            "    </connectionreference>", "  </connectionreferences>",
            "  <Languages><Language>1041</Language></Languages>", "</ImportExportXml>"]
    return "\n".join(out) + "\n"


def _solution_xml(wf: List[Dict[str, str]]) -> str:
    roots = "\n".join(f'      <RootComponent type="29" id="{{{w["guid"].lower()}}}" behavior="0" />' for w in wf)
    p = PUBLISHER
    return f"""<?xml version="1.0" encoding="utf-8"?>
<ImportExportXml version="9.2.0.0" SolutionPackageVersion="9.2" languagecode="1041" generatedBy="CrmLive" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <SolutionManifest>
    <UniqueName>{SOLUTION_NAME}</UniqueName>
    <LocalizedNames><LocalizedName description="{SOLUTION_DISPLAY}" languagecode="1033" /></LocalizedNames>
    <Descriptions />
    <Version>{VERSION}</Version>
    <Managed>0</Managed>
    <Publisher>
      <UniqueName>{p["unique"]}</UniqueName>
      <LocalizedNames><LocalizedName description="{p["unique"]}" languagecode="1033" /></LocalizedNames>
      <Descriptions />
      <EMailAddress xsi:nil="true"></EMailAddress>
      <SupportingWebsiteUrl xsi:nil="true"></SupportingWebsiteUrl>
      <CustomizationPrefix>{p["prefix"]}</CustomizationPrefix>
      <CustomizationOptionValuePrefix>{p["option_prefix"]}</CustomizationOptionValuePrefix>
      <Addresses />
    </Publisher>
    <RootComponents>
{roots}
    </RootComponents>
    <MissingDependencies />
  </SolutionManifest>
</ImportExportXml>
"""


def load_sources(flows_dir: Path = FLOWS_DIR) -> Dict[str, Dict[str, Any]]:
    return {f: json.loads((flows_dir / f).read_text(encoding="utf-8")) for f, _ in FLOWS}


def build_files(mode: str = DEFAULT_MODE, flows_dir: Path = FLOWS_DIR) -> Dict[str, bytes]:
    if mode not in MODES:
        raise ValueError(f"unknown mode {mode!r}")
    files: Dict[str, bytes] = {}
    wf: List[Dict[str, str]] = []
    for fname, guid in FLOWS:
        flow = json.loads((flows_dir / fname).read_text(encoding="utf-8"))
        rel_path = wf_file(fname, guid)
        files[rel_path] = (json.dumps(to_solution_workflow(flow, mode), ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        wf.append({"name": flow["properties"]["displayName"], "guid": guid, "file": rel_path})
    files["[Content_Types].xml"] = _CONTENT_TYPES.encode("utf-8")
    files["solution.xml"] = _solution_xml(wf).encode("utf-8")
    files["customizations.xml"] = _customizations(wf).encode("utf-8")
    return files


def guard_output(zip_path: Path, mode: str, confirm_business_write: bool = False) -> None:
    """Misdeployment guards: only the default package may live in the repo; business writes need explicit confirmation."""
    if mode != DEFAULT_MODE and is_inside_repo(zip_path):
        raise SystemExit(f"REFUSED: mode {mode!r} must be built outside the repository (--out), got {zip_path}")
    if mode == "business-live" and not confirm_business_write:
        raise SystemExit("REFUSED: business-live requires --confirm-business-write (separate owner approval)")
    if mode != DEFAULT_MODE:
        tag = mode.replace("-", "_")
        if tag not in zip_path.name:
            raise SystemExit(f"REFUSED: output file name must contain {tag!r} to prevent mix-ups, got {zip_path.name}")


def build(zip_path: Path = ZIP_PATH, mode: str = DEFAULT_MODE, confirm_business_write: bool = False) -> Path:
    guard_output(Path(zip_path), mode, confirm_business_write)
    zip_path = Path(zip_path)
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_STORED) as z:
        for name, data in sorted(build_files(mode).items()):
            zi = zipfile.ZipInfo(name, ZIP_DATE)
            zi.compress_type = zipfile.ZIP_STORED  # stored: byte-identical across zlib versions/platforms
            zi.external_attr = 0o644 << 16
            zi.create_system = 3  # fixed: header bytes must not depend on the build OS
            z.writestr(zi, data)
    return zip_path


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def verify_package(zip_path: Path, mode: str = DEFAULT_MODE) -> List[Dict[str, str]]:
    v: List[Dict[str, str]] = []

    def fail(code: str, msg: str) -> None:
        v.append({"code": code, "message": msg})

    zip_path = Path(zip_path)
    if mode not in MODES:
        return [{"code": "MODE_UNKNOWN", "message": mode}]
    if not zip_path.is_file():
        return [{"code": "PKG_MISSING", "message": str(zip_path)}]
    if mode != DEFAULT_MODE and is_inside_repo(zip_path):
        fail("MODE_IN_REPO", f"non-default mode {mode} package must not live inside the repository")
    try:
        z = zipfile.ZipFile(zip_path)
    except zipfile.BadZipFile as e:
        return [{"code": "PKG_CORRUPT", "message": str(e)}]
    with z:
        if z.testzip() is not None:
            fail("PKG_CORRUPT", "zip CRC failure")
        names = set(z.namelist())
        for req in _ZIP_REQUIRED:
            if req not in names:
                fail("PKG_MISSING_PART", req)
        if v:
            return v
        try:
            ct = ET.fromstring(z.read("[Content_Types].xml"))
            sol = ET.fromstring(z.read("solution.xml"))
            cust = ET.fromstring(z.read("customizations.xml"))
        except ET.ParseError as e:
            return v + [{"code": "PKG_XML_INVALID", "message": str(e)}]
        exts = {(e.get("Extension") or "").lower() for e in ct.findall(f"{{{OPC_CT_NS}}}Default") if e.get("Extension")}
        overrides = {(e.get("PartName") or "").lower() for e in ct.findall(f"{{{OPC_CT_NS}}}Override") if e.get("PartName")}
        seen: set = set()
        for zi in z.infolist():
            entry = zi.filename
            if entry.lower() in seen:
                fail("PKG_OPC_DUPLICATE_PART", entry)
            seen.add(entry.lower())
            if entry == "[Content_Types].xml":
                continue
            if entry.startswith("/") or entry.endswith("/") or "\\" in entry:
                fail("PKG_OPC_URI_INVALID", f"invalid ZIP OPC entry path: {entry!r}")
                continue
            err = validate_opc_part_uri("/" + entry)
            if err:
                fail("PKG_OPC_URI_INVALID", f"{entry!r}: {err}")
            if zi.flag_bits & 0x800:
                fail("PKG_OPC_URI_INVALID", f"{entry!r}: UTF-8 filename flag set")
            ext = Path(entry).suffix.lstrip(".").lower()
            if ext not in exts and ("/" + entry).lower() not in overrides:
                fail("PKG_OPC_CONTENT_TYPE_MISSING", f"{entry!r}: no content type for .{ext}")
        m = sol.find(".//SolutionManifest")
        if m is None or m.findtext("UniqueName") != SOLUTION_NAME:
            fail("SOL_NAME", "solution UniqueName must equal existing NojimaCRM_AutoLinkage_Sandbox")
        if sol.findtext(".//SolutionManifest/Version") != VERSION:
            fail("SOL_VERSION", f"version != {VERSION}")
        if sol.findtext(".//SolutionManifest/Managed") != "0":
            fail("SOL_MANAGED", "solution must be unmanaged (Managed=0)")
        pub = sol.find(".//SolutionManifest/Publisher")
        if pub is None or (pub.findtext("UniqueName"), pub.findtext("CustomizationPrefix"), pub.findtext("CustomizationOptionValuePrefix")) != (
                PUBLISHER["unique"], PUBLISHER["prefix"], PUBLISHER["option_prefix"]):
            fail("SOL_PUBLISHER", "publisher must equal existing DefaultPublisherorg6d54f206/new/10000")
        roots = {r.get("id", "").strip("{}").lower() for r in sol.findall(".//RootComponent") if r.get("type") == "29"}
        all_roots = [r for r in sol.findall(".//RootComponent")]
        wf_nodes = cust.findall(".//Workflows/Workflow")
        cust_ids = [w.get("WorkflowId", "").strip("{}").lower() for w in wf_nodes]
        expected = {g.lower(): "/" + wf_file(f, g) for f, g in FLOWS}
        if roots != set(expected) or set(cust_ids) != set(expected) or len(cust_ids) != len(expected) or len(all_roots) != len(expected):
            fail("SOL_WORKFLOW_SET", f"root={sorted(roots)} customizations={sorted(cust_ids)} expected={sorted(expected)}")
        for w in wf_nodes:
            gid = (w.get("WorkflowId") or "").strip("{}").lower()
            if w.findtext("StateCode") != "0":
                fail("WF_NOT_OFF", f"{w.get('Name')} StateCode must be 0 (Draft/Off)")
            if w.findtext("Category") != "5":
                fail("WF_CATEGORY", f"{w.get('Name')} must be Category 5")
            jf = w.findtext("JsonFileName") or ""
            err = validate_opc_part_uri(jf)
            if err:
                fail("WF_JSON_URI_INVALID", f"{jf!r} ({err})")
            if gid in expected and jf != expected[gid]:
                fail("WF_JSON_URI_MISMATCH", f"{jf!r} != {expected[gid]!r}")
            if jf.lstrip("/") not in names:
                fail("WF_JSON_MISSING", jf)
        refs = {c.get("connectionreferencelogicalname"): c.findtext("connectorid") for c in cust.findall(".//connectionreferences/connectionreference")}
        if set(refs) != {CONN_LOGICAL} or refs.get(CONN_LOGICAL) != f"/providers/Microsoft.PowerApps/apis/{CONN_KEY}":
            fail("CONNREF_SET", f"connection references {refs}")
        dry, scope = MODES[mode]
        for fname, guid in FLOWS:
            part = wf_file(fname, guid)
            if part not in names:
                fail("WF_FILE_MISSING", part)
                continue
            raw = z.read(part).decode("utf-8")
            try:
                doc = json.loads(raw)
            except ValueError as e:
                fail("WF_JSON_INVALID", f"{part}: {e}")
                continue
            p = doc.get("properties", {})
            defn = p.get("definition", {})
            if "state" in p:
                fail("WF_STATE_IN_JSON", f"{fname}: state must not be in clientdata")
            if re.search(r"[0-9a-f]{32}", raw):
                fail("WF_EMBEDDED_CONNECTION_ID", f"{fname}: 32-hex connection id embedded")
            crs = p.get("connectionReferences", {})
            if set(crs) != {CONN_KEY}:
                fail("WF_CONNREF_BINDING", f"{fname}: connection reference keys {sorted(crs)}")
            for k, r_ in crs.items():
                if r_.get("connection", {}).get("connectionReferenceLogicalName") != CONN_LOGICAL or r_.get("runtimeSource") != "embedded":
                    fail("WF_CONNREF_BINDING", f"{fname}: {k} not bound to {CONN_LOGICAL}")
            prm = defn.get("parameters", {})
            if prm.get("dryRun", {}).get("defaultValue") is not dry:
                fail("WF_DRYRUN_DEFAULT", f"{fname}: dryRun default must be {dry} for mode {mode}")
            if prm.get("dataScope", {}).get("defaultValue") != scope:
                fail("WF_DATASCOPE_DEFAULT", f"{fname}: dataScope default must be {scope!r} for mode {mode}")
            datasets = 0
            for k, val in _walk(defn):
                if k == "dataset":
                    datasets += 1
                    if val != rel.SITE:
                        fail("WF_SITE_BINDING", f"{fname}: dataset {val!r}")
                if k == "table" and val not in ALLOWED_TABLES:
                    fail("WF_LIST_BINDING", f"{fname}: table {val!r} not a known CRM list")
                if k == "operationId" and val in FORBIDDEN_OPS:
                    fail("WF_DESTRUCTIVE_OP", f"{fname}: {val}")
                if isinstance(val, str) and "sharepoint.com" in val and not val.startswith(rel.SITE):
                    fail("WF_FOREIGN_SITE", f"{fname}: {val}")
            if datasets == 0:
                fail("WF_NO_SP_BINDING", fname)
    return v


def verify_deployment(zip_path: Path, mode: str = DEFAULT_MODE, flows_dir: Path = FLOWS_DIR) -> List[Dict[str, str]]:
    """verify_package + every package part byte-identical to one regenerated from the current source flow JSON."""
    v = verify_package(zip_path, mode)
    if any(x["code"] in ("PKG_MISSING", "PKG_CORRUPT") for x in v):
        return v
    try:
        expected = build_files(mode, flows_dir)
    except (OSError, ValueError, KeyError) as e:
        return v + [{"code": "SOURCE_UNREADABLE", "message": str(e)}]
    with zipfile.ZipFile(zip_path) as z:
        actual_names = set(z.namelist())
        for n in sorted(set(expected) - actual_names):
            v.append({"code": "DEPLOY_PART_MISSING", "message": n})
        for n in sorted(actual_names - set(expected)):
            v.append({"code": "DEPLOY_PART_EXTRA", "message": n})
        for n in sorted(set(expected) & actual_names):
            if z.read(n) != expected[n]:
                v.append({"code": "DEPLOY_SOURCE_DRIFT", "message": f"{n} differs from current source (rebuild package)"})
    # the source reference JSON itself must equal its generator output (no hand edits / stale package inputs)
    for fname, flow in zip(rel.FILES, (rel.build07(), rel.build08())):
        if (flows_dir / fname).read_text(encoding="utf-8") != json.dumps(flow, ensure_ascii=False, indent=2) + "\n":
            v.append({"code": "SOURCE_GENERATOR_DRIFT", "message": f"{fname} != auto_linkage_release output"})
    return v


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--build", action="store_true", help="build the zip, then verify it")
    ap.add_argument("--verify", nargs="?", const="", metavar="ZIP", help="verify package structure")
    ap.add_argument("--verify-deployment", nargs="?", const="", metavar="ZIP", help="verify every part equals the current source")
    ap.add_argument("--mode", choices=sorted(MODES), default=DEFAULT_MODE)
    ap.add_argument("--out", type=Path, help="output zip (required outside the repo for non-default modes)")
    ap.add_argument("--confirm-business-write", action="store_true")
    a = ap.parse_args(argv)
    target = a.out or ZIP_PATH
    if a.mode != DEFAULT_MODE and a.build and not a.out:
        sys.stdout.write("REFUSED: non-default mode requires --out outside the repository\n")
        return 2
    if a.build:
        sys.stdout.write(f"built {build(target, a.mode, a.confirm_business_write)}\n")
    checks = []
    if a.verify is not None:
        checks.append((Path(a.verify) if a.verify else target, verify_package, "package checks"))
    if a.verify_deployment is not None or a.build:
        zp = Path(a.verify_deployment) if a.verify_deployment else target
        checks.append((zp, verify_deployment, "deployment (source parity) checks"))
    if not checks:
        checks.append((target, verify_package, "package checks"))
    rc = 0
    for zp, fn, label in checks:
        viol = fn(zp, a.mode)
        for x in viol:
            sys.stdout.write(f"FAIL [{x['code']}]: {x['message']}\n")
        if viol:
            rc = 1
        else:
            sys.stdout.write(f"OK: {zp.name} passes {label} (mode={a.mode}) sha256={sha256(zp)}\n")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
