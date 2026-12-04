[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Binary,
    [Parameter(Mandatory)][uri]$Server,
    [Parameter(Mandatory)][string]$EnrollmentFile,
    [string]$CaFile
)
$ErrorActionPreference = 'Stop'
if ($Server.Scheme -ne 'https' -or -not $Server.AbsolutePath.EndsWith('/')) {
    throw 'An HTTPS gateway URL ending in a slash is required.'
}
if (Get-Service -Name CareLabConnect -ErrorAction SilentlyContinue) {
    throw 'Service already installed. Follow the upgrade procedure.'
}
$program = Join-Path $env:ProgramFiles 'CARE Lab Connect'
$data = Join-Path $env:ProgramData 'CARE Lab Connect'
$state = Join-Path $data 'state'
$config = Join-Path $data 'agent.json'
$exe = Join-Path $program 'labconnect-agent.exe'
$enroll = Join-Path $data 'enrollment'
function Set-PrivateAcl([string]$Path, [string]$ServiceRights) {
    # Well-known SIDs work on localized Windows installations.
    & icacls.exe $Path '/inheritance:r' '/grant:r' '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' $ServiceRights | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Could not protect $Path" }
}
New-Item -ItemType Directory -Force -Path $program, $data | Out-Null
Copy-Item -LiteralPath $Binary -Destination $exe -Force
$command = '"{0}" service -config "{1}"' -f $exe, $config
# LocalService gets access through this service's unique SID only.
New-Service -Name CareLabConnect -DisplayName 'CARE Lab Connect' -BinaryPathName $command -StartupType Automatic | Out-Null
& sc.exe config CareLabConnect obj= 'NT AUTHORITY\LocalService' | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Service account configuration failed' }
& sc.exe sidtype CareLabConnect unrestricted | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Service SID could not be enabled' }
Set-PrivateAcl $data 'NT SERVICE\CareLabConnect:(OI)(CI)RX'
New-Item -ItemType Directory -Force -Path $state | Out-Null
Set-PrivateAcl $state 'NT SERVICE\CareLabConnect:(OI)(CI)M'
Copy-Item -LiteralPath $EnrollmentFile -Destination $enroll -Force
$ca = ''
if ($CaFile) {
    $ca = Join-Path $data 'ca.pem'
    Copy-Item -LiteralPath $CaFile -Destination $ca -Force
}
$values = @{ server=$Server.AbsoluteUri; state_dir=$state; credential_file=$enroll; ca_file=$ca }
[IO.File]::WriteAllText($config, ($values | ConvertTo-Json), [Text.UTF8Encoding]::new($false))
& sc.exe failure CareLabConnect reset= 86400 actions= restart/5000/restart/10000/restart/30000 | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Service recovery could not be set' }
Start-Service CareLabConnect
