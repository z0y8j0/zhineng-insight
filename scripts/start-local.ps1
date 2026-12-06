$ErrorActionPreference = 'Stop'
$packageRoot = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $packageRoot 'backend'
$frontend = Join-Path $packageRoot 'frontend'
$python = Join-Path $backend '.venv\Scripts\python.exe'
$vite = Join-Path $frontend 'node_modules\vite\bin\vite.js'
$logs = Join-Path $packageRoot '应用数据\logs'
New-Item -ItemType Directory -Force -Path $logs | Out-Null
if (-not (Test-Path $python)) { throw '后端虚拟环境不存在，请先运行 scripts\setup-local.ps1。' }
if (-not (Test-Path $vite)) { throw '前端依赖不存在，请先运行 scripts\setup-local.ps1。' }
if (-not (Test-Path (Join-Path $backend '.env.local'))) { throw 'backend\.env.local 不存在，请先运行 scripts\setup-local.ps1。' }

if (-not (Get-NetTCPConnection -State Listen -LocalPort 8010 -ErrorAction SilentlyContinue)) {
    Start-Process -FilePath $python -ArgumentList @('-m','uvicorn','app.main:app','--host','127.0.0.1','--port','8010') -WorkingDirectory $backend -WindowStyle Hidden -RedirectStandardOutput (Join-Path $logs 'backend.out.log') -RedirectStandardError (Join-Path $logs 'backend.err.log') | Out-Null
}
if (-not (Get-NetTCPConnection -State Listen -LocalPort 5175 -ErrorAction SilentlyContinue)) {
    $node = (Get-Command node.exe -ErrorAction Stop).Source
    Start-Process -FilePath $node -ArgumentList @($vite,'--host','127.0.0.1','--port','5175','--strictPort') -WorkingDirectory $frontend -WindowStyle Hidden -RedirectStandardOutput (Join-Path $logs 'frontend.out.log') -RedirectStandardError (Join-Path $logs 'frontend.err.log') | Out-Null
}
Start-Sleep -Seconds 3
& (Join-Path $PSScriptRoot 'check-local.ps1')
