<#
.SYNOPSIS
    Removes the "Process with Frame by Frame" Windows Explorer context menu entries.
#>
param(
    [ValidateSet("hkcu", "hklm")]
    [string]$Scope = "hkcu",
    [string]$Extensions = "mp4,mkv,mov,avi,webm,m4v,wmv,flv,ts"
)

$ErrorActionPreference = "Stop"
$RootPath = if ($Scope -eq "hklm") { "Registry::HKEY_LOCAL_MACHINE\SOFTWARE\Classes" } else { "Registry::HKEY_CURRENT_USER\Software\Classes" }
$ExtList = $Extensions.Split(",") | ForEach-Object { $_.Trim().TrimStart(".") } | Where-Object { $_ }

$Targets = @()
foreach ($ext in $ExtList) {
    $Targets += "SystemFileAssociations\.$ext"
}
$Targets += "Directory"

$Removed = 0
foreach ($target in $Targets) {
    $BaseKey = Join-Path $RootPath "$target\shell\FrameByFrame"
    if (Test-Path $BaseKey) {
        Remove-Item -Path $BaseKey -Recurse -Force
        $Removed++
    }
}

Write-Host "[Frame by Frame] Removed $Removed context-menu registration(s) from $($Scope.ToUpper())." -ForegroundColor Yellow
