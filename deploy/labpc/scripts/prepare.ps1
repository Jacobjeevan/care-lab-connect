# Step 1 of 2: install what the lab PC needs, then reboot.
$ErrorActionPreference = 'Stop'

$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) {
    Start-Process powershell.exe -Verb RunAs -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "`"$PSCommandPath`"")
    exit
}

function Done([string]$Message) {
    Write-Host ''
    Write-Host $Message
    Read-Host 'Press Enter to close'
    exit
}

try {
    Get-ChildItem -Recurse (Split-Path -Parent (Split-Path -Parent $PSCommandPath)) | Unblock-File
    if (-not (Get-Command winget.exe -ErrorAction SilentlyContinue)) {
        throw 'winget is missing. Install "App Installer" from the Microsoft Store, then run 1-prepare again.'
    }

    # Hyper-V hosts report firmware virtualization off while their own hypervisor runs.
    $cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
    if (-not $cpu.VirtualizationFirmwareEnabled -and -not (Get-CimInstance Win32_ComputerSystem).HypervisorPresent) {
        throw 'Virtualization is off. Restart into the BIOS/UEFI, enable Intel VT-x or AMD SVM (often under CPU or Advanced settings), then run 1-prepare again.'
    }

    Write-Host '== WSL (Linux layer for Docker)'
    # Not "wsl --status": a fresh Windows ships a wsl.exe stub that exits 0 and only says "run wsl.exe --install".
    $vmp = (Get-WindowsOptionalFeature -Online -FeatureName VirtualMachinePlatform).State -eq 'Enabled'
    $wslApp = Get-AppxPackage -AllUsers -Name MicrosoftCorporationII.WindowsSubsystemForLinux
    if (-not ($vmp -and $wslApp)) {
        & wsl.exe --install --no-distribution
        if ($LASTEXITCODE -ne 0) { throw 'WSL install failed. Check that virtualization is enabled in the BIOS.' }
    } else {
        & wsl.exe --update
        if ($LASTEXITCODE -ne 0) { Write-Host 'WSL update failed; carrying on with the installed version.' }
    }

    # Present = already installed by any route (winget does not see manual installs).
    $packages = @(
        @{ Id = 'Docker.DockerDesktop'; Name = 'Docker Desktop'; Present = { Test-Path "$env:ProgramFiles\Docker\Docker\Docker Desktop.exe" } },
        @{ Id = 'CaddyServer.Caddy';    Name = 'Caddy (local HTTPS)'; Present = { Get-Command caddy.exe -ErrorAction SilentlyContinue } },
        @{ Id = 'Python.Python.3.13';   Name = 'Python 3.13'; Present = { Get-Command py.exe -ErrorAction SilentlyContinue } }
    )
    foreach ($p in $packages) {
        Write-Host "== $($p.Name)"
        if (& $p.Present) { Write-Host 'Already installed.'; continue }
        if ($p.Id -eq 'Docker.DockerDesktop') {
            # Not silent: Docker's installer is large and a silent install looks frozen for 10+ minutes.
            Write-Host 'Downloading Docker Desktop (several hundred MB). Its installer window opens when the download ends; keep "Use WSL 2" ticked.'
            Write-Host 'When it shows "Close and restart", close that window with the X instead. This script restarts the PC at the end.'
            & winget.exe install --id $p.Id -e --interactive --accept-source-agreements --accept-package-agreements
        } else {
            & winget.exe install --id $p.Id -e --silent --accept-source-agreements --accept-package-agreements
        }
        if ($LASTEXITCODE -ne 0) { throw "Installing $($p.Name) failed. Install it by hand, then run 1-prepare again." }
        $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
    }

    Write-Host ''
    Write-Host 'Done. Restart the PC, sign in and open Docker Desktop once.'
    Write-Host 'Click Skip on its sign-in screen (and accept its terms if shown), then run 2-setup.'
    if ((Read-Host 'Restart now? (y/n)') -eq 'y') { Restart-Computer -Force }
    Done 'Restart the PC before running 2-setup.'
} catch {
    Done "FAILED: $($_.Exception.Message)"
}
