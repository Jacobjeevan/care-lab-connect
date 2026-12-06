# Operating Lab Connect

## Facility onboarding

Identify the exact firmware and host interface option. Register a gateway in the facility and transfer its single-use enrollment credential to the local service using the OS-restricted configuration directory. Use TLS for the outward connection to Lab Connect, an isolated instrument network and one explicit local identity per connection. Scope the gateway to one tenant and facility. A separate tenant uses its own gateway identity, settings, credentials and local spool. Restrict instrument-port access at the host firewall.

Commission each direction against the approved profile revision. Verify the CARE label with the instrument, compare the offered assays to the authoritative request and compare returned source codes to the instrument printout. Have a laboratory approver check both mappings, specimen, method, reporting unit and code system. Simulated evidence applies to the synthetic devices. Record exact-model evidence on the [bench sign-off form](bench-signoff.md) before local clinical use.

## During outages

Keep the edge service and protected spool running when the WAN fails. Verify the local custody indication before removing instrument-side records. Resume manual entry with the facility downtime procedure. Resolve uncertain sends against the instrument worklist or printout before authorizing a new run. An ACK of transport custody is insufficient evidence that an instrument accepted an assay or that CARE posted a result.

Pause the affected source during investigation. Use the receipt, source message, original run, assignment revision, mapping, preliminary observation and operator decision to trace each sample. Limit access to raw frames to designated diagnostic staff. Restrict service and database logs to administrators. Keep payloads and credentials out of tickets. Restrict the gateway directory to the service account and use encrypted volumes (LUKS or BitLocker) for both data and backups.

## Backup and restore

Back up the Lab Connect PostgreSQL database with transaction-consistent `pg_dump -Fc` and the site's normal base backup/WAL policy. Include the complete local ledger, mappings, operators, raw receipts and CARE external UUIDs. Protect the CARE service credential and Django secret separately. Back up CARE through the site’s existing process. The independent deployment can dump its own database with `docker compose --env-file "$LABCONNECT_ENV_FILE" -f deploy/standalone/compose.yaml exec -T db pg_dump -U labconnect -Fc labconnect > /protected/path/labconnect.dump`. Store the archive on an encrypted destination and restrict its permissions before writing it.

Quiesce the instrument or use the documented instrument-side buffering procedure. Stop the native edge service, wait for exit and copy the whole protected state directory, including its bbolt database, connection configuration, credential and CA files. Restore into an empty, access-controlled directory with matching profile and agent versions. Retain the original backup. Never run two restored copies of one gateway identity concurrently.

Restore Lab Connect into a new, empty database with `pg_restore --exit-on-error --single-transaction`. Validate migrations and facility bindings before switching endpoints. Reconcile the database restore point against instrument custody and the local queue. A server restore may predate an acknowledged receipt, approval or cancellation. Hold outbound orders until a lab lead has checked that interval. Treat possible prior sends as uncertain. An old local spool backup alone cannot recover events acknowledged after the backup. Compare against analyzer printouts or export records.

## Upgrade, rollback and retention

Pause dispatch and retain all undelivered work. Back up Lab Connect and each gateway before applying a local migration. Verify the CARE backup with its administrators. Test upgrades and restores on an isolated copy, including old receipts and all bound profile revisions. Deploy the compatible server before the edge. Pin the contract and profile revisions independently. Qualify a new profile with synthetic tubes before activation.

Roll back binaries against their compatible schema, or restore the matching database backup to a new instance and reconcile intervening work before returning service. Rolling back a database containing clinical decisions requires the lab's amendment and downtime procedure. Preserve audit records and the original proposed values.

The reference installation retains receipts, parsed data, attempts and audit evidence. Allocate disk capacity and monitor free space. Apply the facility retention policy only after successful delivery, closure of any exception, and verification of the backup. Preserve unresolved receipts, incomplete frame histories, uncertain transmissions, superseded mapping revisions used by clinical records and all active legal holds. Rotate gateway credentials after restoring older credential material.
