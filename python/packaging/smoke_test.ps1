# Start dist\ScreenTime.exe against a fresh database, give it time to start, then check that it
# created the database from the bundled schema and logged no errors. Run from python/.
$ErrorActionPreference = "Stop"
$dir = Join-Path $env:RUNNER_TEMP "screentime-smoke"
New-Item -ItemType Directory -Force $dir | Out-Null
$db = Join-Path $dir "screentime.db"
$log = Join-Path $dir "screentime.log"

Start-Process -FilePath "dist\ScreenTime.exe" -ArgumentList "--db", "`"$db`""
Start-Sleep -Seconds 20
$running = @(Get-Process ScreenTime -ErrorAction SilentlyContinue)
$running | Stop-Process -Force
Start-Sleep -Seconds 2

if (Test-Path $log) { Get-Content $log }
if ($running.Count -eq 0) { throw "ScreenTime.exe was not running after 20 seconds" }
if (-not (Test-Path $db)) { throw "ScreenTime.exe did not create $db" }
if ((Test-Path $log) -and (Select-String -Path $log -Pattern "ERROR|Traceback" -Quiet)) {
    throw "ScreenTime.exe logged an error"
}
python -c "import sqlite3, sys; n = sqlite3.connect(sys.argv[1]).execute('select count(*) from categories').fetchone()[0]; assert n > 0, 'no categories'; print(n, 'categories seeded')" $db
