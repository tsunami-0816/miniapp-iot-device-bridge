# start_demo.ps1 — 阶段二人工走查一键启动（中间件 4 容器 + 后端 8098 + 前端预览 5188 + 模拟设备 device-001）
# 用法： powershell -ExecutionPolicy Bypass -File "06_冒烟\scripts\start_demo.ps1"
# 说明：只起本项目自己的东西（iot-bridge-* 4 容器、8098、5188、模拟器），不动别的项目 / 容器。
#       启动日志写到 06_冒烟\evidence\logs\，pid 写到同目录 *.pid。停止用 stop_demo.ps1。

$ErrorActionPreference = 'Continue'
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$SmokeDir = Split-Path -Parent $ScriptDir
$ProjRoot = Split-Path -Parent $SmokeDir
$Code = Join-Path $ProjRoot '05_代码'
$LogDir = Join-Path $SmokeDir 'evidence\logs'
if (-not (Test-Path $LogDir)) { New-Item -ItemType Directory -Force -Path $LogDir | Out-Null }

$Jar = Join-Path $Code 'backend\target\device-bridge-service.jar'
$Java = 'D:\java\jdk-17\bin\java.exe'
if (-not (Test-Path $Java)) { $Java = 'java' }

function Wait-Http([string]$url, [int]$seconds) {
    $deadline = (Get-Date).AddSeconds($seconds)
    while ((Get-Date) -lt $deadline) {
        try {
            $r = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 3
            if ($r.StatusCode -eq 200) { return $true }
        } catch { }
        Start-Sleep -Seconds 2
    }
    return $false
}

Write-Output '[1/5] 启动 4 个中间件容器（iot-bridge-mysql/redis/rabbitmq/mosquitto）...'
Push-Location $Code
$upRc = 0
try { & docker compose up -d iot-bridge-mysql iot-bridge-redis iot-bridge-rabbitmq iot-bridge-mosquitto 2>$null | Out-Null; $upRc = $LASTEXITCODE } finally { Pop-Location }
if ($upRc -ne 0) { Write-Output ("      [ERROR] docker compose up 退出码 {0}" -f $upRc); exit 1 }
$names = @('iot-bridge-mysql', 'iot-bridge-redis', 'iot-bridge-rabbitmq', 'iot-bridge-mosquitto')
$okCount = 0
for ($i = 0; $i -lt 30; $i++) {
    $okCount = 0
    foreach ($n in $names) {
        $st = (docker ps --filter "name=$n" --format '{{.Status}}')
        if ($st -like '*healthy*') { $okCount++ }
    }
    if ($okCount -eq 4) { break }
    Start-Sleep -Seconds 2
}
Write-Output ("      容器 healthy: {0}/4" -f $okCount)

Write-Output '[2/5] 启动后端（java -jar，8098）...'
$apiOut = Join-Path $LogDir 'api.out.log'
$apiErr = Join-Path $LogDir 'api.err.log'
if (Wait-Http 'http://127.0.0.1:8098/api/health' 2) {
    Write-Output '      8098 已有后端在跑，跳过启动'
} else {
    $apiArgs = @('-Xms256m', '-Xmx768m', '-jar', $Jar, '--server.port=8098', "--app.data-dir=$Code\data")
    $p = Start-Process -FilePath $Java -ArgumentList $apiArgs -WorkingDirectory $Code -RedirectStandardOutput $apiOut -RedirectStandardError $apiErr -WindowStyle Hidden -PassThru
    Set-Content -Path (Join-Path $LogDir 'api.pid') -Value $p.Id -Encoding Ascii
    if (Wait-Http 'http://127.0.0.1:8098/api/health' 90) { Write-Output ("      后端 UP (pid={0})" -f $p.Id) } else { Write-Output '      [ERROR] 后端 90s 内未起来，看 evidence\logs\api.out.log / api.err.log'; exit 1 }
}

Write-Output '[3/5] 启动前端 H5 预览（node tools/serve.mjs --port 5188）...'
if (Wait-Http 'http://127.0.0.1:5188/' 2) {
    Write-Output '      5188 已有预览服务在跑，跳过启动'
} else {
    $webOut = Join-Path $LogDir 'web.out.log'
    $webErr = Join-Path $LogDir 'web.err.log'
    $p = Start-Process -FilePath 'node' -ArgumentList @('tools\serve.mjs', '--port', '5188') -WorkingDirectory (Join-Path $Code 'frontend') -RedirectStandardOutput $webOut -RedirectStandardError $webErr -WindowStyle Hidden -PassThru
    Set-Content -Path (Join-Path $LogDir 'web.pid') -Value $p.Id -Encoding Ascii
    if (Wait-Http 'http://127.0.0.1:5188/' 30) { Write-Output ("      前端预览 UP (pid={0})" -f $p.Id) } else { Write-Output '      [ERROR] 前端 5188 未起来，看 evidence\logs\web.out.log'; exit 1 }
}

Write-Output '[4/5] 给 device-001 签发一次性凭证...'
$secretFile = Join-Path $LogDir 'device-001.secret'
$secret = & py -3.11 -X utf8 (Join-Path $ScriptDir 'issue_cred.py') 'device-001' '--out' $secretFile
if (-not $secret -or $secret.Length -lt 32) { Write-Output '      [ERROR] 签发失败'; exit 1 }
Write-Output ("      secret 已签发（长度 {0}，临时文件 evidence\logs\device-001.secret）" -f $secret.Length)

Write-Output '[5/5] 启动模拟设备 device-001（连 MQTT 1883，自动配网上线）...'
$simOut = Join-Path $LogDir 'sim.out.log'
$simErr = Join-Path $LogDir 'sim.err.log'
$simArgs = @('-3.11', '-X', 'utf8', (Join-Path $Code 'simulator\sim_device.py'), '--sn', 'device-001', '--secret', $secret)
$p = Start-Process -FilePath 'py' -ArgumentList $simArgs -WorkingDirectory (Join-Path $Code 'simulator') -RedirectStandardOutput $simOut -RedirectStandardError $simErr -WindowStyle Hidden -PassThru
Set-Content -Path (Join-Path $LogDir 'sim.pid') -Value $p.Id -Encoding Ascii
Start-Sleep -Seconds 4
try {
    $h = Invoke-WebRequest -Uri 'http://127.0.0.1:8098/api/health' -UseBasicParsing -TimeoutSec 5
    Write-Output ("      health: " + $h.Content)
} catch { Write-Output '      [WARN] health 查询失败' }

Write-Output ''
Write-Output '===== 阶段二走查环境已就绪 ====='
Write-Output '前端 H5 预览： http://127.0.0.1:5188/#/pages/index/index'
Write-Output '后端健康检查： http://127.0.0.1:8098/api/health'
Write-Output 'Swagger UI：    http://127.0.0.1:8098/swagger-ui/index.html'
Write-Output '走查清单：      06_冒烟\阶段二人工走查清单.md'
Write-Output '停止环境：      powershell -ExecutionPolicy Bypass -File "06_冒烟\scripts\stop_demo.ps1"'
exit 0