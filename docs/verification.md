# Standalone software verification

The synthetic lab runs the production Lab Connect application and worker in their own Python environment and PostgreSQL instance. A second PostgreSQL instance backs the pinned, unmodified CARE server. The CARE site uses its ordinary JWT authentication with a non-administrator service account. The independent Go gateway connects outward over TLS and communicates with two independently implemented simulated analyzers.

| Component | Version or revision |
| --- | --- |
| Stock CARE backend | `cdc603dd0fef1d3e8977fcad92c8e888fe20c1f0` |
| Stock CARE frontend | `ce84840af1d125808d0f202285c530648d00da0b` |
| Care UI registry | `f06d245b42dd5c58839dfeb0f2def2e7e40715a0` |
| Application | Lab Connect 0.2.0, Python 3.13.5, Django 6.0, Django REST Framework 3.16.1 |
| Gateway and frontend build | Go 1.25.5, Node 24.22.3, npm 11.19.1, Chromium 156.0.8078.79 |
| Infrastructure | Debian 13 x86-64, Docker 29.9.2, Compose 2.40.3, PostgreSQL 17.12, Redis 8.12.0 for the stock CARE fixture |

## Reproduce

On the Linux demo host run `make teardown` and `make verify` from the checkout root. The teardown operates on this checkout's synthetic resources. The clean qualification also created fresh Python environments for both applications. Dependency download caches and pinned source checkouts were reused. The root Makefile runs the standalone deployment. [Run record](../evidence/standalone-clean.json) · [Version pins](../deploy/versions.env) · [Python dependency hashes](../deploy/standalone/requirements.lock)

The verifier covers formatting, types, database migrations and drift, 39 HTTP operations on 38 registered paths, 19 Django tests for the independent application, ten independent protocol tests, 12 native Go tests with the race detector and two frontend unit tests. It also builds the console and Python wheel and validates redistributed licenses. It checks that the service runtime has no CARE package and cannot load the embedded plugin. [Commands and results](../evidence/standalone-checks.json)

For the production stack, `python3 scripts/standalone_container.py` builds the image, starts an isolated Compose project, runs migrations and provisions a local operator. It checks the compiled console, restricted container user, read-only app filesystem and secure cookies and repeats the session check after restarting the web and worker. Set `LABCONNECT_BUILD_CA` to a trusted PEM bundle when the build host uses a private registry proxy. A separate isolated wheel installation passed its Django system check, loaded its profile and migrations, resolved the gateway route and served the compiled login page. [Wheel installation evidence](../evidence/standalone-wheel.json)

The production packaging test exercises local service operation. The clinical HTTP tests run separately against the real stock fixture. [Container evidence](../evidence/standalone-containers.json) · [Dockerfile](../deploy/standalone/Dockerfile)

The unmodified upstream suites also passed 71 CARE specimen, service-request and diagnostic-report API tests and all 42 CARE frontend unit tests. The Care UI registry verification compared the pinned component sources with the project copies. [Upstream test record](../evidence/standalone-upstream.json)

The final teardown and full verification completed in 454.49 seconds. All 17 software gates and 12 live scenarios passed, followed by seven browser checks, independent onboarding of a second facility, backup restoration and the log audit. Both database clusters and both Python environments were newly created. Two earlier attempts are retained in the run record. The final execution used a stable runner and asserted CARE’s HTTP 204 cancellation response.

The backup drill compared all 27 private tables, verified the original byte hashes of 26 receipts and resolved 15 observation links across seven stock CARE reports. The log audit found zero matches for the synthetic identifiers and credential patterns it checked across the console, worker, gateway and forwarding proxy. [Restore](../evidence/standalone-restore-check.json) · [Log audit](../evidence/standalone-log-check.json)

## Clinical API behavior

A stock CARE probe confirmed that a facility-scoped JWT can retrieve the exact tube, resolve its panel and write a preliminary report. Unfiltered order enumeration was refused. In an intentionally invalid two-observation request, CARE returned HTTP 404 but persisted the first observation. Sending the same definition again added another observation. Updating by observation UUID retained its identity. Lab Connect therefore records each outgoing write separately and reconciles its exact readback before retry decisions. [Recorded status codes and counts](../evidence/standalone-stock-api.json) · [Stock API routes](clinical-integration.md)

## End-to-end qualification

All clinical actions use synthetic data. The stock clinical readback compares the order, patient, definitions, units, quantities, service-account author and report state against the instrument workflow. [Live scenario results](../evidence/standalone-acceptance.json)

| Scenario | Status | Qualification boundary |
| --- | --- | --- |
| Deployment isolation | Pass | Stock CARE returns 404 for the bridge route. The app runtime lacks the CARE ORM. Its database role cannot connect to the stock database. The scoped service account can list its orders |
| Commissioning | Pass | Single-use gateway enrolment, verified TLS configuration and two direction-specific commissioning specimens. Eight local mappings were approved |
| CBC scan and late results | Pass | A real MLLP query returns exactly WBC, HGB and PLT. Partial and late analytes reach one preliminary stock report. Short, foreign or inappropriate labels withhold work |
| Explicit push | Pass | Operator dispatch, native application ACK and three correctly linked observations in CARE |
| Lost native ACK | Pass | An uncertain send remains held across gateway restart. Rerun before reconciliation returns HTTP 409. An operator decision permits a distinct run and delivery identity |
| Serial chemistry | Pass | A two-frame serial result creates two observations from the results-only profile |
| Lost clinical write response | Pass | Committed observations are recovered through API readback. When the outcome cannot be established the item requires review and replay creates no new observation |
| Clinical signature | Pass | A correction proposed after the reviewer signs the report preserves the three signed values |
| Authority and manual entry | Pass | Current CARE order state is rechecked at dispatch and reconciliation. The suite exercises an order change during delivery, a conflicting manual result and ambiguous report creation |
| Offline recovery | Pass | Offline scans withhold work. Eight native control receipts survive process termination, and a new serial result succeeds after restart on the same open PTY |

The browser journey uses both applications. A local technician approves a short barcode, looks up its canonical tube and follows the instrument result into the stock CARE report as a separate clinical reviewer. Logout closes the protected console across two tabs. The second-site exercise provisions another facility, service identity, local database, worker, operator and gateway. Its facility-specific mappings produce its own three-assay CARE report. [Operator events](../evidence/standalone-operator.json) · [Walkthrough](../evidence/standalone-walkthrough.mp4) · [Second site](../evidence/standalone-second-site.json)

In a subsequent technician console session, `scan`, `push` and `chemistry` produced three new preliminary reports. Both CBC reports contained WBC, HGB and PLT. The serial report contained glucose and creatinine after two frame acknowledgements. [Interactive results](../evidence/standalone-interactive.json)

## Measured workload

Five sequential native scans traversed MLLP, the Go gateway, TLS, Lab Connect and the stock CARE API on the loopback lab host. Median response time was **331.70 ms**. The slowest scan was **731.61 ms**, within the profile’s 5,000 ms deadline. After an offline gateway restart, its eight queued control receipts returned to Lab Connect in **4.222 s** (1.89 receipts/s). The gateway then accepted two frames on the same serial pseudoterminal and the worker posted two chemistry observations. These measurements describe this simulated workload. [Measurements](../evidence/standalone-acceptance.json)

## Model qualification

| Exact reference model and firmware | Capability | Software qualification | Physical qualification |
| --- | --- | --- | --- |
| OHC Reference CBC sim-1.0 | HL7 2.5.1 subset, MLLP/TCP barcode query and exact worklist | Native gateway and TCP simulator | Pending |
| OHC Reference CBC sim-1.0 | Explicit order delivery and application ACK | Native gateway and TCP simulator | Pending |
| OHC Reference CBC sim-1.0 | Inbound results, partial results and retried messages | Native gateway and TCP simulator | Pending |
| OHC Reference Chemistry sim-1.0 | ASTM-style inbound results over 9600 8N1 serial | Native gateway with a retained Linux pseudoterminal | Pending |
| OHC Reference Chemistry sim-1.0 | Barcode lookup or native push | Unsupported by the profile | Outside profile scope |

Qualification covers synthetic reference dialects. A laboratory needs exact model, firmware, host mode, barcode limits, timeout/ACK and physical serial or Ethernet verification before clinical activation. [Sign-off form](bench-signoff.md) · [Profiles and vectors](profiles.md)

Native installer archives target Linux and Windows amd64. The Linux binary participated in the clinical tests. On the release implementation commit `6707d48`, GitHub passed the native build, tests and service lifecycle checks on Ubuntu 24.04 (systemd) and Windows Server 2025 (Service Control Manager). The independent Ubuntu packaging job also built and restarted the shipped production stack successfully. [Native run](https://github.com/ohcnetwork/care-lab-connect/actions/runs/47662255194) · [Container run](https://github.com/ohcnetwork/care-lab-connect/actions/runs/47662255106) · [Job results](../evidence/standalone-ci.json)

The separate operating guides cover the current-state poll, the window between the final API check and instrument or clinical write, backup and recovery. The older embedded deployment has a separate qualification record. [HTTP limits](standalone.md) · [Recovery](standalone-recovery.md) · [Embedded qualification](verification-embedded.md)
