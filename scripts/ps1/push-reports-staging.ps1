<#
.SYNOPSIS
    Upload locally rendered analysis HTML reports to the VPS staging directory
    without modifying the live website.

.DESCRIPTION
    Packs pre-rendered standalone HTML reports (and required contract PNG assets)
    from analysis/ and unpacks them into /srv/projects/absent-from-chronic/staging/
    on the VPS. The live site is untouched until "Deploy to VPS" runs in GitHub Actions.

.EXAMPLE
    # Push all 17 reports + contract PNGs to staging
    .\scripts\ps1\push-reports-staging.ps1

.EXAMPLE
    # Push only one or more updated reports to staging
    .\scripts\ps1\push-reports-staging.ps1 -Report eda-82
    .\scripts\ps1\push-reports-staging.ps1 -Report eda-81, model-3

.EXAMPLE
    # Preview which files will be uploaded without connecting to the VPS
    .\scripts\ps1\push-reports-staging.ps1 -DryRun
#>

[CmdletBinding()]
param(
    [string]$SshHost = "fidesaa-vps",
    [string]$IdentityFile = "",
    [string]$RemoteStagingDir = "/srv/projects/absent-from-chronic/staging",
    [string[]]$Report = @(),
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path

# Canonical map of report keys -> paths relative to repository root
$reportMap = [ordered]@{
    "data-primer-1"      = @("analysis/data-primer-1/univariate-distributions.html")
    "eda-5"              = @(
        "analysis/eda-5/eda-5.html",
        "analysis/eda-5/prints/g01_lop_days_histogram.png"
    )
    "eda-61"             = @("analysis/eda-61/eda-61.html")
    "eda-62"             = @("analysis/eda-62/eda-62.html")
    "eda-63"             = @("analysis/eda-63/eda-63.html")
    "eda-64"             = @("analysis/eda-64/eda-64.html")
    "eda-65"             = @("analysis/eda-65/eda-65.html")
    "eda-71"             = @(
        "analysis/eda-71/eda-71.html",
        "analysis/eda-71/prints/g23_chronic_vs_other_only_raw_split_distribution.png"
    )
    "eda-72"             = @("analysis/eda-72/eda-72.html")
    "model-00"           = @("analysis/model-00/model-00.html")
    "model-0"            = @("analysis/model-0/model-0.html")
    "model-1"            = @("analysis/model-1/model-1.html")
    "model-2"            = @("analysis/model-2/model-2.html")
    "model-3"            = @("analysis/model-3/model-3.html")
    "eda-81"             = @("analysis/eda-81/eda-81.html")
    "eda-82"             = @("analysis/eda-82/eda-82.html")
    "minding-the-agents" = @(
        "analysis/talks/minding-the-agents/slides.html",
        "analysis/talks/minding-the-agents/slides_files",
        "analysis/talks/minding-the-agents/images"
    )
}

# Resolve which report keys to upload
$selectedKeys = if ($Report.Count -gt 0) { $Report } else { @($reportMap.Keys) }
$unknownKeys = $selectedKeys | Where-Object { -not $reportMap.Contains($_) }
if ($unknownKeys.Count -gt 0) {
    Write-Error ("Unknown report key(s): {0}`nValid keys: {1}" -f ($unknownKeys -join ", "), ($reportMap.Keys -join ", "))
    exit 1
}

$filesToPack = New-Object System.Collections.Generic.List[string]
$missing = New-Object System.Collections.Generic.List[string]

foreach ($key in $selectedKeys) {
    foreach ($relPath in $reportMap[$key]) {
        $fullPath = Join-Path $repoRoot $relPath
        if (Test-Path $fullPath) {
            $filesToPack.Add($relPath)
        } else {
            $missing.Add($relPath)
        }
    }
}

if ($missing.Count -gt 0) {
    Write-Error ("Missing locally rendered file(s):`n  - " + ($missing -join "`n  - ") + "`nRender them first before pushing to staging.")
    exit 1
}

Write-Host "Reports selected ($($selectedKeys.Count)): $($selectedKeys -join ', ')"
Write-Host "Paths to upload ($($filesToPack.Count)):"
foreach ($f in $filesToPack) {
    Write-Host "  - $f"
}

if ($DryRun) {
    Write-Host "`n[DryRun] No files were packed or uploaded."
    exit 0
}

$tempTar = Join-Path $env:TEMP ("afc-staging-" + [Guid]::NewGuid().ToString("N").Substring(0, 8) + ".tar.gz")
$remoteTar = "/tmp/" + (Split-Path $tempTar -Leaf)

$sshArgs = @("-o", "BatchMode=yes")
if ($IdentityFile -ne "") {
    $sshArgs += @("-i", $IdentityFile)
}

try {
    Write-Host "`nPacking archive..."
    Push-Location $repoRoot
    & tar -czf $tempTar @filesToPack
    $tarCode = $LASTEXITCODE
    Pop-Location
    if ($tarCode -ne 0) {
        throw "tar failed with exit code $tarCode"
    }

    $sizeMB = [math]::Round((Get-Item $tempTar).Length / 1MB, 2)
    Write-Host "Archive ready: $sizeMB MB -> uploading to ${SshHost}:${RemoteStagingDir}"

    & scp @sshArgs $tempTar "${SshHost}:${remoteTar}"
    if ($LASTEXITCODE -ne 0) {
        throw "scp failed with exit code $LASTEXITCODE"
    }

    $remoteCmd = "set -e; mkdir -p '$RemoteStagingDir'; tar --no-same-owner -xzf '$remoteTar' -C '$RemoteStagingDir'; rm -f '$remoteTar'"
    & ssh @sshArgs $SshHost $remoteCmd
    if ($LASTEXITCODE -ne 0) {
        throw "Remote unpack failed with exit code $LASTEXITCODE"
    }

    Write-Host "`nStaging updated successfully on ${SshHost}:${RemoteStagingDir}"
    Write-Host "Live site was NOT modified. Run 'Deploy to VPS' in GitHub Actions to publish."
} finally {
    if (Test-Path $tempTar) {
        Remove-Item $tempTar -Force -ErrorAction SilentlyContinue
    }
}
