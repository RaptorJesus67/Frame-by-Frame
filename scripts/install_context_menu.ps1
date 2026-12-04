<#
.SYNOPSIS
    Registers the "Process with Frame by Frame" context menu in Windows Explorer & 3rd-party file managers.
#>
param(
    [ValidateSet("hkcu", "hklm")]
    [string]$Scope = "hkcu",
    [string]$Label = "Process with Frame by Frame",
    [string]$Extensions = "mp4,mkv,mov,avi,webm,m4v,wmv,flv,ts"
)

$ErrorActionPreference = "Stop"

$ContextExe = (Get-Command fbf-context -ErrorAction SilentlyContinue).Source
if (-not $ContextExe) {
    throw "fbf-context not found on PATH. Run .\scripts\install.ps1 first."
}

$RootPath = if ($Scope -eq "hklm") { "Registry::HKEY_LOCAL_MACHINE\SOFTWARE\Classes" } else { "Registry::HKEY_CURRENT_USER\Software\Classes" }
$ExtList = $Extensions.Split(",") | ForEach-Object { $_.Trim().TrimStart(".") } | Where-Object { $_ }

$Targets = @()
foreach ($ext in $ExtList) {
    $Targets += "SystemFileAssociations\.$ext"
}
$Targets += "Directory"

foreach ($target in $Targets) {
    $BaseKey = Join-Path $RootPath "$target\shell\FrameByFrame"
    $CmdKey = Join-Path $BaseKey "command"
    New-Item -Path $CmdKey -Force | Out-Null
    Set-ItemProperty -Path $BaseKey -Name "(Default)" -Value $Label
    Set-ItemProperty -Path $BaseKey -Name "Icon" -Value "shell32.dll,115"
    Set-ItemProperty -Path $BaseKey -Name "MultiSelectModel" -Value "Player"
    Set-ItemProperty -Path $CmdKey -Name "(Default)" -Value "`"$ContextExe`" `"%1`""
}

Write-Host "[Frame by Frame] Registered '$Label' for $($Targets.Count) associations ($($Scope.ToUpper()))." -ForegroundColor Green
