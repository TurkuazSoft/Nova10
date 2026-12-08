# Dosya Yolu: REPO_ROOT/scripts/inspect-windows-adapter.ps1
# Amac: Kilitli native Windows API yuzeyini salt okunur envanterler
# Modul - PowerShell
# Version: 0.1.0
# Aciklama: Cargo metadata ile kesin kaynak surumu ve API adaylari
# Bagimli Oldugu Katman: Tool | Test

#Requires -Version 7.0
[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

# @dev-id NOVA10-TOOL-002
# @purpose Kullanilan kesin win-custody paketinin kaynak API adaylarini bulur.
# @reason Eski docs.rs surumu kilitli paket icin guvenilir API kaniti degildir.
# @contract Read-only source inventory; no execution, dependency changes or qualification.
$root = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $root
try {
    $cargo = (Get-Command cargo -CommandType Application -ErrorAction Stop |
        Select-Object -First 1).Source
    $raw = & $cargo metadata --locked --format-version 1
    if ($LASTEXITCODE -ne 0) {
        throw 'Locked metadata failed.'
    }
    $metadata = ($raw | Out-String | ConvertFrom-Json)
    $packages = @($metadata.packages | Where-Object { $_.name -eq 'win-custody' })
    if ($packages.Count -ne 1 -or $packages[0].version -ne '0.1.6' -or
        $packages[0].source -ne 'registry+https://github.com/rust-lang/crates.io-index') {
        throw 'Unexpected locked Windows adapter dependency.'
    }
    $package = $packages[0]
    $sourceRoot = Join-Path (Split-Path -Parent $package.manifest_path) 'src'
    if (-not (Test-Path -LiteralPath $sourceRoot -PathType Container)) {
        throw 'Locked dependency source is not available.'
    }
    $sources = @(Get-ChildItem -LiteralPath $sourceRoot -Filter '*.rs' -File -Recurse |
        Sort-Object FullName)
    if ($sources.Count -eq 0 -or $sources.Count -gt 256) {
        throw 'Unexpected locked dependency source inventory size.'
    }
    $totalBytes = ($sources | Measure-Object -Property Length -Sum).Sum
    if ($totalBytes -gt 4194304) {
        throw 'Locked dependency source inventory exceeds read budget.'
    }
    Write-Host ('[SOURCE] win-custody ' + $package.version)
    # Fixed ranges in the exact 0.1.6 source observed in CI 47993174523.
    # Review complete implementations, not the first 160 regex matches
    # (which were dominated by tests and exhausted the budget).
    $ranges = @(
        @{ File = 'lib.rs'; First = 20; Last = 40 },
        @{ File = 'app_container.rs'; First = 38; Last = 185 },
        @{ File = 'app_container.rs'; First = 225; Last = 303 },
        @{ File = 'launch.rs'; First = 230; Last = 510 },
        @{ File = 'launch.rs'; First = 650; Last = 765 },
        @{ File = 'process.rs'; First = 225; Last = 430 }
    )
    $maxLines = 960
    $maxLineLength = 512
    $output = [System.Collections.Generic.List[string]]::new()
    foreach ($range in $ranges) {
        $file = Join-Path $sourceRoot $range.File
        if (-not (Test-Path -LiteralPath $file -PathType Leaf)) {
            throw 'Expected locked native API source file is missing.'
        }
        $lines = @(Get-Content -LiteralPath $file)
        if ($range.First -lt 1 -or $range.Last -lt $range.First -or
            $range.Last -gt $lines.Count) {
            throw 'Locked native API source range is unavailable.'
        }
        for ($number = $range.First; $number -le $range.Last; $number += 1) {
            $line = $lines[$number - 1]
            if ($line.Length -gt $maxLineLength -or $output.Count -ge $maxLines) {
                throw 'Native API review inventory exceeds output budget.'
            }
            $output.Add(('{0}:{1}: {2}' -f $range.File, $number, $line))
        }
    }
    # Check for exact SID and capability-query candidates outside the excerpts.
    # A zero match count is evidence of no matching text, not proof of absence.
    $identityTerms = 'TokenAppContainerSid|app_container_sid|appcontainer_sid|pub fn [^ (]*(sid|capabilit)'
    $identityCount = 0
    foreach ($file in $sources) {
        $relative = [IO.Path]::GetRelativePath($sourceRoot, $file.FullName)
        foreach ($hit in @(Select-String -LiteralPath $file.FullName -Pattern $identityTerms -CaseSensitive)) {
            if ($output.Count -ge $maxLines -or $hit.Line.Length -gt $maxLineLength) {
                throw 'Native API identity inventory exceeds output budget.'
            }
            $output.Add(('{0}:{1}: {2}' -f $relative, $hit.LineNumber, $hit.Line))
            $identityCount += 1
        }
    }
    # Do not silently truncate or produce a partial successful review inventory.
    foreach ($line in $output) {
        Write-Output $line
    }
    Write-Host ('[INVENTORY] reviewed source lines: ' + $output.Count)
    Write-Host ('[INVENTORY] identity candidate lines: ' + $identityCount)
    Write-Host '[NOT QUALIFIED] Source matches alone do not prove AppContainer support.'
}
finally {
    Pop-Location
}
