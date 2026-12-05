# The CARE operator console

Open a facility in CARE and choose **Lab Connect** in its sidebar. The route is `/facility/:facilityId/lab-connect`. The operator signs in with CARE. Each request uses the current access token, facility and CARE authorization. Switching facilities unmounts the previous console. The console keeps its clinical data and one-time credentials in memory and refreshes its status every 30 seconds. A failed refresh clears its previous snapshot. Demo mode comes from the server.

## Operator workflow

1. In **Facility setup**, issue an enrolment credential and enter it at the gateway. Bind the instrument to an approved profile and its serial or Ethernet connection. A CBC device selects barcode query, order delivery or results-only workflow. Chemistry uses the serial results-only profile.
2. Run a labelled commissioning tube. Under **Commissioning**, select the instrument and its test receipt, scan the barcode, and confirm the connection. Inspect each source assay, literal value, unit and mapping status.
3. Under **Mapping approvals**, select an instrument, direction and source assay. Search the active CARE definitions at this facility by title and choose the precise definition. Review units, specimen, method and coding system. Order and result approvals have independent revision histories.
4. Activate under **Commissioning** when the required mappings and evidence exist. The reference profiles provide synthetic qualification only. During downtime, pause a single source or put its profile revision on hold across this facility. Lifting a source hold preserves a separate profile hold.
5. **Bench overview** shows connection and receipt evidence, pending items, oldest pending age and exceptions. Under **Worklist**, filter by accession or device, see assigned assay codes and delivery evidence, and open the originating CARE order. Use **Tube routing** to scan a tube and approve a short alias, associate another order from the encounter, or select a bench for an ordered assay. The lookup uses exact facility-scoped accession or approved alias.
6. A linked observation adds **View CARE report** and **Result provenance** to its work item. Provenance includes instrument and receipt times, flags, intervals, run and mapping identities. **Clinical review** shows each held analyte, its original CARE value and proposed source value. Preview the current mapping and record a clinical decision with a note. The CARE report retains its own review and release controls.
7. Resolve an uncertain delivery after checking the bench and documenting whether the assay ran. A permitted rerun requires a separate decision and reason. Closing a dialog cancels that action.

## Host and source integration

The supported frontend commit is `ce84840af1d125808d0f202285c530648d00da0b`. No host source modification is required.

Lab Connect uses OHC’s Care UI registry at revision `f06d245b42dd5c58839dfeb0f2def2e7e40715a0`. The console renders Care UI’s page title, cards, badges, line tabs, data tables, fields and confirmation dialogs. Component source and tokens ship with the remote, so a lab workstation can render the console without a connection to the registry. The remote scopes its CSS to the console and its dialog portals within the existing CARE facility shell. [Getting started](https://careui.ohc.network/#get-started) · [Registry and license](https://github.com/ohcnetwork/careui/blob/f06d245b42dd5c58839dfeb0f2def2e7e40715a0/REGISTRY.md)

Each section has a shareable facility URL. For example, `?tab=worklist` opens the worklist directly and browser Back returns to the previous section. Arrow keys move between tabs. At narrow widths the instrument and worklist tables present their column labels alongside each row’s values.

| Component | Source at the pinned revision | Invariant |
| --- | --- | --- |
| Runtime registration | [PluginEngine.tsx](https://github.com/ohcnetwork/care_fe/blob/ce84840af1d125808d0f202285c530648d00da0b/src/PluginEngine.tsx), [pluginTypes.ts](https://github.com/ohcnetwork/care_fe/blob/ce84840af1d125808d0f202285c530648d00da0b/src/pluginTypes.ts) | CARE loads the federated `./manifest` export. Build-time apps can use a same-origin remote entry. |
| Facility navigation | [facility-nav.tsx](https://github.com/ohcnetwork/care_fe/blob/ce84840af1d125808d0f202285c530648d00da0b/src/components/ui/sidebar/facility/facility-nav.tsx), [pluginRoutes.tsx](https://github.com/ohcnetwork/care_fe/blob/ce84840af1d125808d0f202285c530648d00da0b/src/lib/router/pluginRoutes.tsx) | A manifest `navItems` URL is relative to the active facility. Runtime routes render under the signed-in staff layout. |
| Authentication | [request/utils.ts](https://github.com/ohcnetwork/care_fe/blob/ce84840af1d125808d0f202285c530648d00da0b/src/Utils/request/utils.ts), [index.tsx](https://github.com/ohcnetwork/care_fe/blob/ce84840af1d125808d0f202285c530648d00da0b/src/index.tsx) | CARE exposes its backend base URL. Staff API requests use the current bearer token held by the host. |
| Collection and label | [SpecimenCollectionRow.tsx](https://github.com/ohcnetwork/care_fe/blob/ce84840af1d125808d0f202285c530648d00da0b/src/pages/Facility/services/serviceRequests/components/SpecimenCollectionRow.tsx), [ServiceRequestSpecimenWorkflow.tsx](https://github.com/ohcnetwork/care_fe/blob/ce84840af1d125808d0f202285c530648d00da0b/src/pages/Facility/services/serviceRequests/components/ServiceRequestSpecimenWorkflow.tsx) | Collection accepts a scanned accession. Printing renders a QR code and visible identifier from `accession_identifier || id`. Commission the actual accession text. A UUID printed as CARE's fallback needs its own approved alias before instrument lookup. |
| Clinical review | [useDiagnosticReportReview.ts](https://github.com/ohcnetwork/care_fe/blob/ce84840af1d125808d0f202285c530648d00da0b/src/pages/Facility/services/serviceRequests/components/useDiagnosticReportReview.ts), [DiagnosticReportView.tsx](https://github.com/ohcnetwork/care_fe/blob/ce84840af1d125808d0f202285c530648d00da0b/src/pages/Facility/services/diagnosticReports/DiagnosticReportView.tsx) | A preliminary report with content can be approved in CARE's service request workflow, subject to permissions. The human approval sends a report update with `status=final`. Lab Connect links to these native records. |

## Build and reproduce

The verified runtime uses Node 24.22.3 and npm 11.19.1. The plugin and host each use their own npm lockfile. The plugin uses Vite 6.4.1 with the Rollup-based federation exporter. The CARE host retains its pinned Vite 8 dependency. The compatible runtime contract is the exported module federation manifest.

```sh
./frontend/setup-host.sh
./frontend/serve-host.sh                 # loopback port 3000 with same-origin CARE on port 9000
npm --prefix frontend run check
npm --prefix frontend run care-ui:verify # verify installed sources against the pinned registry
npm --prefix frontend test
npm --prefix frontend run test:operator  # after populating the demo through make acceptance
npm --prefix frontend run test:operator -- --record
```

The host setup checks out the pinned revision beside this project under `upstream/care_fe`. Override with `LC_UPSTREAM` or `CARE_FE_DIR`. It compiles the genuine CARE production bundle with `REACT_ENABLED_APPS=ohcnetwork/labconnect@/plugs/labconnect/assets/remoteEntry.js`. Serve the plugin's entire `dist` directory at `/plugs/labconnect/`. The local demo proxy serves that path, core assets and the loopback CARE API.

The Playwright journey uses Chromium, reads the isolated seed's private operator credentials, signs in through CARE, navigates from the facility sidebar and follows assigned work into the preliminary diagnostic report. The journey also approves a synthetic alias, rescans it, and checks the instrument haemoglobin value against the native report table. It blocks external network requests. Set `CHROMIUM_PATH` to a local Chromium binary if needed. The optional recording uses FFmpeg and captures post-login screens in synthetic mode. The replayable test and its machine-readable outcome are in `frontend/tests/operator.mjs` and `evidence/frontend-operator.json`.
