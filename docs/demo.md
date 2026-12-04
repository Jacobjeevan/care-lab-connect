# Synthetic reference laboratory

From the repository root, run `make verify` for a clean installation followed by the test suite, the instrument exchanges and the browser journey. Run `make demo` after setup to start the stack, prepare a synthetic facility, execute the acceptance scenarios and verify the same facility in the running CARE interface. The setup downloads pinned CARE sources outside this repository.

The isolated demo binds CARE and its dependencies on loopback. Only generated subjects, operator accounts and catalogues belong in this database. `make seed` creates an ordinary facility administrator, a patient and encounter, then places three active orders and collects their tubes through CARE’s activity application and specimen APIs. The private `.demo/operator.json` file contains the synthetic login and facility ID. Subsequent full acceptance runs create a fresh reference site if the current site already has instruments.

## Operator journey

1. Sign in to the CARE frontend as the seeded facility operator and select that facility.
2. Open **Lab Connect** in the facility navigation. The CBC worklist shows transmitted, accepted, completed and reconciliation states. The chemistry bench receives results over a serial pseudoterminal.
3. Open a linked diagnostic report. The push and chemistry orders have preliminary observations. The acceptance run deliberately signs the scan order through an authorized CARE API call and submits a proposed correction.
4. Review the correction case or a delivery exception from the operator interface. The agent never signs reports.

## Live scans and dispatch

To keep the analyzer and agent running for additional synthetic experiments, start the demo services, source the checkout’s environment and launch the console. Each command creates a fresh CARE order and collected specimen in the same session.

```bash
make start build-agent
source deploy/env.sh
python -m tests.acceptance.run --interactive
```

Enter `scan` to scan a tube on the reference CBC, `push` to dispatch an eligible order, or `chemistry` to run the results-only reference instrument. The console shows the resulting CARE report ID. `quit` closes the isolated sockets and the edge process.

## Evidence and replay

`evidence/acceptance.json` contains the pass/fail state of each live scenario, wall-clock measurements and a short timestamped transcript. Replay that recording with the standard Python library.

```bash
python3 -m tests.acceptance.playback
```

The query workload uses 16 serially executed scans of the same three-assay tube over MLLP, a loopback TLS gateway connection and the live CARE API. The profile deadline is five seconds per query. The recovery workload cuts the gateway connection, accepts eight control messages, kills the agent process and restarts it offline. Timing starts when connectivity returns and ends after CARE’s worker has classified all eight receipts. The harness asserts that patient observations are unchanged. After recovery, it places a new chemistry order and sends another multi-frame result on the same PTY held open throughout the crash. The new run must appear as two correctly matched preliminary CARE observations.

The serial endpoint is a real OS PTY configured in raw mode. The analyzer simulator writes frames and waits for positive frame ACKs. The CBC uses separate loopback TCP sockets for inbound messages and CARE-initiated pushes. A throwaway TLS relay can pause a pre-send authorization or deny upstream connectivity. It forwards the real CARE responses. For the in-flight test the reference analyzer holds its native application ACK until a real CARE order amendment is committed.

The demo’s FHIR terminology service checks a finite set of declared codes and explicit ValueSet compositions. Unknown codes fail membership validation. The service is local to the synthetic deployment. A commissioned facility uses its own terminology service.

`make stop` stops demo processes and retains data. `make teardown` removes the project’s isolated demo data and credentials.
