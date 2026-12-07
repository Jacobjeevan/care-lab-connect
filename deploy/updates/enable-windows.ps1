#Requires -RunAsAdministrator
[CmdletBinding()]
param(
    [string]$TokenFile,
    [string]$PythonExe,
    [switch]$Disable
)
$ErrorActionPreference = 'Stop'
$taskName = 'CARE Lab Connect Gateway Update'
$admin = [Security.Principal.SecurityIdentifier]::new('S-1-5-32-544')
$system = [Security.Principal.SecurityIdentifier]::new('S-1-5-18')
$current = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
$private = Join-Path $env:ProgramData 'CARE Lab Connect Updates'

function Protect-Directory([string]$Path) {
    $security = [Security.AccessControl.DirectorySecurity]::new()
    $security.SetOwner($admin)
    $security.SetAccessRuleProtection($true, $false)
    foreach ($sid in @($admin, $system)) {
        $rule = [Security.AccessControl.FileSystemAccessRule]::new(
            $sid, 'FullControl', 'ContainerInherit,ObjectInherit', 'None', 'Allow')
        $security.AddAccessRule($rule)
    }
    $dir = [IO.DirectoryInfo]::new($Path)
    if (-not $dir.Exists) {
        if ($PSVersionTable.PSEdition -eq 'Core') {
            [IO.FileSystemAclExtensions]::Create($dir, $security)
        } else {
            $dir.Create($security)
        }
    }
    # Exists cached a failed lookup before creation. Read the actual attributes
    # before testing reparse points, since all bits are set on a missing entry.
    $dir.Refresh()
    if (-not $dir.Exists -or ($dir.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'The update directory must be a local directory without redirection.'
    }
    $old = Get-Acl -LiteralPath $Path
    if ($old.GetOwner([Security.Principal.SecurityIdentifier]).Value -notin @($admin.Value, $system.Value, $current)) {
        throw 'Update storage must be owned by an administrator or SYSTEM.'
    }
    Set-Acl -LiteralPath $Path -AclObject $security
}

function Assert-PrivateToken([string]$Path) {
    $item = Get-Item -LiteralPath $Path
    if ($item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'Use a private regular token file.'
    }
    $acl = Get-Acl -LiteralPath $item.FullName
    $allowed = @($admin.Value, $system.Value, $current)
    if ($acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -notin $allowed) {
        throw 'Restrict ownership of the token file to its administrator.'
    }
    foreach ($rule in $acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier])) {
        if ($rule.AccessControlType -eq 'Allow' -and $rule.IdentityReference.Value -notin $allowed) {
            throw 'Restrict token file access to its administrator and SYSTEM before enabling updates.'
        }
    }
}

Protect-Directory $private
# Serialize changes to the scheduled task and publication of its private bootstrap.
$lock = [IO.File]::Open((Join-Path $private '.schedule.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
try {
    if ($Disable) {
        $task = Get-ScheduledTask -TaskName $taskName -TaskPath '\' -ErrorAction SilentlyContinue
        if ($task) { $task | Disable-ScheduledTask | Out-Null }
        Write-Output 'Daily gateway updates disabled. Installed configuration and state are retained.'
        exit 0
    }
    if ($TokenFile) { Assert-PrivateToken $TokenFile }
    if (-not $PythonExe) {
        # Locate the normal system installation without depending on a per-user PATH in the job.
        $candidate = Get-Command python.exe -CommandType Application -ErrorAction SilentlyContinue |
            Select-Object -First 1
        if ($candidate) { $PythonExe = $candidate.Source }
    }
    if (-not $PythonExe) { throw 'Install machine-wide Python 3 and specify -PythonExe.' }
    $python = (Get-Item -LiteralPath $PythonExe).FullName
    $programRoots = @($env:ProgramFiles, ${env:ProgramFiles(x86)}) | Where-Object { $_ }
    $trusted = $programRoots | Where-Object {
        $python.StartsWith(($_.TrimEnd('\') + '\'), [StringComparison]::OrdinalIgnoreCase)
    }
    if (-not $trusted) {
        throw 'Choose a machine-wide Python 3 installation under Program Files using -PythonExe.'
    }
    $runtimeInfo = & $python -I -S -c 'import json,sys; print(json.dumps([sys.executable,sys.base_prefix,list(sys.version_info[:2])]))'
    if ($LASTEXITCODE -ne 0) { throw 'Could not inspect the system Python interpreter.' }
    $runtime = $runtimeInfo | ConvertFrom-Json
    if ([version]("$($runtime[2][0]).$($runtime[2][1])") -lt [version]'3.11') {
        throw 'Install machine-wide Python 3.11 or later before enabling updates.'
    }
    $python = (Get-Item -LiteralPath ([string]$runtime[0])).FullName
    foreach ($location in @($python, [string]$runtime[1])) {
        if (-not ($programRoots | Where-Object {
            $location.StartsWith(($_.TrimEnd('\') + '\'), [StringComparison]::OrdinalIgnoreCase)
        })) { throw 'Both the Python executable and its standard library must be installed under Program Files.' }
    }
    $state = Join-Path $private 'state'
    Protect-Directory $state
    $setup = Join-Path $PSScriptRoot 'setup_schedule.py'
    $options = @('-E','-s','-B',$setup,'gateway','--private',$private,'--state',$state)
    if ($TokenFile) { $options += @('--token-file', (Get-Item -LiteralPath $TokenFile).FullName) }
    $result = & $python @options
    if ($LASTEXITCODE -ne 0) { throw 'Gateway update setup failed before the scheduled task was configured.' }
    $runner = [string]$result
    if (-not (Test-Path -LiteralPath $runner -PathType Leaf)) { throw 'The installed update runner is unavailable.' }
    $config = Join-Path $private 'gateway.json'
    $action = New-ScheduledTaskAction -Execute $python -Argument ('-E -s -B "{0}" --config "{1}"' -f $runner, $config)
    $trigger = New-ScheduledTaskTrigger -Daily -At '03:15' -RandomDelay (New-TimeSpan -Minutes 30)
    $principal = New-ScheduledTaskPrincipal -UserId 'S-1-5-18' -LogonType ServiceAccount -RunLevel Highest
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 2)
    Register-ScheduledTask -TaskName $taskName -TaskPath '\' -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
    Write-Output 'Daily gateway updates enabled. Use Get-ScheduledTask -TaskName "CARE Lab Connect Gateway Update" to inspect it.'
} finally {
    $lock.Dispose()
}
