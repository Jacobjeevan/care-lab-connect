# Synthetic reference laboratory

Run `make demo` from the repository root to start an independent Lab Connect console and a stock CARE site with synthetic data. Run `make verify` to include software tests. These commands build the pinned CARE source as the synthetic clinical system. To connect the service to an existing site, use the [standalone deployment guide](standalone.md).

## Follow a tube

1. Open Lab Connect at `http://127.0.0.1:3000` and sign in with the local synthetic operator from `.standalone-demo/operator.json`.
2. Open the worklist. Select a CBC assignment to see its delivery state and the instrument response. The chemistry profile accepts inbound results through serial. The sample screen shows the tube, approved assay mappings and original instrument evidence.
3. Follow a preliminary report link into CARE at `http://localhost:3001`. Sign in with the synthetic clinical account in `.standalone-demo/care-actor.json`. CARE displays the report and controls its clinical release.
4. Return to Lab Connect to review the correction proposed against the finalized scan report. The synthetic acceptance run uses a human reviewer account to sign that report before proposing an analyzer correction.

The automated demo closes the instrument connections when its checks finish. Its worklist, receipts and clinical reports stay available.

## Run a fresh sample

Run `make interactive`. Use `scan` for a fresh CBC barcode query, `push` for an explicit order and `chemistry` for a serial result. Each command creates a synthetic order, collects its specimen and shows the values read back from its preliminary CARE report. Use `label` to obtain a fresh barcode, then enter `scan LABEL` with that barcode. Type `quit` to close the simulated instruments and edge process.

`make stop` stops the services and preserves local data. `make teardown` removes this checkout’s synthetic volumes and generated credentials. The demo uses different PostgreSQL instances and accounts for the two applications. The gateway uses verified TLS over loopback. Its chemistry driver exchanges real frames with an OS pseudoterminal.

[Walkthrough video](../evidence/standalone-walkthrough.mp4) · [Live acceptance events](../evidence/standalone-acceptance.json) · [Verification](verification.md)
