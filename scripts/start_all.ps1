# Start both FastAPI services from the repo root (Windows PowerShell 5.1 compatible).
# Usage:  powershell -ExecutionPolicy Bypass -File scripts\start_all.ps1
param(
    [int]$ImportPort = 8001,
    [int]$QueryPort = 8002
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) {
    Write-Host "未找到 .venv，请先在仓库根执行: uv sync" -ForegroundColor Red
    exit 1
}

$LogDir = Join-Path $Root "temp-files\logs"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$PidFile = Join-Path $PSScriptRoot ".pids"

$Servers = @(
    @{ Name = "import_server"; Module = "web.import_server.main:app"; Port = $ImportPort },
    @{ Name = "query_server";  Module = "web.query_server.main:app";  Port = $QueryPort }
)

$Lines = @()
foreach ($S in $Servers) {
    $OutLog = Join-Path $LogDir ($S.Name + ".out.log")
    $ErrLog = Join-Path $LogDir ($S.Name + ".err.log")
    $Proc = Start-Process -FilePath $Python `
        -ArgumentList "-m", "uvicorn", $S.Module, "--host", "127.0.0.1", "--port", $S.Port `
        -WorkingDirectory $Root `
        -RedirectStandardOutput $OutLog `
        -RedirectStandardError $ErrLog `
        -PassThru -WindowStyle Hidden
    $Lines += ("{0}={1}" -f $S.Name, $Proc.Id)
    Write-Host ("[started] {0} pid={1} http://localhost:{2}" -f $S.Name, $Proc.Id, $S.Port)
}

Set-Content -Path $PidFile -Value $Lines -Encoding ASCII
Write-Host ("PID 文件: {0}" -f $PidFile)
Write-Host "健康检查: .venv\Scripts\python.exe scripts\check_health.py"
