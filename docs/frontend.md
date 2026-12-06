# Lab Connect operator console

Open the Lab Connect address provided by your laboratory. The local demo runs at `http://127.0.0.1:3000`. Sign in with the local operator account. The organization and facility appear in the header, alongside the signed-in username and **Sign out**.

The console opens at `/facilities/<CARE facility UUID>`. Each deployment owns its tenant and facility binding. A browser session uses an HTTP-only, host-only cookie. Writes use the CSRF token supplied by Lab Connect. The browser calls the same-origin `/api/labconnect/v1/` endpoints. Lab Connect's server holds the integration account and performs clinical requests against stock CARE.

The dashboard refreshes every 30 seconds. A failed refresh clears the previous snapshot. Permission grants control the available actions. **Synthetic demo** appears when the server reports demo mode.

## Operator workflow

Use **Facility setup** to enrol a gateway and bind the instrument's profile, connection and workflow. Run a labelled test tube, then use **Commissioning** to confirm its receipt against the scanned label and instrument output. Under **Machine setup**, select the activities this machine performs, review the CARE specimen and observation requirements, and approve the matching assay codes and units. Return to **Commissioning** to activate the qualified directions. [Configure a machine once](configure-once.md) · [Physical qualification](bench-signoff.md)

Clinicians place their usual CARE orders and the lab uses its normal tube labels. The background worker updates work from CARE. Query-capable analyzers request assays when the tube is scanned. Push-mode analyzers receive eligible orders automatically. Results-only instruments submit measured values with their tube identifiers. CARE users verify preliminary reports in the clinical workflow.

| In the console | When to use it |
| --- | --- |
| **Bench overview** | Check readiness and the last complete CARE sync for each machine. Inspect exceptions, connection and receipt history, pending items and the oldest pending age. |
| **Worklist** | Filter by accession or device, inspect assigned assay codes and delivery evidence, or open the originating CARE order and report. **Result provenance** includes instrument and receipt times, flags, intervals, run and mapping identities. |
| **Tube routing** | Approve a short alias, associate another order from the encounter, or resolve which of two eligible machines should perform an assay. The lookup uses the exact facility accession or an approved alias. |
| **Clinical review** | Compare a held analyte with its original CARE value and proposed source value. Preview the current mapping and record the decision with a note. Signed results follow the laboratory's CARE amendment procedure. |
| **Mapping approvals** | Inspect order and result mapping history. Individual mapping edits remain available for legacy devices. Use **Machine setup** to change mappings for a machine with a saved activity selection. |

If order delivery is uncertain, check the instrument log and record whether the assay ran. A rerun requires a separate decision and reason. For planned downtime, a manager can pause one device or place a profile revision on hold across the facility.

Native **Open CARE order** and **View CARE report** links use the configured `CARE_WEB_URL`. The clinical user signs into that CARE installation separately. Lab Connect keeps its operator session on its own host. In the demo the clinical site is `http://localhost:3001`.

## Care UI and navigation

Lab Connect includes OHC’s Care UI registry components and theme at revision `f06d245b42dd5c58839dfeb0f2def2e7e40715a0`. The console uses its cards, fields, tabs, tables, badges and decision dialogs. The shipped files support workstations without a connection to the registry. Each section has a shareable URL, including `?tab=worklist`. Browser Back and Forward restore the previous section. The tabs support keyboard navigation and the instrument and worklist tables show their column labels within each mobile row. [Care UI](https://careui.ohc.network/#get-started) · [Upstream registry](https://github.com/ohcnetwork/careui/blob/f06d245b42dd5c58839dfeb0f2def2e7e40715a0/REGISTRY.md)

## Standalone build

Use Node 24 and the checked-in npm lockfile. The server serves the compiled SPA from `frontend/dist-standalone/`. Install its `index.html`, assets and third-party notices together. The `/`, `/login` and `/facilities/<UUID>` routes serve that index.

```sh
npm --prefix frontend ci
npm --prefix frontend run build:standalone
npm --prefix frontend run check
npm --prefix frontend test
npm --prefix frontend run care-ui:verify
npm --prefix frontend run notices -- --check
```

For frontend development, start the local Lab Connect service and run `npm --prefix frontend run dev`. Vite proxies `/api` to `http://127.0.0.1:3000`. Set `LABCONNECT_DEV_API` to change the development API target.

The browser journey uses the actual local middleware, local operator account and separate stock CARE clinical user. After seeding and commissioning the synthetic lab, run `npm --prefix frontend run test:standalone -- --record`. The result is in `evidence/standalone-operator.json` and the recording is in `evidence/standalone-console.mp4`. The test reads the operator, clinical actor and data fixtures from `.standalone-demo/` or `LC_STATE`. Set `CHROMIUM_PATH` to select a Chromium binary. `--smoke` exercises login, scoped navigation and logout with an empty facility.

## Optional legacy CARE extension

The earlier federated interface is available through `npm --prefix frontend run build:federated`. Its output is `frontend/dist/`. It requires the corresponding legacy in-CARE backend and host registration at CARE frontend revision `ce84840af1d125808d0f202285c530648d00da0b`. Its adapter uses the signed-in CARE session. `frontend/setup-host.sh` builds that host and `npm --prefix frontend run test:operator:federated` runs its browser test. The standalone application has its own entry point and operator transport.

| Component | Source at the pinned revision | Invariant |
| --- | --- | --- |
| Runtime registration | [PluginEngine.tsx](https://github.com/ohcnetwork/care_fe/blob/ce84840af1d125808d0f202285c530648d00da0b/src/PluginEngine.tsx), [pluginTypes.ts](https://github.com/ohcnetwork/care_fe/blob/ce84840af1d125808d0f202285c530648d00da0b/src/pluginTypes.ts) | CARE loads the federated `./manifest` export. Build-time apps can use a same-origin remote entry. |
| Facility navigation | [facility-nav.tsx](https://github.com/ohcnetwork/care_fe/blob/ce84840af1d125808d0f202285c530648d00da0b/src/components/ui/sidebar/facility/facility-nav.tsx), [pluginRoutes.tsx](https://github.com/ohcnetwork/care_fe/blob/ce84840af1d125808d0f202285c530648d00da0b/src/lib/router/pluginRoutes.tsx) | A manifest `navItems` URL is relative to the active facility. Runtime routes render under the signed-in staff layout. |
| Authentication | [request/utils.ts](https://github.com/ohcnetwork/care_fe/blob/ce84840af1d125808d0f202285c530648d00da0b/src/Utils/request/utils.ts), [index.tsx](https://github.com/ohcnetwork/care_fe/blob/ce84840af1d125808d0f202285c530648d00da0b/src/index.tsx) | CARE exposes its backend base URL. Staff API requests use the current bearer token held by the host. |
| Collection and label | [SpecimenCollectionRow.tsx](https://github.com/ohcnetwork/care_fe/blob/ce84840af1d125808d0f202285c530648d00da0b/src/pages/Facility/services/serviceRequests/components/SpecimenCollectionRow.tsx), [ServiceRequestSpecimenWorkflow.tsx](https://github.com/ohcnetwork/care_fe/blob/ce84840af1d125808d0f202285c530648d00da0b/src/pages/Facility/services/serviceRequests/components/ServiceRequestSpecimenWorkflow.tsx) | Collection accepts a scanned accession. Printing renders a QR code and visible identifier from `accession_identifier || id`. Commission the actual accession text. A UUID printed as CARE's fallback needs its own approved alias before instrument lookup. |
| Clinical review | [useDiagnosticReportReview.ts](https://github.com/ohcnetwork/care_fe/blob/ce84840af1d125808d0f202285c530648d00da0b/src/pages/Facility/services/serviceRequests/components/useDiagnosticReportReview.ts), [DiagnosticReportView.tsx](https://github.com/ohcnetwork/care_fe/blob/ce84840af1d125808d0f202285c530648d00da0b/src/pages/Facility/services/diagnosticReports/DiagnosticReportView.tsx) | A preliminary report with content can be approved in CARE's service request workflow, subject to permissions. The human approval sends a report update with `status=final`. Lab Connect links to these native records. |
