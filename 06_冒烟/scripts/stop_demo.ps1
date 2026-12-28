# stop_demo.ps1 — 停止 start_demo.ps1 起的本项目进程与容器（只停 iot-bridge-*，不动别的项目）
# 用法： powershell -ExecutionPolicy Bypass -File "06_冒烟\scripts\stop_demo.ps1"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$SmokeDir = Split-Path -Parent $ScriptDir
$ProjRoot = Split-Path -Parent $SmokeDir
$Code = Join-Path $ProjRoot '05_代码'
$LogDir = Join-Path $SmokeDir 'evidence\logs'

foreach ($n in @('sim.pid', 'web.pid', 'api.pid')) {
    $f = Join-Path $LogDir $n
    if (Test-Path $f) {
        $id = (Get-Content $f -ErrorAction SilentlyContinue | Select-Object -First 1)
        if ($id) {
            try {
                Stop-Process -Id ([int]$id) -Force -ErrorAction Stop
                Write-Output ("stopped {0} pid={1}" -f $n, $id)
            } catch {
                Write-Output ("{0} pid={1} 已不在运行" -f $n, $id)
            }
        }
        Remove-Item $f -Force -ErrorAction SilentlyContinue
    }
}

Push-Location $Code
try { docker stop iot-bridge-mysql iot-bridge-redis iot-bridge-rabbitmq iot-bridge-mosquitto | Out-Null; Write-Output 'stopped iot-bridge-* 4 containers' } catch { Write-Output ('docker stop warn: ' + $_.Exception.Message) } finally { Pop-Location }
Remove-Item (Join-Path $LogDir 'device-001.secret') -Force -ErrorAction SilentlyContinue
exit 0