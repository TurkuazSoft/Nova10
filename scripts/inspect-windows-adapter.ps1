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
    $terms = 'AppContainer|app_container|appcontainer|SecurityCapabilities|SECURITY_CAPABILITIES|ResumeThread|CREATE_SUSPENDED|JOB_LIST|HANDLE_LIST|GetTokenInformation|PrimaryToken|TokenIsAppContainer|TokenCapabilities|TokenAppContainerSid'
    $matches = 0
    foreach ($file in $sources) {
        $relative = [IO.Path]::GetRelativePath($sourceRoot, $file.FullName)
        $hits = @(Select-String -LiteralPath $file.FullName -Pattern $terms -CaseSensitive)
        foreach ($hit in $hits) {
            if ($matches -ge 160) {
                throw 'Native API candidate inventory exceeds output budget.'
            }
            # Source-only lines from the locked public crate, no host absolute paths.
            $line = $hit.Line.Trim()
            if ($line.Length -gt 280) {
                $line = $line.Substring(0, 280) + ' [TRUNCATED]'
            }
            Write-Output ('{0}:{1}: {2}' -f $relative, $hit.LineNumber, $line)
            $matches += 1
        }
    }
    Write-Host ('[INVENTORY] matched lines: ' + $matches)
    Write-Host '[NOT QUALIFIED] Source matches alone do not prove AppContainer support.'
}
finally {
    Pop-Location
}
