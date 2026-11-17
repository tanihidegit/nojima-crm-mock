<#
.SYNOPSIS
  Guarded, additive-only SharePoint Lists provisioning executor (PnP.PowerShell).

.DESCRIPTION
  Consumes a plan JSON produced by provision.py. DRY-RUN BY DEFAULT: without
  -Execute nothing is connected to and nothing is changed.

  Safety guarantees (enforced before any connection is made):
    * -TargetSiteUrl must be https, must not contain traversal/encoded tricks,
      must NOT be the tenant root, must NOT be the demo/production site
      (/sites/nojima-crm-mock, hard-denied, cannot be overridden), and must
      match a pattern in allowed_sites.txt.
    * -Execute additionally requires -ApprovalRef 'PO-APPROVED:<issue/comment ref>'.
    * Only the actions create_list / add_field / set_index / create_view are
      accepted. Nothing is ever deleted or modified if it already exists
      (existing objects are skipped and logged).
    * Every decision is written to a JSONL change log.

  NOT executed as part of development. See docs/impl/PROVISIONING_RUNBOOK.md.

.EXAMPLE
  # dry run (default)
  ./Invoke-Provision.ps1 -PlanPath plan.json -TargetSiteUrl https://<tenant>.sharepoint.com/sites/nojima-crm-sandbox

.EXAMPLE
  # real run, only after PO approval of the sandbox site
  ./Invoke-Provision.ps1 -PlanPath plan.json -TargetSiteUrl <sandbox url> -ClientId <app id> -Execute -ApprovalRef 'PO-APPROVED:#22-issuecomment-<id>'
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$PlanPath,
    [Parameter(Mandatory = $true)][string]$TargetSiteUrl,
    [string]$AllowlistPath = (Join-Path $PSScriptRoot 'allowed_sites.txt'),
    [switch]$Execute,
    [string]$ApprovalRef,
    [string]$ClientId,
    [string]$ChangeLogPath = (Join-Path (Get-Location) ("provision-changelog-{0}.jsonl" -f (Get-Date -Format 'yyyyMMdd-HHmmss')))
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$script:DemoSiteSegment = 'nojima-crm-mock'
$script:AllowedActions = @('create_list', 'add_field', 'set_index', 'create_view')

function ConvertTo-CanonicalSiteUrl {
    param([string]$Url)
    if ([string]::IsNullOrWhiteSpace($Url)) { throw 'GUARD: empty site url' }
    $u = $Url.Trim()
    if ($u -notmatch '^(?i)https://') { throw 'GUARD: only https URLs are allowed' }
    if ($u -match '[\\\s?#@<>]') { throw 'GUARD: url contains forbidden characters' }
    $rest = $u.Substring(8)
    $i = $rest.IndexOf('/')
    if ($i -ge 0) { $hostPort = $rest.Substring(0, $i); $path = $rest.Substring($i) }
    else { $hostPort = $rest; $path = '' }
    $parts = $hostPort.Split(':')
    if ($parts.Count -gt 2) { throw 'GUARD: invalid host' }
    if ($parts.Count -eq 2 -and $parts[1] -ne '' -and $parts[1] -ne '443') { throw 'GUARD: non-standard port' }
    $hostName = $parts[0].ToLowerInvariant()
    if ($hostName -notmatch '^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$') { throw 'GUARD: invalid host' }
    $stable = $false
    for ($n = 0; $n -lt 6; $n++) {
        $decoded = [System.Uri]::UnescapeDataString($path)
        if ($decoded -ceq $path) { $stable = $true; break }
        $path = $decoded
    }
    if (-not $stable) { throw 'GUARD: path is encoded too deeply' }
    if ($path.Contains('%')) { throw 'GUARD: path still contains percent escapes' }
    if ($path -match '[\\\s?#@<>\x00-\x1f]') { throw 'GUARD: decoded path contains forbidden characters' }
    $path = $path.ToLowerInvariant()
    $segs = @()
    if ($path.Length -gt 0) {
        $segs = @($path.Substring(1).Split('/'))
        if ($segs.Count -gt 0 -and $segs[$segs.Count - 1] -eq '') {
            $segs = if ($segs.Count -gt 1) { @($segs[0..($segs.Count - 2)]) } else { @() }
        }
    }
    foreach ($s in $segs) {
        if ($s -eq '' -or $s -eq '.' -or $s -eq '..') { throw 'GUARD: path traversal or empty segment' }
    }
    return [pscustomobject]@{ Host = $hostName; Segments = $segs; Canonical = ('https://' + $hostName + $(if ($segs.Count) { '/' + ($segs -join '/') } else { '/' })) }
}

function Get-AllowlistPatterns {
    param([string]$Path)
    if (-not (Test-Path -LiteralPath $Path)) { throw "GUARD: allowlist not found" }
    $pats = @()
    foreach ($raw in (Get-Content -LiteralPath $Path -Encoding UTF8)) {
        $line = $raw.Trim()
        if ($line -eq '' -or $line.StartsWith('#')) { continue }
        if ($line -notmatch '^https://([^/*]+)/sites/([^/]*)$' -or ($Matches[2] -replace '\*', '').Length -lt 3) {
            throw "GUARD: invalid allowlist pattern: $line"
        }
        $pats += $line
    }
    return $pats
}

function Test-PatternMatch {
    param([string]$Pattern, [string]$Canonical)
    $rx = '^' + (($Pattern.ToLowerInvariant().Split('*') | ForEach-Object { [regex]::Escape($_) }) -join '[^/]*') + '$'
    return [regex]::IsMatch($Canonical, $rx)
}

function Assert-SiteAllowed {
    param([string]$Url, [string[]]$Patterns)
    $c = ConvertTo-CanonicalSiteUrl -Url $Url
    if ($c.Segments.Count -eq 0) { throw 'GUARD: tenant root is hard-denied' }
    if ($c.Segments.Count -ge 2 -and $c.Segments[0] -eq 'sites' -and $c.Segments[1] -eq $script:DemoSiteSegment) {
        throw 'GUARD: demo/production site is hard-denied'
    }
    if ($c.Segments[0] -ne 'sites' -or $c.Segments.Count -ne 2) { throw 'GUARD: target must be exactly /sites/<name>' }
    foreach ($p in $Patterns) {
        if (Test-PatternMatch -Pattern $p -Canonical $c.Canonical) { return $c.Canonical }
    }
    throw 'GUARD: site is not in the allowlist'
}

function Assert-ApprovalRef {
    param([string]$Ref)
    if ([string]::IsNullOrEmpty($Ref) -or $Ref -cnotmatch '^PO-APPROVED:[A-Za-z0-9_./#-]*[0-9][A-Za-z0-9_./#-]*$') {
        throw "GUARD: -Execute requires -ApprovalRef 'PO-APPROVED:<issue/comment ref>'"
    }
}

function Write-ChangeLog {
    param([string]$Action, [string]$Target, [string]$Result, [string]$Detail = '')
    $rec = [ordered]@{ ts = (Get-Date).ToUniversalTime().ToString('o'); action = $Action; target = $Target; result = $Result; detail = $Detail; approvalRef = $ApprovalRef }
    ($rec | ConvertTo-Json -Compress) | Add-Content -LiteralPath $ChangeLogPath -Encoding UTF8
}

function Get-PnPType {
    param([string]$Type)
    $map = @{ Text = 'Text'; Note = 'Note'; Choice = 'Choice'; DateTime = 'DateTime'; Number = 'Number'; Currency = 'Currency'; Boolean = 'Boolean'; User = 'User' }
    if (-not $map.ContainsKey($Type)) { throw "Unsupported field type: $Type" }
    return $map[$Type]
}

# ------------------------------------------------------------------ main
$canonicalSite = Assert-SiteAllowed -Url $TargetSiteUrl -Patterns (Get-AllowlistPatterns -Path $AllowlistPath)
if ($Execute) { Assert-ApprovalRef -Ref $ApprovalRef }

$plan = Get-Content -LiteralPath $PlanPath -Raw -Encoding UTF8 | ConvertFrom-Json
if ($plan.planVersion -ne 1) { throw 'Unsupported planVersion' }
if ($plan.destructive -ne $false) { throw 'Plan is flagged destructive; refusing' }
foreach ($s in $plan.steps) {
    if ($script:AllowedActions -notcontains $s.action) { throw "Refusing unknown plan action: $($s.action)" }
}

if (-not $Execute) {
    Write-Host "DRY-RUN (no connection, no changes). Target accepted by guard: $canonicalSite"
    foreach ($s in $plan.steps) {
        $name = if ($s.PSObject.Properties['field']) { "$($s.list).$($s.field.internalName)" } elseif ($s.PSObject.Properties['name']) { "$($s.list)/$($s.name)" } else { [string]$s.list }
        Write-Host ("  [{0}] {1} {2}" -f $s.seq, $s.action, $name)
    }
    return
}

if ([string]::IsNullOrWhiteSpace($ClientId)) { throw '-ClientId (Entra app registration for PnP.PowerShell) is required with -Execute' }
Import-Module PnP.PowerShell -ErrorAction Stop
Connect-PnPOnline -Url $canonicalSite -ClientId $ClientId -Interactive
Write-ChangeLog -Action 'connect' -Target $canonicalSite -Result 'ok'

$created = @{}
foreach ($s in $plan.steps) {
    switch ($s.action) {
        'create_list' {
            if (Get-PnPList -Identity $s.list -ErrorAction SilentlyContinue) { Write-ChangeLog 'create_list' $s.list 'skipped-exists'; break }
            New-PnPList -Title $s.title -Url ("Lists/{0}" -f $s.list) -Template GenericList -OnQuickLaunch:$false | Out-Null
            Write-ChangeLog 'create_list' $s.list 'created'
        }
        'add_field' {
            $f = $s.field
            $target = "$($s.list).$($f.internalName)"
            if (Get-PnPField -List $s.list -Identity $f.internalName -ErrorAction SilentlyContinue) { Write-ChangeLog 'add_field' $target 'skipped-exists'; break }
            if ($f.type -eq 'Lookup') {
                $listId = (Get-PnPList -Identity $f.lookupList).Id
                $xml = '<Field Type="Lookup" DisplayName="{0}" Name="{1}" StaticName="{1}" List="{{{2}}}" ShowField="{3}" Required="{4}" />' -f [System.Security.SecurityElement]::Escape($f.displayName), $f.internalName, $listId, $f.lookupField, ([string]$f.required).ToUpperInvariant()
                Add-PnPFieldFromXml -List $s.list -FieldXml $xml | Out-Null
            }
            else {
                $args2 = @{ List = $s.list; DisplayName = $f.displayName; InternalName = $f.internalName; Type = (Get-PnPType $f.type); Required = [bool]$f.required; AddToDefaultView = $true }
                if ($f.type -eq 'Choice') { $args2['Choices'] = @($f.choices) }
                Add-PnPField @args2 | Out-Null
            }
            $created[$target] = $true
            Write-ChangeLog 'add_field' $target 'created'
        }
        'set_index' {
            $target = "$($s.list).$($s.field)"
            if (-not $created.ContainsKey($target)) { Write-ChangeLog 'set_index' $target 'skipped-preexisting-field'; break }
            $values = @{ Indexed = $true }
            if ($s.unique) { $values['EnforceUniqueValues'] = $true }
            Set-PnPField -List $s.list -Identity $s.field -Values $values | Out-Null
            Write-ChangeLog 'set_index' $target 'applied' ("unique=$($s.unique)")
        }
        'create_view' {
            $target = "$($s.list)/$($s.name)"
            if (Get-PnPView -List $s.list -Identity $s.name -ErrorAction SilentlyContinue) { Write-ChangeLog 'create_view' $target 'skipped-exists'; break }
            Add-PnPView -List $s.list -Title $s.name -Fields @($s.fields) -Query $s.query -RowLimit ([int]$s.rowLimit) | Out-Null
            Write-ChangeLog 'create_view' $target 'created'
        }
    }
}
Write-ChangeLog -Action 'done' -Target $canonicalSite -Result 'ok'
Write-Host "Done. Change log: $ChangeLogPath"
