<#
.SYNOPSIS
    一键启动开发环境，并给出手机可访问的局域网地址。

.DESCRIPTION
    做四件事：
    1. 选一个可用的内网 IPv4（优先 192.168 / 10. / 172.16-31）；
    2. 放行 5173 / 5174 入站端口（需管理员，未提权时只打印命令）；
    3. 启动后端(8000)、管理端(5173)、H5(5174)，日志写到 logs/dev-*.log；
    4. 等健康检查通过后，打印手机可直接打开的地址。

.PARAMETER Stop
    停止由本脚本启动的三个服务。

.PARAMETER SkipFirewall
    跳过防火墙规则创建。

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\scripts\dev-lan.ps1
    powershell -ExecutionPolicy Bypass -File .\scripts\dev-lan.ps1 -Stop
#>
[CmdletBinding()]
param(
    [switch]$Stop,
    [switch]$SkipFirewall
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$logDir = Join-Path $root 'logs'
$pidFile = Join-Path $env:TEMP 'fresh-rag-dev.json'
$backendDir = Join-Path $root 'backend'
$adminDir = Join-Path $root 'admin-web'
$h5Dir = Join-Path $root 'h5-web'

function Write-Step([string]$text) { Write-Host "==> $text" -ForegroundColor Cyan }
function Write-Ok([string]$text) { Write-Host "    $text" -ForegroundColor Green }
function Write-Warn([string]$text) { Write-Host "    $text" -ForegroundColor Yellow }

# ---------------------------------------------------------------- 停止
if ($Stop) {
    if (-not (Test-Path $pidFile)) {
        Write-Warn '没有找到上次启动记录，可能已经停止。'
        return
    }
    $saved = Get-Content $pidFile -Raw | ConvertFrom-Json
    foreach ($item in $saved.services) {
        try {
            # 杀掉整棵进程树：npm 会派生子进程，只杀父进程端口不释放
            taskkill /PID $item.pid /T /F 2>$null | Out-Null
            Write-Ok "已停止 $($item.name) (PID $($item.pid))"
        } catch {
            Write-Warn "$($item.name) 已退出"
        }
    }
    Remove-Item $pidFile -ErrorAction SilentlyContinue
    return
}

# ---------------------------------------------------------------- 内网 IP
Write-Step '查找可用的内网地址'
$candidates = Get-NetIPAddress -AddressFamily IPv4 |
    Where-Object {
        $_.IPAddress -notlike '127.*' -and
        $_.IPAddress -notlike '169.254.*' -and
        $_.AddressState -eq 'Preferred'
    } |
    Sort-Object @{ Expression = { if ($_.IPAddress -like '192.168.*') { 0 }
                                  elseif ($_.IPAddress -like '10.*') { 1 }
                                  elseif ($_.IPAddress -match '^172\.(1[6-9]|2\d|3[01])\.') { 2 }
                                  else { 3 } } }, InterfaceMetric

if (-not $candidates) {
    Write-Warn '没有找到内网地址，请确认已连接 Wi-Fi 或网线。'
    return
}

$lanIp = $candidates[0].IPAddress
Write-Ok "使用地址：$lanIp（网卡：$($candidates[0].InterfaceAlias)）"
if ($candidates.Count -gt 1) {
    Write-Warn "其他可用地址：$(($candidates | Select-Object -Skip 1 -First 3 | ForEach-Object { $_.IPAddress }) -join ', ')"
}

# ---------------------------------------------------------------- 防火墙
if (-not $SkipFirewall) {
    Write-Step '检查防火墙规则'
    $isAdmin = ([Security.Principal.WindowsPrincipal] [Security.Principal.WindowsIdentity]::GetCurrent()
    ).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)

    $ports = @(5173, 5174)
    foreach ($port in $ports) {
        $ruleName = "FreshRAG-$port"
        $exists = Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue
        if ($exists) {
            Write-Ok "规则 $ruleName 已存在"
            continue
        }
        if (-not $isAdmin) {
            Write-Warn "缺少管理员权限，请用【管理员 PowerShell】执行一次："
            Write-Host "      New-NetFirewallRule -DisplayName `"$ruleName`" -Direction Inbound -LocalPort $port -Protocol TCP -Action Allow" -ForegroundColor DarkGray
            continue
        }
        try {
            New-NetFirewallRule -DisplayName $ruleName -Direction Inbound -LocalPort $port `
                -Protocol TCP -Action Allow -Profile Private | Out-Null
            Write-Ok "已放行 $port（仅专用网络）"
        } catch {
            Write-Warn "放行 $port 失败：$($_.Exception.Message)"
        }
    }
}

# ---------------------------------------------------------------- 清理旧进程
Write-Step '清理占用端口的旧进程'
foreach ($port in @(8000, 5173, 5174)) {
    $conn = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    if ($conn) {
        $procId = ($conn | Select-Object -First 1).OwningProcess
        try {
            taskkill /PID $procId /T /F 2>$null | Out-Null
            Write-Ok "已释放端口 $port（PID $procId）"
        } catch {
            Write-Warn "端口 $port 被占用但无法释放，请手动处理"
        }
    }
}

New-Item -ItemType Directory -Force -Path $logDir | Out-Null

# ---------------------------------------------------------------- 启动
$python = Join-Path $backendDir '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) {
    Write-Warn "未找到虚拟环境：$python"
    Write-Warn '请先执行：cd backend; python -m venv .venv; .\.venv\Scripts\pip install -r requirements.txt'
    return
}

$services = @()

Write-Step '启动后端 (8000)'
$api = Start-Process -FilePath $python `
    -ArgumentList '-m', 'uvicorn', 'app.main:app', '--host', '0.0.0.0', '--port', '8000' `
    -WorkingDirectory $backendDir -WindowStyle Hidden `
    -RedirectStandardOutput (Join-Path $logDir 'dev-api.log') `
    -RedirectStandardError (Join-Path $logDir 'dev-api.err.log') `
    -PassThru
$services += [pscustomobject]@{ name = 'api'; pid = $api.Id }
Write-Ok "PID $($api.Id)"

foreach ($item in @(
    @{ name = 'admin'; dir = $adminDir; port = 5173 },
    @{ name = 'h5'; dir = $h5Dir; port = 5174 }
)) {
    Write-Step "启动$($item.name) ($($item.port))"
    if (-not (Test-Path (Join-Path $item.dir 'node_modules'))) {
        Write-Warn "未安装依赖，跳过。请先执行：cd $($item.name)-web; npm install"
        continue
    }
    $log = Join-Path $logDir "dev-$($item.name).log"
    $err = Join-Path $logDir "dev-$($item.name).err.log"
    $proc = Start-Process -FilePath 'cmd.exe' `
        -ArgumentList '/c', "npm run dev > `"$log`" 2>`"$err`"" `
        -WorkingDirectory $item.dir -WindowStyle Hidden -PassThru
    $services += [pscustomobject]@{ name = $item.name; pid = $proc.Id }
    Write-Ok "PID $($proc.Id)"
}

$services | ConvertTo-Json -Depth 3 | Set-Content -Path $pidFile -Encoding UTF8

# ---------------------------------------------------------------- 等待就绪
Write-Step '等待服务就绪'
$ready = $false
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Seconds 1
    try {
        $res = Invoke-WebRequest "http://127.0.0.1:8000/healthz" -UseBasicParsing -TimeoutSec 2
        if ($res.StatusCode -eq 200) { $ready = $true; break }
    } catch { }
}
if ($ready) { Write-Ok '后端健康检查通过' }
else { Write-Warn "后端 30 秒内未就绪，请看 logs\dev-api.err.log" }

foreach ($pair in @(@{ port = 5173; name = '管理端' }, @{ port = 5174; name = 'H5' })) {
    $ok = $false
    for ($i = 0; $i -lt 20; $i++) {
        Start-Sleep -Seconds 1
        try {
            $r = Invoke-WebRequest "http://127.0.0.1:$($pair.port)/" -UseBasicParsing -TimeoutSec 2
            if ($r.StatusCode -eq 200) { $ok = $true; break }
        } catch { }
    }
    if ($ok) { Write-Ok "$($pair.name) 已就绪" } else { Write-Warn "$($pair.name) 未就绪，看 logs\dev-$($pair.name -replace '端','').err.log" }
}

# ---------------------------------------------------------------- 输出
$green = 'Green'
Write-Host ''
Write-Host '======================== 手机访问地址 ========================' -ForegroundColor $green
Write-Host "  学生端 H5   http://$lanIp`:5174/m/" -ForegroundColor $green
Write-Host "  管理端      http://$lanIp`:5173/" -ForegroundColor $green
Write-Host "  本机接口    http://127.0.0.1:8000/docs" -ForegroundColor $green
Write-Host '==============================================================' -ForegroundColor $green
Write-Host ''
Write-Host '演示账号：' -ForegroundColor Gray
Write-Host '  平台超管    admin / Admin@12345' -ForegroundColor Gray
Write-Host '  学校管理员  qmu_admin / School@12345' -ForegroundColor Gray
Write-Host '  新生        2026010101 / 010101Qm' -ForegroundColor Gray
Write-Host ''
Write-Host '注意：' -ForegroundColor Yellow
Write-Host '  1. 手机与电脑必须在同一 Wi-Fi；公司/校园网若开启 AP 隔离会连不通。' -ForegroundColor Yellow
Write-Host '  2. HTTP 下摄像头不可用，扫码核销请用扫码枪或手输学号；需要摄像头请用 cpolar 的 HTTPS 域名（见 docs/15）。' -ForegroundColor Yellow
Write-Host '  3. 电脑休眠或断网会导致服务中断，演示期间请保持唤醒。' -ForegroundColor Yellow
Write-Host ''
Write-Host '停止服务：powershell -ExecutionPolicy Bypass -File .\scripts\dev-lan.ps1 -Stop' -ForegroundColor DarkGray
Write-Host '日志目录：logs\dev-*.log' -ForegroundColor DarkGray
