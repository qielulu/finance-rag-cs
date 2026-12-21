# Stop both FastAPI services started by start_all.ps1 (Windows PowerShell 5.1 compatible).
# Usage:  powershell -ExecutionPolicy Bypass -File scripts\stop_all.ps1
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$PidFile = Join-Path $PSScriptRoot ".pids"

if (-not (Test-Path $PidFile)) {
    Write-Host "未找到 PID 文件（服务可能未启动）: $PidFile"
    exit 0
}

Get-Content $PidFile | ForEach-Object {
    $Line = $_.Trim()
    if (-not $Line) { return }
    $Parts = $Line.Split("=", 2)
    if ($Parts.Length -ne 2) { return }
    $Name = $Parts[0]
    $ProcId = 0
    if (-not [int]::TryParse($Parts[1], [ref]$ProcId)) { return }
    $Proc = Get-Process -Id $ProcId -ErrorAction SilentlyContinue
    if ($null -ne $Proc) {
        Stop-Process -Id $ProcId -Force
        Write-Host ("[stopped] {0} pid={1}" -f $Name, $ProcId)
    } else {
        Write-Host ("[not running] {0} pid={1}" -f $Name, $ProcId)
    }
}

Remove-Item -Path $PidFile -Force
Write-Host "已清理 PID 文件"
