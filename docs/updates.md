# Automatic patch updates

Enable updates once on each production host. The scheduler checks the official GitHub Releases feed daily and selects the newest stable patch in the **installed** major/minor line. A site running `0.4.0` can take `0.4.1` or a later `0.4.x`. Moving to `0.5.x` is a planned upgrade. The Django web service and worker update together. Each enrolled gateway updates independently. [Lab Connect releases](https://github.com/ohcnetwork/care-lab-connect/releases) · [How maintainers publish a patch](updates-publishing.md)

## One-time setup

Use the release’s `deploy/updates/` directory from a trusted source checkout or source archive. Gateway installer ZIPs also include an `updates/` directory. For an existing **0.4.0** site, take these helpers from the release that introduced them, **0.4.1**, or a later stable release on the same line. Use the scheduling helper on the existing installation. The gateway keeps its enrolment, configuration and local spool.

For a private repository, create a fine-grained GitHub token restricted to **ohcnetwork/care-lab-connect** with **Contents: Read-only**. Save only the token in a local administrator-private file, mode `0600` on Linux or a Windows ACL restricted to the installing administrator, local Administrators and SYSTEM. The installer copies it into the updater’s private configuration directory. Omit the token option for a public feed. To renew a token, run the same enable command with its replacement file. [GitHub fine-grained tokens](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens#creating-a-fine-grained-personal-access-token)

On Windows, run the following in elevated PowerShell to give local Administrators ownership of the token file and restrict access to SYSTEM and local Administrators before passing it to the setup command. Substitute your token file path.

```powershell
$tokenPath = 'C:\LabConnect-private\github-read.token'
$acl = Get-Acl -LiteralPath $tokenPath
$acl.SetSecurityDescriptorSddlForm('O:BAG:BAD:P(A;;FA;;;SY)(A;;FA;;;BA)')
Set-Acl -LiteralPath $tokenPath -AclObject $acl
```

### Django server on Linux amd64

Use the existing Docker Compose project with one running `web`, `worker` and `db`. Supply its production Compose file, private environment file and the project name it already uses. Keep both paths under the control of root or a local Docker administrator, with the environment file mode `0600`. Use the original Compose file path and project name. The updater supports a single Compose file. The host needs systemd, Docker Compose and Python 3.11 or later at `/usr/bin/python3`.

For a stock 0.4.0 Compose file, change the shared `x-runtime.image` line in place to the following. This makes the image selectable for `web`, `worker` and `migrate` while preserving the running deployment’s default tag, project identity, settings and volumes. The newer production template already accepts this variable. [Production Compose template](../deploy/standalone/compose.yaml)

```yaml
  image: ${LABCONNECT_SERVER_IMAGE:-care-labconnect-server:0.4.0}
```

From the release source directory, substitute your existing paths and project name. If the project always uses its default Compose name, omit `--project-name`.

```sh
sudo ./deploy/updates/enable-linux.sh server \
  --compose-file /opt/lab-connect/deploy/standalone/compose.yaml \
  --env-file /etc/care-labconnect/server.env \
  --project-name labconnect \
  --token-file /root/labconnect-github.token
```

### Gateway on Linux or Windows amd64

For a gateway installed with the native service installer, run one command from the extracted gateway ZIP. Linux uses systemd and `/usr/bin/python3` version 3.11 or later.

```sh
sudo ./updates/enable-linux.sh gateway --token-file /root/labconnect-github.token
```

On Windows, use elevated PowerShell and a machine-wide Python 3.11 or later installation under Program Files accessible to SYSTEM. Substitute the installed interpreter path. The helper registers **CARE Lab Connect Gateway Update** in Task Scheduler. Both schedulers run daily between 03:15 and 03:45 local time and catch up after downtime.

```powershell
.\updates\enable-windows.ps1 -PythonExe 'C:\Program Files\Python313\python.exe' -TokenFile 'C:\LabConnect-private\github-read.token'
```

## Check status, run now or disable

On Linux the unit suffix is `server` or `gateway`. To see the next check, run one immediately, or inspect its result, use the matching pair of systemd units.

```sh
systemctl list-timers --all care-labconnect-update-server.timer
sudo systemctl start care-labconnect-update-server.service
sudo journalctl -u care-labconnect-update-server.service -n 20 --no-pager
```

On a Linux gateway substitute `gateway` for `server` and use `./updates/enable-linux.sh` from the ZIP. On Windows use the following commands individually.

```powershell
Get-ScheduledTaskInfo -TaskName 'CARE Lab Connect Gateway Update'
Start-ScheduledTask -TaskName 'CARE Lab Connect Gateway Update'
```

The Windows task runs in the background. Read `LastTaskResult` after it finishes. A value of zero means the check completed successfully.

To **disable** future checks, run `sudo ./deploy/updates/enable-linux.sh server --disable`, `sudo ./updates/enable-linux.sh gateway --disable`, or `.\updates\enable-windows.ps1 -Disable` for the corresponding host. This retains configuration and history. An update already in progress can finish.

For a **read-only version check**, run the release helper with `--check`. It prints the installed version and any available patch. From a server checkout, use `sudo /usr/bin/python3 deploy/updates/update.py --config /etc/care-labconnect/updates/server.json --check`. On a Linux gateway use the ZIP’s `updates/update.py` and `/etc/care-labconnect/updates/gateway.json`. On Windows, use the same Python path supplied during setup.

```powershell
& 'C:\Program Files\Python313\python.exe' .\updates\update.py --config "$env:ProgramData\CARE Lab Connect Updates\gateway.json" --check
```

A successful scheduled run can mean the installed version is already current. For the **last recorded installation**, read `last-success.json` under `/var/lib/care-labconnect-updates/server/` or `/var/lib/care-labconnect-updates/gateway/` on Linux, or `%ProgramData%\CARE Lab Connect Updates\state\gateway\` on Windows. It records the previous and installed versions, UTC time and SHA-256 of the downloaded release asset. Use the live version check if an interruption prevented the receipt from being written.

## What happens during an update

The updater reads the installed Python package version inside the running server deployment or runs the installed gateway executable’s `version` command. It recognizes the official 0.4.0 gateway binaries by their exact platform-specific hashes, even though those binaries print `1.0.0 contract 1`. A development or unrecognized binary needs a known released executable before scheduling. The updater verifies the selected asset’s size and GitHub-provided SHA-256 before changing a running service. A missing asset, failed download or SHA-256 mismatch leaves the installation running. [Release lookup and verification](../deploy/updates/release_feed.py)

- **Server.** The updater loads the verified image and runs the candidate’s `migrate --check` against the current database. A pending migration or failed check leaves the existing services running. Schedule a maintenance window and a verified database backup for a migration-bearing release. Run its migrations with the reviewed image before starting web and worker on that image. During a compatible patch the updater stops web and worker briefly, records the image selector in the existing private environment file, starts both services, verifies their running image IDs and checks the web health endpoint. A failed restart triggers restoration of the previous image. Automatic rollback restores the application image only. A database migration done during a manual upgrade needs its own rollback or restore plan. [Server update procedure](../deploy/updates/server.py) · [Database backup and recovery](standalone-recovery.md)
- **Gateway.** The updater works on the installed service executable. It defers if the service is stopped or disabled. It keeps a backup, stops the service, swaps the executable and checks that the restarted process stays running. A startup failure triggers restoration of the previous binary. The gateway’s spool, keys, CA and device bindings stay in place. [Gateway update procedure](../deploy/updates/gateway.py)
- **Interrupted run.** A per-component lock prevents two update runs from acting together. The next apply run recovers a recorded interrupted transaction before checking GitHub. If the recorded rollback image or binary is unavailable, keep the updater state and resolve the reported error before retrying.
