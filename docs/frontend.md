# Lab Connect operator console

Open the Lab Connect address provided by your laboratory. The local demo runs at `http://127.0.0.1:3000`. Sign in with the local operator account. The organization and facility appear in the header, alongside the signed-in username and **Sign out**.

The console opens at `/facilities/<CARE facility UUID>`. Each deployment owns its tenant and facility binding. A browser session uses an HTTP-only, host-only cookie. Writes use the CSRF token supplied by Lab Connect. The browser calls the same-origin `/api/labconnect/v1/` endpoints. Lab Connect's server holds the integration account and performs clinical requests against stock CARE.

The dashboard refreshes every 30 seconds. A failed refresh clears the previous snapshot. Permission grants control the available actions. **Synthetic demo** appears when the server reports demo mode.

## Operator workflow

1. In **Facility setup**, issue an enrolment credential and enter it at the gateway. Bind the instrument to an approved profile and its serial or Ethernet connection. A CBC device selects barcode query, order delivery or results-only workflow. Chemistry uses the serial results-only profile.
2. Run a labelled commissioning tube. Under **Commissioning**, select the instrument and its test receipt, scan the barcode, and confirm the connection. Inspect each source assay, literal value, unit and mapping status.
3. Under **Mapping approvals**, select an instrument, direction and source assay. Search the active CARE definitions at this facility by title and choose the precise definition. Review units, specimen, method and coding system. Order and result approvals have independent revision histories.
4. Activate under **Commissioning** when the required mappings and evidence exist. The reference profiles provide synthetic qualification only. During downtime, pause a single source or put its profile revision on hold across this facility. Lifting a source hold preserves a separate profile hold.
5. **Bench overview** shows connection and receipt evidence, pending items, oldest pending age and exceptions. Under **Worklist**, filter by accession or device, see assigned assay codes and delivery evidence, and open the originating CARE order. Use **Tube routing** to scan a tube and approve a short alias, associate another order from the encounter, or select a bench for an ordered assay. The lookup uses exact facility-scoped accession or approved alias.
6. A linked observation adds **View CARE report** and **Result provenance** to its work item. Provenance includes instrument and receipt times, flags, intervals, run and mapping identities. **Clinical review** shows each held analyte, its original CARE value and proposed source value. Preview the current mapping and record a clinical decision with a note. The CARE report retains its own review and release controls.
7. Resolve an uncertain delivery after checking the bench and documenting whether the assay ran. A permitted rerun requires a separate decision and reason. Closing a dialog cancels that action.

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
