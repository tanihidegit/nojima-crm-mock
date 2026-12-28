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
[CmdletBinding(DefaultParameterSetName = 'Plan')]
param(
    [Parameter(Mandatory = $true, ParameterSetName = 'Plan')][Parameter(Mandatory = $true, ParameterSetName = 'PreflightTestOnly')][string]$PlanPath,
    [Parameter(Mandatory = $true, ParameterSetName = 'Plan')][Parameter(Mandatory = $true, ParameterSetName = 'PreflightTestOnly')][string]$TargetSiteUrl,
    [Parameter(ParameterSetName = 'Plan')][Parameter(ParameterSetName = 'PreflightTestOnly')][string]$AllowlistPath,
    [Parameter(ParameterSetName = 'Plan')][switch]$Execute,
    [Parameter(ParameterSetName = 'Plan')][string]$ApprovalRef,
    [Parameter(ParameterSetName = 'Plan')][string]$ClientId,
    [Parameter(ParameterSetName = 'Plan')][Parameter(ParameterSetName = 'PreflightTestOnly')][string]$ChangeLogPath,
    [Parameter(ParameterSetName = 'Plan')][Parameter(ParameterSetName = 'PreflightTestOnly')][string[]]$Lists,
    [Parameter(Mandatory = $true, ParameterSetName = 'ChoiceXmlOnly')][switch]$TestChoiceXml,
    [Parameter(Mandatory = $true, ParameterSetName = 'MultiChoiceXmlOnly')][switch]$TestMultiChoiceXml,
    [Parameter(Mandatory = $true, ParameterSetName = 'DateTimeXmlOnly')][switch]$TestDateTimeXml,
    [Parameter(Mandatory = $true, ParameterSetName = 'ConstraintXmlOnly')][switch]$TestConstraintXml,
    [Parameter(Mandatory = $true, ParameterSetName = 'CalculatedXmlOnly')][switch]$TestCalculatedXml,
    [Parameter(Mandatory = $true, ParameterSetName = 'ChoiceXmlOnly')][Parameter(Mandatory = $true, ParameterSetName = 'MultiChoiceXmlOnly')][Parameter(Mandatory = $true, ParameterSetName = 'DateTimeXmlOnly')][Parameter(Mandatory = $true, ParameterSetName = 'ConstraintXmlOnly')][Parameter(Mandatory = $true, ParameterSetName = 'CalculatedXmlOnly')][psobject]$TestField,
    [Parameter(Mandatory = $true, ParameterSetName = 'RedirectGuardOnly')][switch]$TestRedirectGuard,
    [Parameter(Mandatory = $true, ParameterSetName = 'RedirectGuardOnly')][string]$TestTargetUrl,
    [Parameter(Mandatory = $true, ParameterSetName = 'RedirectGuardOnly')][string]$TestFinalUrl,
    [Parameter(Mandatory = $true, ParameterSetName = 'RedirectGuardOnly')][int]$TestStatusCode,
    [Parameter(Mandatory = $true, ParameterSetName = 'RedactionOnly')][switch]$TestRedaction,
    [Parameter(Mandatory = $true, ParameterSetName = 'RedactionOnly')][string]$TestApprovalRef,
    [Parameter(Mandatory = $true, ParameterSetName = 'RedactionOnly')][string]$TestDetail,
    [Parameter(Mandatory = $true, ParameterSetName = 'PreflightTestOnly')][switch]$TestPreflight,
    [Parameter(ParameterSetName = 'PreflightTestOnly')][string]$TestPreflightCase
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Get-ChoiceFieldXml {
    param([Parameter(Mandatory = $true)]$Field)
    $choiceNodes = @($Field.choices | ForEach-Object { "<CHOICE>{0}</CHOICE>" -f [System.Security.SecurityElement]::Escape($_) }) -join ''
    $defaultNode = if ($Field.PSObject.Properties['default'] -and $null -ne $Field.default -and [string]$Field.default -ne '') {
        "<Default>{0}</Default>" -f [System.Security.SecurityElement]::Escape([string]$Field.default)
    } else { '' }
    return '<Field Type="Choice" DisplayName="{0}" Name="{1}" StaticName="{1}" Format="Dropdown" Required="{2}">{3}<CHOICES>{4}</CHOICES></Field>' -f `
        [System.Security.SecurityElement]::Escape($Field.displayName), `
        $Field.internalName, `
        ([string][bool]$Field.required).ToUpperInvariant(), `
        $defaultNode, `
        $choiceNodes
}

function Get-MultiChoiceFieldXml {
    param([Parameter(Mandatory = $true)]$Field)
    $choiceNodes = @($Field.choices | ForEach-Object { "<CHOICE>{0}</CHOICE>" -f [System.Security.SecurityElement]::Escape($_) }) -join ''
    return '<Field Type="MultiChoice" DisplayName="{0}" Name="{1}" StaticName="{1}" Required="{2}" FillInChoice="FALSE"><CHOICES>{3}</CHOICES></Field>' -f `
        [System.Security.SecurityElement]::Escape($Field.displayName), `
        $Field.internalName, `
        ([string][bool]$Field.required).ToUpperInvariant(), `
        $choiceNodes
}

function Get-DateTimeFieldXml {
    param([Parameter(Mandatory = $true)]$Field)
    # [today] is a SharePoint dynamic default token, not a date captured at
    # provisioning time. Keep it literal so new items receive their own date.
    return '<Field Type="DateTime" DisplayName="{0}" Name="{1}" StaticName="{1}" Format="DateOnly" Required="{2}"><Default>[today]</Default></Field>' -f `
        [System.Security.SecurityElement]::Escape($Field.displayName), `
        $Field.internalName, `
        ([string][bool]$Field.required).ToUpperInvariant()
}

function Get-CalculatedFieldXml {
    param([Parameter(Mandatory = $true)]$Field)
    $refs = @($Field.fieldRef | ForEach-Object {
        '<FieldRef Name="{0}" />' -f [System.Security.SecurityElement]::Escape([string]$_)
    }) -join ''
    return '<Field Type="Calculated" DisplayName="{0}" Name="{1}" StaticName="{1}" ResultType="{2}" ReadOnly="TRUE"><Formula>{3}</Formula><FieldRefs>{4}</FieldRefs></Field>' -f `
        [System.Security.SecurityElement]::Escape($Field.displayName), `
        $Field.internalName, `
        $Field.outputType, `
        [System.Security.SecurityElement]::Escape($Field.formula), `
        $refs
}

function Get-ConstrainedFieldXml {
    # Number min/max and Text maxLength are only expressible through field XML attributes,
    # so constrained fields go through Add-PnPFieldFromXml (same pattern as Choice/DateTime).
    param([Parameter(Mandatory = $true)]$Field)
    $inv = [System.Globalization.CultureInfo]::InvariantCulture
    $attrs = ''
    if ($Field.type -eq 'Number') {
        if ($Field.PSObject.Properties['min'] -and $null -ne $Field.min) { $attrs += ' Min="{0}"' -f ([double]$Field.min).ToString('R', $inv) }
        if ($Field.PSObject.Properties['max'] -and $null -ne $Field.max) { $attrs += ' Max="{0}"' -f ([double]$Field.max).ToString('R', $inv) }
    }
    elseif ($Field.type -eq 'Text') {
        $attrs += ' MaxLength="{0}"' -f ([int]$Field.maxLength)
    }
    return '<Field Type="{0}" DisplayName="{1}" Name="{2}" StaticName="{2}" Required="{3}"{4} />' -f `
        $Field.type, `
        [System.Security.SecurityElement]::Escape($Field.displayName), `
        $Field.internalName, `
        ([string][bool]$Field.required).ToUpperInvariant(), `
        $attrs
}

function Test-FieldHasConstraint {
    param([Parameter(Mandatory = $true)]$Field)
    if ($Field.type -eq 'Number') {
        return (($Field.PSObject.Properties['min'] -and $null -ne $Field.min) -or ($Field.PSObject.Properties['max'] -and $null -ne $Field.max))
    }
    if ($Field.type -eq 'Text') { return ($Field.PSObject.Properties['maxLength'] -and $null -ne $Field.maxLength) }
    return $false
}

if ($PSCmdlet.ParameterSetName -eq 'ChoiceXmlOnly') {
    return (Get-ChoiceFieldXml -Field $TestField)
}
if ($PSCmdlet.ParameterSetName -eq 'MultiChoiceXmlOnly') {
    return (Get-MultiChoiceFieldXml -Field $TestField)
}
if ($PSCmdlet.ParameterSetName -eq 'DateTimeXmlOnly') {
    return (Get-DateTimeFieldXml -Field $TestField)
}
if ($PSCmdlet.ParameterSetName -eq 'ConstraintXmlOnly') {
    return (Get-ConstrainedFieldXml -Field $TestField)
}
if ($PSCmdlet.ParameterSetName -eq 'CalculatedXmlOnly') {
    return (Get-CalculatedFieldXml -Field $TestField)
}

$scriptDir = if ($PSScriptRoot) { $PSScriptRoot } else { Split-Path -Parent $MyInvocation.MyCommand.Path }
if (-not $scriptDir) { $scriptDir = '.' }
if (-not $AllowlistPath) { $AllowlistPath = Join-Path $scriptDir 'allowed_sites.txt' }
if (-not $ChangeLogPath) { $ChangeLogPath = Join-Path (Join-Path $scriptDir 'out') ("provision-changelog-{0}.jsonl" -f (Get-Date -Format 'yyyyMMdd-HHmmss')) }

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
    return [pscustomobject]@{ Host = $hostName; Segments = @($segs); Canonical = ('https://' + $hostName + $(if (@($segs).Count -gt 0) { '/' + ($segs -join '/') } else { '/' })) }
}

function Read-StrictUtf8 {
    param([string]$Path)
    $enc = New-Object System.Text.UTF8Encoding($false, $true)   # throw on invalid bytes
    try { $t = $enc.GetString([System.IO.File]::ReadAllBytes($Path)) }
    catch { throw 'GUARD: file is not valid UTF-8' }
    return $t.TrimStart([char]0xFEFF)
}

$script:NameRx = '^[A-Za-z][A-Za-z0-9_]{0,31}$'
function Assert-PlanValues {
    param($Steps)
    $types = @('Text', 'Note', 'Choice', 'MultiChoice', 'DateTime', 'Number', 'Currency', 'Lookup', 'Boolean', 'User', 'Calculated')
    $builtin = @('Title', 'ID', 'Created', 'Modified', 'Author', 'Editor', 'LinkTitle')
    $calculatedFields = @{}
    foreach ($candidate in $Steps) {
        if ($candidate.action -eq 'add_field' -and $candidate.PSObject.Properties['list'] -and
            $candidate.PSObject.Properties['field'] -and $candidate.field -is [psobject] -and
            $candidate.field.PSObject.Properties['internalName'] -and $candidate.field.PSObject.Properties['type'] -and
            $candidate.field.type -eq 'Calculated') {
            $calculatedFields[(([string]$candidate.list).ToLowerInvariant() + '|' + ([string]$candidate.field.internalName).ToLowerInvariant())] = $true
        }
    }
    foreach ($s in $Steps) {
        if ($s.PSObject.Properties['list'] -and $s.list -cnotmatch $script:NameRx) { throw 'PLAN_INVALID_LIST_NAME' }
        if ($s.PSObject.Properties['title'] -and ([string]$s.title -match '[\x00-\x1f]' -or ([string]$s.title).Length -gt 255 -or [string]::IsNullOrWhiteSpace($s.title))) { throw 'Plan value rejected (list title)' }
        if ($s.PSObject.Properties['field']) {
            $f = $s.field
            if ($s.action -eq 'set_index') {
                if ([string]$f -cnotmatch $script:NameRx) { throw 'PLAN_INVALID_INDEX_FIELD' }
                $calculatedKey = ([string]$s.list).ToLowerInvariant() + '|' + ([string]$f).ToLowerInvariant()
                if ($calculatedFields.ContainsKey($calculatedKey)) { throw 'PLAN_CALCULATED_INDEX_FORBIDDEN' }
            }
            else {
                if ([string]$f.internalName -cnotmatch $script:NameRx) { throw 'PLAN_INVALID_FIELD_NAME' }
                if ($types -cnotcontains [string]$f.type) { throw 'PLAN_INVALID_FIELD_TYPE' }
                if ([string]$f.displayName -match '[\x00-\x1f]' -or [string]::IsNullOrWhiteSpace($f.displayName)) { throw 'Plan value rejected (displayName)' }
                foreach ($ck in @('min', 'max')) {
                    if ($f.PSObject.Properties[$ck] -and $null -ne $f.$ck) {
                        if ($f.type -ne 'Number' -or ($f.$ck -isnot [int] -and $f.$ck -isnot [long] -and $f.$ck -isnot [double])) { throw 'PLAN_INVALID_FIELD_CONSTRAINT' }
                    }
                }
                if ($f.PSObject.Properties['min'] -and $f.PSObject.Properties['max'] -and $null -ne $f.min -and $null -ne $f.max -and [double]$f.min -gt [double]$f.max) { throw 'PLAN_INVALID_FIELD_CONSTRAINT' }
                if ($f.PSObject.Properties['maxLength'] -and $null -ne $f.maxLength) {
                    if ($f.type -ne 'Text' -or ($f.maxLength -isnot [int] -and $f.maxLength -isnot [long]) -or $f.maxLength -lt 1 -or $f.maxLength -gt 255) { throw 'PLAN_INVALID_FIELD_CONSTRAINT' }
                }
                if ($f.type -eq 'Lookup') {
                    if ([string]$f.lookupList -cnotmatch $script:NameRx) { throw 'PLAN_INVALID_LOOKUP_LIST' }
                    if ([string]$f.lookupField -cnotmatch $script:NameRx) { throw 'PLAN_INVALID_LOOKUP_FIELD' }
                    if ($f.PSObject.Properties['default'] -and $null -ne $f.default) {
                        throw 'PLAN_DEFAULT_NOT_ALLOWED_ON_LOOKUP'
                    }
                }
                elseif ($f.type -eq 'Choice') {
                    if ($f.PSObject.Properties['choices']) {
                        foreach ($c in @($f.choices)) {
                            if ([string]$c -match '[\x00-\x1f]' -or [string]::IsNullOrWhiteSpace($c)) {
                                throw 'Plan value rejected (Choice option)'
                            }
                        }
                    }
                    if ($f.PSObject.Properties['default'] -and $null -ne $f.default) {
                        $def = [string]$f.default
                        if ($def -match '[\x00-\x1f]' -or $def.Length -gt 255 -or [string]::IsNullOrWhiteSpace($def)) {
                            throw 'Plan value rejected (Choice default)'
                        }
                        if (@($f.choices) -cnotcontains $def) {
                            throw 'PLAN_CHOICE_DEFAULT_NOT_IN_CHOICES'
                        }
                    }
                }
                elseif ($f.type -eq 'MultiChoice') {
                    if (-not $f.PSObject.Properties['choices'] -or @($f.choices).Count -eq 0) {
                        throw 'Plan value rejected (MultiChoice options required)'
                    }
                    $seenChoices = @{}
                    foreach ($c in @($f.choices)) {
                        $cs = [string]$c
                        if ($cs -match '[\x00-\x1f]' -or [string]::IsNullOrWhiteSpace($cs) -or $seenChoices.ContainsKey($cs)) {
                            throw 'Plan value rejected (MultiChoice option)'
                        }
                        $seenChoices[$cs] = $true
                    }
                    if ($f.PSObject.Properties['default'] -and $null -ne $f.default) {
                        throw 'PLAN_DEFAULT_ONLY_VALID_FOR_CHOICE_OR_DATETIME'
                    }
                }
                elseif ($f.type -eq 'DateTime') {
                    if ($f.PSObject.Properties['default'] -and $null -ne $f.default -and [string]$f.default -ne '[today]') {
                        throw 'PLAN_DATETIME_DEFAULT_NOT_TODAY'
                    }
                }
                elseif ($f.type -eq 'Calculated') {
                    if (-not $f.PSObject.Properties['formula'] -or $f.formula -isnot [string] -or [string]::IsNullOrWhiteSpace([string]$f.formula) -or [string]$f.formula -match '[\x00-\x1f]' -or
                        -not $f.PSObject.Properties['outputType'] -or @('Text', 'Number', 'Currency', 'DateTime', 'Boolean') -cnotcontains [string]$f.outputType -or
                        -not $f.PSObject.Properties['fieldRef'] -or $f.fieldRef -is [string] -or -not ($f.fieldRef -is [System.Collections.IEnumerable]) -or @($f.fieldRef).Count -eq 0) {
                        throw 'PLAN_INVALID_CALCULATED_FIELD'
                    }
                    $seenRefs = @{}
                    foreach ($ref in @($f.fieldRef)) {
                        if ($ref -isnot [string] -or [string]$ref -cnotmatch $script:NameRx -or $seenRefs.ContainsKey(([string]$ref).ToLowerInvariant())) { throw 'PLAN_INVALID_CALCULATED_FIELD' }
                        $seenRefs[([string]$ref).ToLowerInvariant()] = $true
                    }
                    if ($f.PSObject.Properties['default'] -or
                        ($f.PSObject.Properties['required'] -and $f.required) -or
                        ($f.PSObject.Properties['unique'] -and $f.unique) -or
                        ($f.PSObject.Properties['indexed'] -and $f.indexed)) { throw 'PLAN_INVALID_CALCULATED_FIELD' }
                }
                else {
                    if ($f.PSObject.Properties['default'] -and $null -ne $f.default) {
                        throw 'PLAN_DEFAULT_ONLY_VALID_FOR_CHOICE_OR_DATETIME'
                    }
                }
            }
        }
        if ($s.action -eq 'create_view') {
            if ([string]$s.name -match '[\x00-\x1f]' -or [string]::IsNullOrWhiteSpace($s.name)) { throw 'Plan value rejected (view name)' }
            foreach ($vf in @($s.fields)) {
                if (([string]$vf -cnotmatch $script:NameRx) -and ($builtin -cnotcontains [string]$vf)) { throw 'PLAN_INVALID_VIEW_FIELD' }
            }
            if ([int]$s.rowLimit -lt 1 -or [int]$s.rowLimit -gt 5000) { throw 'Plan value rejected (rowLimit)' }
        }
    }
}

function Assert-PlanShape {
    param($Plan)
    if ($null -eq $Plan -or -not ($Plan -is [psobject])) { throw 'Plan is not an object' }
    foreach ($name in @('planVersion', 'destructive', 'steps')) {
        if (-not $Plan.PSObject.Properties[$name]) { throw "Plan is missing required property: $name" }
    }
    if (($Plan.planVersion -isnot [int] -and $Plan.planVersion -isnot [long]) -or $Plan.planVersion -ne 1) { throw 'PLAN_UNSUPPORTED_VERSION' }
    if ($Plan.destructive -isnot [bool] -or $Plan.destructive -ne $false) { throw 'PLAN_DESTRUCTIVE_OR_INVALID' }
    if ($null -eq $Plan.steps -or -not ($Plan.steps -is [System.Collections.IEnumerable]) -or $Plan.steps -is [string]) {
        throw 'Plan steps must be a non-empty array'
    }
    $steps = @($Plan.steps)
    if ($steps.Count -eq 0 -or $steps.Count -gt 500) { throw 'Plan steps must contain 1..500 entries' }
    $expectedSeq = 1
    foreach ($s in $steps) {
        if ($null -eq $s -or -not ($s -is [psobject])) { throw 'Plan step must be an object' }
        foreach ($name in @('seq', 'action', 'list')) {
            if (-not $s.PSObject.Properties[$name]) { throw "Plan step is missing required property: $name" }
        }
        if (($s.seq -isnot [int] -and $s.seq -isnot [long]) -or $s.seq -ne $expectedSeq) { throw 'Plan steps must have contiguous sequence numbers' }
        $expectedSeq++
        if ($script:AllowedActions -notcontains $s.action) { throw 'PLAN_UNKNOWN_ACTION' }
        switch ($s.action) {
            'create_list' { if (-not $s.PSObject.Properties['title']) { throw 'create_list requires title' } }
            'add_field' { if (-not $s.PSObject.Properties['field'] -or $null -eq $s.field -or -not ($s.field -is [psobject])) { throw 'add_field requires field object' } }
            'set_index' { if (-not $s.PSObject.Properties['field'] -or -not $s.PSObject.Properties['unique'] -or -not ($s.unique -is [bool])) { throw 'set_index requires field and boolean unique' } }
            'create_view' {
                foreach ($name in @('name', 'query', 'fields', 'rowLimit')) {
                    if (-not $s.PSObject.Properties[$name]) { throw "create_view requires $name" }
                }
                if ($s.fields -is [string] -or -not ($s.fields -is [System.Collections.IEnumerable])) { throw 'create_view fields must be an array' }
            }
        }
    }
    Assert-PlanValues -Steps $steps
    if ($Plan.PSObject.Properties['scope']) {
        $scope = $Plan.scope
        if ($null -eq $scope -or -not $scope.PSObject.Properties['lists'] -or
            $scope.lists -is [string] -or -not ($scope.lists -is [System.Collections.IEnumerable])) {
            throw 'PLAN_INVALID_SCOPE'
        }
        $scopedLists = @($scope.lists | ForEach-Object { [string]$_ })
        $scopedKeys = @($scopedLists | ForEach-Object { $_.ToLowerInvariant() })
        if ($scopedLists.Count -eq 0 -or @($scopedKeys | Select-Object -Unique).Count -ne $scopedLists.Count) { throw 'PLAN_INVALID_SCOPE' }
        if (-not $Lists -or $Lists.Count -eq 0) { throw 'PLAN_SCOPED_REQUIRES_LIST_ALLOWLIST' }
        $requestedLists = @($Lists | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne '' })
        $requestedKeys = @($requestedLists | ForEach-Object { $_.ToLowerInvariant() })
        if (@($requestedKeys | Select-Object -Unique).Count -ne $requestedLists.Count -or
            (@($requestedKeys | Sort-Object) -join ',') -cne (@($scopedKeys | Sort-Object) -join ',')) {
            throw 'PLAN_LIST_ALLOWLIST_MISMATCH'
        }
        foreach ($name in $scopedLists) { if ($name -cnotmatch $script:NameRx) { throw 'PLAN_INVALID_SCOPE' } }
        $dependencyOnly = @()
        if ($scope.PSObject.Properties['dependencyOnlyLists']) {
            if ($null -eq $scope.dependencyOnlyLists -or $scope.dependencyOnlyLists -isnot [array]) { throw 'PLAN_INVALID_SCOPE' }
            $dependencyOnly = @($scope.dependencyOnlyLists | ForEach-Object { [string]$_ })
        }
        else { $scope | Add-Member -NotePropertyName dependencyOnlyLists -NotePropertyValue @() }
        $dependencyKeys = @($dependencyOnly | ForEach-Object { $_.ToLowerInvariant() })
        if (@($dependencyKeys | Select-Object -Unique).Count -ne $dependencyOnly.Count -or @($dependencyKeys | Where-Object { $scopedKeys -contains $_ }).Count -gt 0) { throw 'PLAN_INVALID_SCOPE' }
        foreach ($name in $dependencyOnly) { if ($name -cnotmatch $script:NameRx) { throw 'PLAN_INVALID_SCOPE' } }
        if ($scope.PSObject.Properties['dependencyListTitles']) {
            $titles = $scope.dependencyListTitles
            if ($null -eq $titles -or -not ($titles -is [psobject]) -or $titles -is [array]) { throw 'PLAN_INVALID_SCOPE' }
            $titleKeys = @($titles.PSObject.Properties | ForEach-Object { $_.Name })
            $titleKeysLower = @($titleKeys | ForEach-Object { $_.ToLowerInvariant() })
            if (@($titleKeysLower | Select-Object -Unique).Count -ne $titleKeys.Count) { throw 'PLAN_INVALID_SCOPE' }
            foreach ($key in $titleKeys) {
                if ($dependencyKeys -cnotcontains $key.ToLowerInvariant() -or $key -cnotmatch $script:NameRx -or
                    $titles.$key -isnot [string] -or [string]::IsNullOrWhiteSpace($titles.$key) -or
                    [string]$titles.$key -match '[\x00-\x1f]') { throw 'PLAN_INVALID_SCOPE' }
            }
        }
        foreach ($s in $steps) {
            if ($scopedKeys -cnotcontains ([string]$s.list).ToLowerInvariant()) { throw 'PLAN_STEP_OUTSIDE_LIST_ALLOWLIST' }
            if ($s.action -eq 'add_field' -and $s.field.type -eq 'Lookup' -and
                $scopedKeys -cnotcontains ([string]$s.field.lookupList).ToLowerInvariant() -and
                $dependencyKeys -cnotcontains ([string]$s.field.lookupList).ToLowerInvariant()) { throw 'PLAN_LOOKUP_DEPENDENCY_UNDECLARED' }
        }
    } elseif ($Lists) {
        throw 'PLAN_LIST_ALLOWLIST_REQUIRES_SCOPED_PLAN'
    }
    return $steps
}

function Get-AllowlistPatterns {
    param([string]$Path)
    if (-not (Test-Path -LiteralPath $Path)) { throw "GUARD: allowlist not found" }
    $pats = @()
    foreach ($raw in ((Read-StrictUtf8 -Path $Path) -split "`r?`n")) {
        $line = $raw.Trim()
        if ($line -eq '' -or $line.StartsWith('#')) { continue }
        if ($line -notmatch '^https://([^/*]+)/sites/([^/*]+)$') { throw 'GUARD: invalid allowlist pattern' }
        $name = $Matches[2].ToLowerInvariant()
        if ($name -notmatch '^[a-z0-9][a-z0-9-]{2,63}$' -or -not $name.Contains('sandbox') -or $name.Contains('mock')) {
            throw 'GUARD: invalid allowlist pattern'
        }
        $pats += $line
    }
    return $pats
}

function Test-PatternMatch {
    param([string]$Pattern, [string]$Canonical)
    return ($Pattern.ToLowerInvariant().TrimEnd('/') -ceq $Canonical)
}

function Assert-SiteAllowed {
    param([string]$Url, [string[]]$Patterns)
    $c = ConvertTo-CanonicalSiteUrl -Url $Url
    $segs = @($c.Segments)
    if ($segs.Count -eq 0) { throw 'GUARD: tenant root is hard-denied' }
    if ($segs.Count -ge 2 -and $segs[0] -eq 'sites' -and $segs[1] -eq $script:DemoSiteSegment) {
        throw 'GUARD: demo/production site is hard-denied'
    }
    if ($segs[0] -ne 'sites' -or $segs.Count -ne 2) { throw 'GUARD: target must be exactly /sites/<name>' }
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

function Assert-EndpointMatchesTarget {
    param([string]$TargetUrl, [string]$FinalUrl)
    $target = (ConvertTo-CanonicalSiteUrl -Url $TargetUrl).Canonical
    $final = (ConvertTo-CanonicalSiteUrl -Url $FinalUrl).Canonical
    if ($final -cne $target) { throw 'GUARD: final site URL does not match allowlisted target' }
}

function Assert-NoRedirectBeforeConnect {
    param([string]$CanonicalSite)
    $request = [System.Net.HttpWebRequest]::Create($CanonicalSite)
    $request.Method = 'HEAD'
    $request.AllowAutoRedirect = $false
    $request.Timeout = 15000
    $request.ReadWriteTimeout = 15000
    $response = $null
    try {
        try { $response = $request.GetResponse() }
        catch [System.Net.WebException] {
            if (-not $_.Exception.Response) { throw 'GUARD: site pre-connect probe failed' }
            $response = $_.Exception.Response
        }
        $status = [int]$response.StatusCode
        if ($status -ge 300 -and $status -lt 400) {
            $location = $response.Headers['Location']
            if ([string]::IsNullOrWhiteSpace($location)) { throw 'GUARD: redirect location is missing' }
            try { $final = [System.Uri]::new([System.Uri]$CanonicalSite, $location).AbsoluteUri }
            catch { throw 'GUARD: redirect location is invalid' }
            Assert-EndpointMatchesTarget -TargetUrl $CanonicalSite -FinalUrl $final
            return
        }
        Assert-EndpointMatchesTarget -TargetUrl $CanonicalSite -FinalUrl $response.ResponseUri.AbsoluteUri
        if ($status -notin @(200, 204, 401, 403)) { throw "GUARD: unexpected pre-connect status: $status" }
    }
    finally {
        if ($response) { $response.Close() }
    }
}

function New-RedactedChangeLogRecord {
    param([string]$Action, [string]$Target, [string]$Result, [string]$Detail = '', [string]$Ref = $ApprovalRef)
    [ordered]@{
        ts = (Get-Date).ToUniversalTime().ToString('o')
        action = $Action
        target = $Target
        result = $Result
        detail = if ([string]::IsNullOrEmpty($Detail)) { '' } elseif ($Detail -in @('default set', 'unique=True', 'unique=False')) { $Detail } else { '[REDACTED]' }
        approvalRef = if ([string]::IsNullOrEmpty($Ref)) { '' } else { '[REDACTED]' }
    }
}

function Write-ChangeLog {
    param([string]$Action, [string]$Target, [string]$Result, [string]$Detail = '')
    $rec = New-RedactedChangeLogRecord -Action $Action -Target $Target -Result $Result -Detail $Detail
    ($rec | ConvertTo-Json -Compress) | Add-Content -LiteralPath $ChangeLogPath -Encoding UTF8
}

function Assert-ConnectedWebMatchesTarget {
    param([string]$CanonicalSite)
    try {
        $web = Get-PnPWeb -Includes Url -ErrorAction Stop
        Assert-EndpointMatchesTarget -TargetUrl $CanonicalSite -FinalUrl ([string]$web.Url)
    }
    catch {
        Disconnect-PnPOnline -ErrorAction SilentlyContinue
        throw 'GUARD: connected site verification failed; disconnected before mutation'
    }
}

function Get-PnPType {
    param([string]$Type)
    $map = @{ Text = 'Text'; Note = 'Note'; Choice = 'Choice'; MultiChoice = 'MultiChoice'; DateTime = 'DateTime'; Number = 'Number'; Currency = 'Currency'; Boolean = 'Boolean'; User = 'User' }
    if (-not $map.ContainsKey($Type)) { throw "Unsupported field type: $Type" }
    return $map[$Type]
}

# ------------------------------------------------------------------ main
if ($PSCmdlet.ParameterSetName -eq 'RedirectGuardOnly') {
    if ($TestStatusCode -ge 300 -and $TestStatusCode -lt 400) { throw 'GUARD: redirect response requires checked Location' }
    Assert-EndpointMatchesTarget -TargetUrl $TestTargetUrl -FinalUrl $TestFinalUrl
    return (ConvertTo-CanonicalSiteUrl -Url $TestTargetUrl).Canonical
}
if ($PSCmdlet.ParameterSetName -eq 'RedactionOnly') {
    $testLog = [System.IO.Path]::GetTempFileName()
    try {
        $script:ApprovalRef = $TestApprovalRef
        $script:ChangeLogPath = $testLog
        Write-ChangeLog -Action 'test' -Target 'https://contoso.sharepoint.com/sites/nojima-crm-sandbox' -Result 'ok' -Detail $TestDetail
        return [System.IO.File]::ReadAllText($testLog)
    }
    finally {
        if ([System.IO.File]::Exists($testLog)) { [System.IO.File]::Delete($testLog) }
    }
}
$canonicalSite = Assert-SiteAllowed -Url $TargetSiteUrl -Patterns (Get-AllowlistPatterns -Path $AllowlistPath)
if ($Execute) { Assert-ApprovalRef -Ref $ApprovalRef }

$plan = (Read-StrictUtf8 -Path $PlanPath) | ConvertFrom-Json
$steps = Assert-PlanShape -Plan $plan

if (-not $Execute -and -not $TestPreflight) {
    Write-Host "DRY-RUN (no connection, no changes). Target accepted by guard: $canonicalSite"
    foreach ($s in $steps) {
        $name = if ($s.action -eq 'add_field') {
            $def = if ($s.field.PSObject.Properties['default'] -and $null -ne $s.field.default -and [string]$s.field.default -ne '') {
                ' (default=[REDACTED])'
            } else { "" }
            "$($s.list).$($s.field.internalName)$def"
        } elseif ($s.action -eq 'set_index') {
            "$($s.list).$($s.field)"
        } elseif ($s.action -eq 'create_view') {
            "$($s.list)/$($s.name)"
        } else {
            [string]$s.list
        }
        Write-Host ("  [{0}] {1} {2}" -f $s.seq, $s.action, $name)
    }
    if ($plan.PSObject.Properties['scope']) {
        Write-Host ("Scoped plan. Mutation allowlist: {0}; dependency-only (must already exist): {1}" -f
            (@($plan.scope.lists) -join ', '), (@($plan.scope.dependencyOnlyLists) -join ', '))
    }
    return
}

if ($TestPreflight) {
    $script:TestMutationCount = 0
    $script:TestCreatedLists = [System.Collections.Generic.List[string]]::new()
    function Connect-PnPOnline { }
    function Disconnect-PnPOnline { Write-Host 'TEST_DISCONNECT' }
    function Get-PnPWeb { [pscustomobject]@{ Url = $canonicalSite } }
    function Get-PnPList {
        [CmdletBinding()]
        param($Identity)
        if ($TestPreflightCase -eq 'list-missing') { return $null }
        if ($TestPreflightCase -eq 'same-plan' -and $script:TestMutationCount -lt 2) { return $null }
        if ($TestPreflightCase -eq 'japanese-title-only' -and [string]$Identity -ceq [string]$plan.scope.dependencyListTitles.CustomersV1) { return [pscustomobject]@{ Id = [guid]'11111111-2222-3333-4444-555555555555'; Title = [string]$Identity } }
        if ($TestPreflightCase -ne 'japanese-title-only' -and [string]$Identity -match 'CustomersV1|顧客V1') { return [pscustomobject]@{ Id = [guid]'11111111-2222-3333-4444-555555555555'; Title = '顧客V1(検証用)' } }
        return $null
    }
    function Get-PnPField {
        [CmdletBinding()]
        param($List, $Identity)
        if ($TestPreflightCase -eq 'check-failed') { Write-Error 'permission denied' -ErrorId 'PermissionDenied'; return }
        if ($TestPreflightCase -eq 'field-notfound-error') { Write-Error 'field not found' -ErrorId 'FieldNotFound'; return }
        if ($TestPreflightCase -eq 'field-missing') { return $null }
        if ([string]$Identity -ceq 'DisplayOnly') { return [pscustomobject]@{ Title = 'DisplayOnly'; InternalName = 'OtherInternal' } }
        if ([string]$Identity -ceq 'Customer') { return $null }
        if ($TestPreflightCase -eq 'lookup-field-type') { return [pscustomobject]@{ InternalName = [string]$Identity; TypeAsString = 'Lookup' } }
        if ($TestPreflightCase -match '^type-(Note|Choice|MultiChoice|Currency|Boolean|User)$') { return [pscustomobject]@{ InternalName = [string]$Identity; TypeAsString = $Matches[1] } }
        if ($TestPreflightCase -eq 'unsupported-field-type') { return [pscustomobject]@{ InternalName = [string]$Identity; TypeAsString = 'TaxonomyFieldType' } }
        if ($TestPreflightCase -eq 'missing-field-type') { return [pscustomobject]@{ InternalName = [string]$Identity } }
        return [pscustomobject]@{ InternalName = [string]$Identity; TypeAsString = 'Text' }
    }
    function New-PnPList {
        [CmdletBinding()]
        param($Title, $Url, $Template, $OnQuickLaunch)
        $script:TestMutationCount++
        $script:TestCreatedLists.Add([string]$Title)
        $script:TestCreatedLists.Add([string]$Url)
        Write-Host 'TEST_MUTATION'
    }
    function Add-PnPField { $script:TestMutationCount++; Write-Host 'TEST_MUTATION' }
    function Add-PnPFieldFromXml {
        param($List, $FieldXml)
        $script:TestMutationCount++
        Write-Host 'TEST_MUTATION'
        if ($FieldXml -notmatch 'List="\{11111111-2222-3333-4444-555555555555\}"') { throw 'LOOKUP_GUID_NOT_RESOLVED' }
        Write-Host 'TEST_LOOKUP_GUID_RESOLVED'
    }
    function Set-PnPField { $script:TestMutationCount++; Write-Host 'TEST_MUTATION' }
    function Get-PnPView { param($List, $Identity); return $null }
    function Add-PnPView { $script:TestMutationCount++; Write-Host 'TEST_MUTATION' }
    $Execute = $true
} else {
    if ([string]::IsNullOrWhiteSpace($ClientId)) { throw '-ClientId (Entra app registration for PnP.PowerShell) is required with -Execute' }
    Assert-NoRedirectBeforeConnect -CanonicalSite $canonicalSite
    Import-Module PnP.PowerShell -ErrorAction Stop
    Connect-PnPOnline -Url $canonicalSite -ClientId $ClientId -Interactive
    Assert-ConnectedWebMatchesTarget -CanonicalSite $canonicalSite
}
$outDir = Split-Path -Parent $ChangeLogPath
if ($outDir -and -not (Test-Path -LiteralPath $outDir)) { New-Item -ItemType Directory -Path $outDir | Out-Null }
Write-ChangeLog -Action 'connect' -Target $canonicalSite -Result 'ok'

$created = @{}
$listTitle = @{}   # internalName -> display title (the list is addressed by title after creation)
$resolvedListIds = @{} # case-insensitive internalName -> resolved SharePoint GUID
foreach ($s in $steps) { if ($s.action -eq 'create_list') { $listTitle[[string]$s.list] = [string]$s.title } }
function Resolve-ListRef { param([string]$Internal) if ($listTitle.ContainsKey($Internal)) { return $listTitle[$Internal] } else { return $Internal } }
function Find-ExistingList {
    param([string]$Internal, [string]$Title)
    foreach ($id in @($Title, ("Lists/{0}" -f $Internal), $Internal)) {
        $l = Get-PnPList -Identity $id -ErrorAction SilentlyContinue
        if ($l) { return $l }
    }
    return $null
}
# Resolve dependency-only Lookup targets before the first mutation. Lists created
# by this plan are intentionally excluded; their fields are created by the plan.
if ($plan.PSObject.Properties['scope']) {
    $planCreatedLists = @($steps | Where-Object { $_.action -eq 'create_list' } | ForEach-Object { [string]$_.list })
    $dependencyLookups = @($steps | Where-Object {
        $_.action -eq 'add_field' -and $_.field.type -eq 'Lookup' -and
        @($plan.scope.dependencyOnlyLists | ForEach-Object { ([string]$_).ToLowerInvariant() }) -contains ([string]$_.field.lookupList).ToLowerInvariant() -and
        @($planCreatedLists | ForEach-Object { ([string]$_).ToLowerInvariant() }) -notcontains ([string]$_.field.lookupList).ToLowerInvariant()
    })
    foreach ($lookupStep in $dependencyLookups) {
        $lookup = $lookupStep.field
        $targetList = [string]$lookup.lookupList
        try {
            $targetTitle = $targetList
            if ($plan.scope.PSObject.Properties['dependencyListTitles']) {
                $titleProperty = $plan.scope.dependencyListTitles.PSObject.Properties[$targetList]
                if ($titleProperty) { $targetTitle = [string]$titleProperty.Value }
            }
            $existing = Find-ExistingList -Internal $targetList -Title $targetTitle
            if (-not $existing) {
                Write-ChangeLog -Action 'preflight_lookup' -Target $targetList -Result 'PREFLIGHT_LOOKUP_TARGET_LIST_MISSING' -Detail 'dependency-only Lookup target list missing'
                Disconnect-PnPOnline -ErrorAction SilentlyContinue
                throw 'PREFLIGHT_LOOKUP_TARGET_LIST_MISSING'
            }
            $listIdText = [string]$existing.Id
            if (-not [regex]::IsMatch($listIdText, '^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$')) { throw 'invalid dependency list GUID' }
            $resolvedListIds[$targetList] = [guid]$listIdText
            $listTitle[$targetList] = [string]$existing.Title
            $fieldErrors = @()
            $targetField = Get-PnPField -List ([guid]$listIdText) -Identity ([string]$lookup.lookupField) -ErrorAction SilentlyContinue -ErrorVariable +fieldErrors
            foreach ($fieldError in $fieldErrors) {
                if ([string]$fieldError.Exception.Message -notmatch '(?i)(not found|does not exist|cannot find|could not be found)') { throw 'field lookup command failed' }
            }
            if (-not $targetField -or [string]$targetField.InternalName -cne [string]$lookup.lookupField) {
                Write-ChangeLog -Action 'preflight_lookup' -Target "$targetList.$($lookup.lookupField)" -Result 'PREFLIGHT_LOOKUP_TARGET_FIELD_MISSING' -Detail 'dependency-only Lookup target field missing'
                Disconnect-PnPOnline -ErrorAction SilentlyContinue
                throw 'PREFLIGHT_LOOKUP_TARGET_FIELD_MISSING'
            }
            $targetFieldType = if ($targetField.PSObject.Properties['TypeAsString']) { [string]$targetField.TypeAsString } else { '' }
            $allowedLookupTargetFieldTypes = @('Text', 'Number', 'DateTime', 'Counter')
            if ([string]::IsNullOrWhiteSpace($targetFieldType) -or $allowedLookupTargetFieldTypes -cnotcontains $targetFieldType) {
                Write-ChangeLog -Action 'preflight_lookup' -Target "$targetList.$($lookup.lookupField)" -Result 'PREFLIGHT_LOOKUP_TARGET_FIELD_TYPE_UNSUPPORTED' -Detail 'dependency-only Lookup target field type unsupported'
                Disconnect-PnPOnline -ErrorAction SilentlyContinue
                throw 'PREFLIGHT_LOOKUP_TARGET_FIELD_TYPE_UNSUPPORTED'
            }
        }
        catch {
            if ($_.Exception.Message -notmatch '^PREFLIGHT_LOOKUP_TARGET_(LIST|FIELD)_MISSING$' -and
                $_.Exception.Message -ne 'PREFLIGHT_LOOKUP_TARGET_FIELD_TYPE_UNSUPPORTED') {
                Write-ChangeLog -Action 'preflight_lookup' -Target $targetList -Result 'PREFLIGHT_LOOKUP_CHECK_FAILED' -Detail 'dependency-only Lookup preflight failed'
                Disconnect-PnPOnline -ErrorAction SilentlyContinue
                throw 'PREFLIGHT_LOOKUP_CHECK_FAILED'
            }
            throw
        }
    }
    Write-ChangeLog -Action 'preflight_lookup' -Target $canonicalSite -Result 'ok'
}
foreach ($s in $steps) {
    switch ($s.action) {
        'create_list' {
            if (Find-ExistingList -Internal $s.list -Title $s.title) { Write-ChangeLog 'create_list' $s.list 'skipped-exists'; break }
            New-PnPList -Title $s.title -Url ("Lists/{0}" -f $s.list) -Template GenericList -OnQuickLaunch:$false | Out-Null
            Write-ChangeLog 'create_list' $s.list 'created'
        }
        'add_field' {
            $f = $s.field
            $target = "$($s.list).$($f.internalName)"
            if (Get-PnPField -List (Resolve-ListRef $s.list) -Identity $f.internalName -ErrorAction SilentlyContinue) { Write-ChangeLog 'add_field' $target 'skipped-exists'; break }
            if ($f.type -eq 'Lookup') {
                $listId = $null
                $lookupKey = ([string]$f.lookupList).ToLowerInvariant()
                if ($resolvedListIds.ContainsKey($lookupKey)) { $listId = $resolvedListIds[$lookupKey] }
                else {
                    $lookupListTitle = Resolve-ListRef $f.lookupList
                    $lookupList = Find-ExistingList -Internal $f.lookupList -Title $lookupListTitle
                    if ($lookupList) {
                        if (-not [regex]::IsMatch([string]$lookupList.Id, '^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$')) { throw 'Lookup target list id is not a GUID' }
                        $listId = [guid]$lookupList.Id
                    }
                }
                if ($null -eq $listId) { throw 'PREFLIGHT_LOOKUP_TARGET_LIST_MISSING: target list could not be resolved' }
                $xml = '<Field Type="Lookup" DisplayName="{0}" Name="{1}" StaticName="{1}" List="{{{2}}}" ShowField="{3}" Required="{4}" />' -f [System.Security.SecurityElement]::Escape($f.displayName), $f.internalName, $listId, $f.lookupField, ([string]$f.required).ToUpperInvariant()
                Add-PnPFieldFromXml -List (Resolve-ListRef $s.list) -FieldXml $xml | Out-Null
            }
            elseif ($f.type -eq 'MultiChoice') {
                $xml = Get-MultiChoiceFieldXml -Field $f
                Add-PnPFieldFromXml -List (Resolve-ListRef $s.list) -FieldXml $xml | Out-Null
            }
            elseif ($f.type -eq 'Choice' -and $f.PSObject.Properties['default'] -and $null -ne $f.default -and [string]$f.default -ne '') {
                $xml = Get-ChoiceFieldXml -Field $f
                Add-PnPFieldFromXml -List (Resolve-ListRef $s.list) -FieldXml $xml | Out-Null
            }
            elseif ($f.type -eq 'DateTime' -and $f.PSObject.Properties['default'] -and [string]$f.default -eq '[today]') {
                $xml = Get-DateTimeFieldXml -Field $f
                Add-PnPFieldFromXml -List (Resolve-ListRef $s.list) -FieldXml $xml | Out-Null
            }
            elseif ($f.type -eq 'Calculated') {
                $xml = Get-CalculatedFieldXml -Field $f
                Add-PnPFieldFromXml -List (Resolve-ListRef $s.list) -FieldXml $xml | Out-Null
            }
            elseif (Test-FieldHasConstraint -Field $f) {
                $xml = Get-ConstrainedFieldXml -Field $f
                Add-PnPFieldFromXml -List (Resolve-ListRef $s.list) -FieldXml $xml | Out-Null
            }
            else {
                $args2 = @{ List = (Resolve-ListRef $s.list); DisplayName = $f.displayName; InternalName = $f.internalName; Type = (Get-PnPType $f.type); Required = [bool]$f.required; AddToDefaultView = $true }
                if ($f.type -eq 'Choice') { $args2['Choices'] = @($f.choices) }
                Add-PnPField @args2 | Out-Null
            }
            $created[$target] = $true
            $detail = if ($f.PSObject.Properties['default'] -and $null -ne $f.default -and [string]$f.default -ne '') { 'default set' } else { '' }
            Write-ChangeLog 'add_field' $target 'created' $detail
        }
        'set_index' {
            $target = "$($s.list).$($s.field)"
            if (-not $created.ContainsKey($target)) { Write-ChangeLog 'set_index' $target 'skipped-preexisting-field'; break }
            $values = @{ Indexed = $true }
            if ($s.unique) { $values['EnforceUniqueValues'] = $true }
            Set-PnPField -List (Resolve-ListRef $s.list) -Identity $s.field -Values $values | Out-Null
            Write-ChangeLog 'set_index' $target 'applied' ("unique=$($s.unique)")
        }
        'create_view' {
            $target = "$($s.list)/$($s.name)"
            if (Get-PnPView -List (Resolve-ListRef $s.list) -Identity $s.name -ErrorAction SilentlyContinue) { Write-ChangeLog 'create_view' $target 'skipped-exists'; break }
            Add-PnPView -List (Resolve-ListRef $s.list) -Title $s.name -Fields @($s.fields) -Query $s.query -RowLimit ([int]$s.rowLimit) | Out-Null
            Write-ChangeLog 'create_view' $target 'created'
        }
    }
}
Write-ChangeLog -Action 'done' -Target $canonicalSite -Result 'ok'
Write-Host "Done. Change log: $ChangeLogPath"
