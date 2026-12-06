# Standalone recovery evidence

The standalone acceptance run includes an application database restore and a check of normal service logs after native results have reached stock CARE. To repeat those checks against the running synthetic installation, use its environment from the repository root.

```bash
source deploy/standalone/demo-env.sh
app_env
python scripts/standalone_restore_check.py
python scripts/standalone_log_check.py
```

**Database restore.** The drill exports a PostgreSQL snapshot, dumps the independent Lab Connect database into a private temporary archive, and restores it into a newly named database on the local demo PostgreSQL server. It compares row counts and row hashes for every private table at the same snapshot, recomputes the SHA-256 of every receipt's native bytes, and follows posted analytes back to their source receipts, mapping versions and assignment revisions. For each external link, a read-only stock CARE request verifies the report, service request, observation and definition under the configured patient and facility. The drill removes the temporary archive and restored database and reports aggregate counts. [Restore evidence](../evidence/standalone-restore-check.json)

**Normal logs.** The check scans the retained console, worker, gateway and demo proxy logs against the synthetic patient's identifiers, seeded and observed accessions, native and base64 wire examples, configured secrets, live session and gateway credential markers, bearer headers and JWT patterns. Its output gives the number of matches per service. A named service with a match needs private investigation. The evidence contains no matching line or clinical identifier. The checker covers these known fixtures and patterns in this run. [Log evidence](../evidence/standalone-log-check.json)

For an operational backup, protect the private Lab Connect database archive, deployment secrets and gateway spool under the facility's retention and encryption policy. CARE maintains its own clinical backup. During recovery, restore Lab Connect separately and compare its recovery point with the current CARE records, the gateway queue and the instrument's accepted work before resuming transmission.
