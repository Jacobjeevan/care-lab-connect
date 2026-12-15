# Daily Lab Connect database backup (registered by 2-setup). Keeps 14 days.
$ErrorActionPreference = 'Stop'
$Root = 'C:\LabConnect'
$EnvFile = Join-Path $Root 'private\labconnect.env'
$Compose = Join-Path $Root 'src\deploy\standalone\compose.yaml'
$Backups = Join-Path $Root 'backups'
$env:LABCONNECT_ENV_FILE = $EnvFile
$out = Join-Path $Backups ("labconnect-{0}.dump" -f (Get-Date -Format 'yyyy-MM-dd'))

& docker.exe compose -p labconnect --env-file $EnvFile -f $Compose exec -T db pg_dump -U labconnect -Fc -f /tmp/labconnect.dump labconnect
if ($LASTEXITCODE -ne 0) { throw 'pg_dump failed' }
& docker.exe compose -p labconnect --env-file $EnvFile -f $Compose cp db:/tmp/labconnect.dump $out
if ($LASTEXITCODE -ne 0) { throw 'Copying the backup failed' }
Get-ChildItem $Backups -Filter 'labconnect-*.dump' | Where-Object LastWriteTime -lt (Get-Date).AddDays(-14) | Remove-Item
