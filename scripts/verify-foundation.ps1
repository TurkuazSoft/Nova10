# Dosya Yolu: REPO_ROOT/scripts/verify-foundation.ps1
# Amac: Foundation dogrulamasini yerel ve hosted ortamda ortak calistirir
# Modul - PowerShell
# Version: 0.1.0
# Aciklama: Sabit toolchain, zorunlu native testler ve fail-fast exit
# Bagimli Oldugu Katman: Tool | Test

#Requires -Version 7.0
[CmdletBinding()]
param(
    [string]$PythonPath,
    [switch]$RequireLinuxBoundingSet,
    [switch]$RequireLinuxNamespaces,
    [switch]$RequireWindowsAppContainer
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

# @dev-id NOVA10-TOOL-001
# @purpose Native komut basarisizliklarini kaybetmeden dogrulamayi durdurur.
# @reason PowerShell native exit code kendiliginden terminating error olmayabilir.
# @contract No release, install, credential or repository mutation.
function Invoke-Check {
    param(
        [Parameter(Mandatory)][string]$Executable,
        [Parameter(Mandatory)][string[]]$Arguments
    )
    Write-Host ('[CHECK] ' + [IO.Path]::GetFileName($Executable) + ' ' + ($Arguments -join ' '))
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Native verification failed with exit code $LASTEXITCODE."
    }
}

$root = Split-Path -Parent $PSScriptRoot
$oldPython = [Environment]::GetEnvironmentVariable('NOVA10_TEST_PYTHON', 'Process')
$oldSetpriv = [Environment]::GetEnvironmentVariable('NOVA10_TEST_SETPRIV', 'Process')
$oldWindowsFixture = [Environment]::GetEnvironmentVariable('NOVA10_TEST_WINDOWS_FIXTURE', 'Process')
Push-Location -LiteralPath $root
try {
    if (-not ($IsWindows -or $IsLinux)) {
        throw 'Unsupported verification platform.'
    }
    if (($RequireLinuxBoundingSet -or $RequireLinuxNamespaces) -and -not $IsLinux) {
        throw 'Strict native Linux qualification requires Linux.'
    }
    if ($RequireWindowsAppContainer -and -not $IsWindows) {
        throw 'AppContainer qualification requires Windows.'
    }
    $cargo = (Get-Command cargo -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
    $rustup = (Get-Command rustup -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source

    if (-not $PythonPath) {
        $PythonPath = (Get-Command python -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
    }
    if (-not [IO.Path]::IsPathFullyQualified($PythonPath) -or
        -not (Test-Path -LiteralPath $PythonPath -PathType Leaf)) {
        throw 'PythonPath must be an absolute path to a trusted executable.'
    }
    $resolvedPython = & $PythonPath -I -S -c 'import sys; assert sys.version_info >= (3, 10); print(sys.executable)'
    if ($LASTEXITCODE -ne 0) {
        throw 'Trusted Python 3.10 or newer is required.'
    }
    $env:NOVA10_TEST_PYTHON = ([string]$resolvedPython).Trim()
    if (-not [IO.Path]::IsPathFullyQualified($env:NOVA10_TEST_PYTHON) -or
        -not (Test-Path -LiteralPath $env:NOVA10_TEST_PYTHON -PathType Leaf)) {
        throw 'Python returned an invalid executable path.'
    }

    Invoke-Check $rustup @('show')
    Invoke-Check $cargo @('fmt', '--all', '--', '--check')
    Invoke-Check $cargo @('clippy', '--workspace', '--all-targets', '--locked', '--', '-D', 'warnings')
    Invoke-Check $cargo @('clippy', '--locked', '-p', 'nova10-runtime', '--all-targets', '--features', 'experimental-auth', '--', '-D', 'warnings')
    Invoke-Check $cargo @('build', '--workspace', '--locked')
    Invoke-Check $cargo @('test', '--workspace', '--locked')
    Invoke-Check $env:NOVA10_TEST_PYTHON @('-I', '-S', 'crates/nova10-cli/tests/ollama_adapter_probe.py')
    Invoke-Check $env:NOVA10_TEST_PYTHON @('-I', '-S', 'crates/nova10-runtime/tests/fixtures/tpm_discovery_probe.py', '--probe')

    if ($IsWindows) {
        & (Join-Path $PSScriptRoot 'inspect-windows-adapter.ps1')
        Invoke-Check $env:NOVA10_TEST_PYTHON @('-I', '-S', 'crates/nova10-runtime/tests/fixtures/windows_token_probe.py')
        if ($RequireWindowsAppContainer) {
            $records = & $cargo test --locked -p nova10-runtime --test owned_child --no-run --message-format=json
            if ($LASTEXITCODE -ne 0) {
                throw 'Trusted Windows fixture build failed.'
            }
            $artifacts = @($records | ForEach-Object { $_ | ConvertFrom-Json } |
                Where-Object {
                    $_.reason -eq 'compiler-artifact' -and
                    $_.target.name -eq 'owned_child' -and
                    $_.target.kind -contains 'test' -and $_.executable
                })
            if ($artifacts.Count -ne 1) {
                throw 'Expected exactly one owned_child test executable.'
            }
            $env:NOVA10_TEST_WINDOWS_FIXTURE = [string]$artifacts[0].executable
            if (-not [IO.Path]::IsPathFullyQualified($env:NOVA10_TEST_WINDOWS_FIXTURE) -or
                -not (Test-Path -LiteralPath $env:NOVA10_TEST_WINDOWS_FIXTURE -PathType Leaf)) {
                throw 'Invalid trusted Windows fixture path.'
            }
            Invoke-Check $env:NOVA10_TEST_PYTHON @('-I', '-S', 'crates/nova10-runtime/tests/fixtures/windows_token_probe.py', '--suspended-appcontainer')
        }
        else {
            Write-Host '[NOT RUN] Windows suspended AppContainer qualification; full sandbox remains unqualified.'
        }
    }

    if ($IsLinux) {
        $env:NOVA10_TEST_SETPRIV = (Get-Command setpriv -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
        if (-not [IO.Path]::IsPathFullyQualified($env:NOVA10_TEST_SETPRIV)) {
            throw 'Trusted setpriv executable is required.'
        }
        Invoke-Check $cargo @('test', '--locked', '-p', 'nova10-runtime', '--test', 'owned_child', 'linux_no_new_privileges_is_observed_after_exec', '--', '--ignored', '--exact')
        Invoke-Check $env:NOVA10_TEST_PYTHON @('-I', '-S', 'crates/nova10-runtime/tests/fixtures/linux_namespace_probe.py', '--seccomp-only')
        if ($RequireLinuxBoundingSet) {
            Invoke-Check $cargo @('test', '--locked', '-p', 'nova10-runtime', '--test', 'owned_child', 'linux_empty_bounding_set_after_exec', '--', '--ignored', '--exact')
        }
        else {
            Write-Host '[NOT RUN] Linux empty bounding-set qualification; full sandbox remains unqualified.'
        }
        if ($RequireLinuxNamespaces) {
            Invoke-Check $env:NOVA10_TEST_PYTHON @('-I', '-S', 'crates/nova10-runtime/tests/fixtures/linux_namespace_probe.py')
        }
        else {
            Write-Host '[NOT RUN] Linux namespace fixture; full sandbox remains unqualified.'
        }
    }

    Invoke-Check $cargo @('test', '--locked', '-p', 'nova10-runtime', '--test', 'python_worker', '--', '--ignored')
    Invoke-Check $cargo @('test', '--locked', '-p', 'nova10-runtime', '--features', 'experimental-auth', '--test', 'python_proof', '--', '--ignored')
    Invoke-Check $cargo @('test', '--locked', '-p', 'nova10-runtime', '--features', 'experimental-auth', '--test', 'process_identity')
    Invoke-Check $cargo @('test', '--locked', '-p', 'nova10-runtime', '--features', 'experimental-auth', '--test', 'pipe_observer')
    Invoke-Check $cargo @('test', '--locked', '-p', 'nova10-runtime', '--features', 'experimental-auth', '--lib')
    Invoke-Check $cargo @('test', '--locked', '-p', 'nova10-ipc', '--test', 'crypto_conformance')
    Invoke-Check $cargo @('clippy', '--locked', '-p', 'nova10-ipc', '--all-targets', '--features', 'experimental-auth', '--', '-D', 'warnings')
    Invoke-Check $cargo @('test', '--locked', '-p', 'nova10-ipc', '--features', 'experimental-auth', '--lib')
    Invoke-Check $cargo @('run', '--locked', '-p', 'nova10-cli', '--', '--version')
    Write-Host '[PASS] Foundation platform checks completed. Dependency audit is separate.'
}
finally {
    [Environment]::SetEnvironmentVariable('NOVA10_TEST_PYTHON', $oldPython, 'Process')
    [Environment]::SetEnvironmentVariable('NOVA10_TEST_SETPRIV', $oldSetpriv, 'Process')
    [Environment]::SetEnvironmentVariable('NOVA10_TEST_WINDOWS_FIXTURE', $oldWindowsFixture, 'Process')
    Pop-Location
}
