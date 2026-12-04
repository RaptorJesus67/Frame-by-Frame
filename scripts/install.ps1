<#
.SYNOPSIS
    Installs Frame by Frame (fbf) Python CLI, dependencies, and optional Windows Explorer context menu.
.EXAMPLE
    .\scripts\install.ps1
    .\scripts\install.ps1 -WithContextMenu -UseVenv
    .\scripts\install.ps1 -WithEnhance
#>
param(
    [switch]$UseVenv,
    [switch]$WithContextMenu,
    [switch]$WithEnhance,
    [ValidateSet("hkcu", "hklm")]
    [string]$ContextScope = "hkcu",
    [string]$MenuLabel = "Process with Frame by Frame"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Push-Location $RepoRoot

try {
    Write-Host "[Frame by Frame] Checking Python installation..." -ForegroundColor Cyan
    $PythonCmd = Get-Command python -ErrorAction SilentlyContinue
    if (-not $PythonCmd) {
        $PythonCmd = Get-Command py -ErrorAction SilentlyContinue
    }
    if (-not $PythonCmd) {
        throw "Python 3.9+ was not found on PATH. Install Python from https://www.python.org/downloads/ first."
    }

    if ($UseVenv) {
        Write-Host "[Frame by Frame] Creating virtual environment in .venv..." -ForegroundColor Cyan
        & $PythonCmd.Source -m venv .venv
        $PipBin = Join-Path $RepoRoot ".venv\Scripts\pip.exe"
        $FbfBin = Join-Path $RepoRoot ".venv\Scripts\fbf.exe"
    } else {
        $PipBin = "pip"
        $FbfBin = "fbf"
    }

    Write-Host "[Frame by Frame] Installing dependencies from requirements.txt..." -ForegroundColor Cyan
    & $PipBin install --upgrade pip
    & $PipBin install -r requirements.txt

    if ($WithEnhance) {
        Write-Host "[Frame by Frame] Installing optional OpenModelDB AI restoration extras (requirements-enhance.txt)..." -ForegroundColor Cyan
        & $PipBin install -r requirements-enhance.txt
    }

    Write-Host "[Frame by Frame] Installing Frame by Frame (fbf) package in editable mode..." -ForegroundColor Cyan
    & $PipBin install --upgrade --force-reinstall --no-deps -e .

    Write-Host "[Frame by Frame] Detecting CPU threads and initializing config.json..." -ForegroundColor Cyan
    $TotalCpuThreads = [Environment]::ProcessorCount
    $MaxThreads = [Math]::Max(4, $TotalCpuThreads - 4)
    Write-Host "[Frame by Frame] Detected $TotalCpuThreads CPU threads -> #max-workers set to $MaxThreads (total - 4, min 4)." -ForegroundColor Cyan
    & $FbfBin config --init config.json --if-missing --max-workers $MaxThreads

    Write-Host "[Frame by Frame] Running environment diagnostics..." -ForegroundColor Cyan
    & $FbfBin doctor

    if ($WithContextMenu) {
        Write-Host "[Frame by Frame] Registering Windows Explorer context menu ('$MenuLabel')..." -ForegroundColor Cyan
        & $FbfBin context-menu install --scope $ContextScope --label $MenuLabel
    }

    Write-Host "[Frame by Frame] Installation complete. Run 'fbf --help' or 'fbf --config' to begin." -ForegroundColor Green
}
finally {
    Pop-Location
}
