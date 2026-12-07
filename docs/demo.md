# Synthetic reference laboratory

Run `make demo` from the repository root to start an independent Lab Connect console and a stock CARE site with synthetic data. Run `make verify` to include software tests. Django serves the Lab Connect console from its Python package. These commands also build the pinned, unmodified CARE website for the separate synthetic clinical system. To connect the service to an existing site, use the [standalone deployment guide](standalone.md).

## Follow a tube

1. Open Lab Connect at `http://127.0.0.1:3000` and sign in with the local synthetic operator from `.standalone-demo/operator.json`.
2. Open the worklist. Select a CBC assignment to see its delivery state and the instrument response. The chemistry profile accepts inbound results through serial. The sample screen shows the tube, approved assay mappings and original instrument evidence.
3. Follow a preliminary report link into CARE at `http://localhost:3001`. Sign in with the synthetic clinical account in `.standalone-demo/care-actor.json`. CARE displays the report and controls its clinical release.
4. Return to Lab Connect to review the correction proposed against the finalized scan report. The synthetic acceptance run uses a human reviewer account to sign that report before proposing an analyzer correction.

The automated demo closes the instrument connections when its checks finish. Its worklist, receipts and clinical reports stay available.

## Run a fresh sample

Run `make interactive`. The bench commissions three simulated machines and assigns each a distinct CARE activity. At the `lab>` prompt, each routine command places an ordinary service request in stock CARE, records collection and reads the resulting preliminary report back from CARE.

| Command | What happens at the bench |
| --- | --- |
| `scan` | The query-mode CBC analyzer scans the tube, receives its eligible assay codes and returns WBC, haemoglobin and platelet results over MLLP. |
| `push` | CARE receives an order for the other CBC activity. The worker discovers it and the gateway delivers it to the push-mode analyzer. The simulator acknowledges delivery and returns three readings on that machine's own connection. |
| `chemistry` | The results-only chemistry analyzer sends serum glucose and creatinine over its serial connection. Lab Connect matches the accession and posts the two readings. |
| `label`, then `scan LABEL` | Print a fresh query-mode tube accession and scan that exact barcode later. |
| `quit` | Close the simulated instruments and gateway. |

After commissioning, these commands run without a Lab Connect operator session request. The interactive evidence records the native assay codes or serial acknowledgements, the report status and the number of operator API requests. [Interactive run](../evidence/standalone-interactive.json) · [Configure a machine once](configure-once.md)

`make stop` stops the services and preserves local data. `make teardown` removes this checkout’s synthetic volumes and generated credentials. The demo uses different PostgreSQL instances and accounts for the two applications. The gateway uses verified TLS over loopback. Its chemistry driver exchanges real frames with an OS pseudoterminal.

[Django console walkthrough (35 seconds)](../evidence/django-console-walkthrough.mp4) · [Live acceptance events](../evidence/standalone-acceptance.json) · [Verification](verification.md)
