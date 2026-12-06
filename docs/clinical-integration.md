# Stock CARE clinical API integration

Lab Connect uses public UUIDs in paths and payloads throughout. All requests originate from a Lab Connect server process using the configured CARE API origin. Connection configuration, account permissions and recovery semantics are listed in the [deployment guide](standalone.md).

| Step | Stock CARE route under `/api/v1/` | How it is used |
| --- | --- | --- |
| Authenticate the integration | `auth/login/`, `auth/token/refresh/` | Obtain and refresh a JWT for a dedicated service account with membership in the laboratory organization |
| Discover work | `facility/{facility}/service_request/` | Page through active orders filtered by configured location or encounter. Re-read known order IDs when reconciling work |
| Resolve a label | `facility/{facility}/specimen/retrieve_by_accession_identifier/` | Match the exact accession and re-read its order, facility and linked specimen. A short alias must resolve to the same current specimen |
| Expand an ordered panel | `facility/{facility}/activity_definition/{slug}/`, `observation_definition/` | Match the order’s linked activity UUID and required observation UUIDs to approved facility, device, specimen and method mappings |
| Review or queue dispatch | Lab Connect facility worklist | A technician selects available work. The native gateway requests the assignment and rechecks eligibility before the first write |
| Create a preliminary report | `patient/{patient}/diagnostic_report/` | Resolve the specific patient and order, persist a local write intent, issue a report request and verify the CARE report UUID |
| Add a measured analyte | `patient/{patient}/diagnostic_report/{report}/upsert_observations/` | Send one analyte at a time, read back the analyte identity and observed value, retain the link with receipt and mapping evidence |
| Review and release | Existing CARE facility order and diagnostic report pages | The reviewer signs into CARE with a personal clinical account. Lab Connect opens the existing CARE route |

The linked backend and frontend revisions are the versions used in qualification. The testing harness uses stock activity-application, specimen and diagnostic-report endpoints for its synthetic order and release actions. [Service request](https://github.com/ohcnetwork/care/blob/cdc603dd0fef1d3e8977fcad92c8e888fe20c1f0/care/emr/api/viewsets/service_request.py) · [Specimen](https://github.com/ohcnetwork/care/blob/cdc603dd0fef1d3e8977fcad92c8e888fe20c1f0/care/emr/api/viewsets/specimen.py) · [Report writer](https://github.com/ohcnetwork/care/blob/cdc603dd0fef1d3e8977fcad92c8e888fe20c1f0/care/emr/api/viewsets/diagnostic_report.py) · [Staff frontend](https://github.com/ohcnetwork/care_fe/tree/ce84840af1d125808d0f202285c530648d00da0b) · [Tests](../tests/standalone_acceptance)

The private Lab Connect ledger preserves receipts, source values, mapping revisions, delivery attempts and reconciliation decisions. A successful transport ACK and a verified CARE observation represent different steps. Readbacks can confirm a posted observation after a lost response. Unresolved writes and proposals against signed or manually conflicting results require human review. The stock API exposes current order state and provides no atomic guard against concurrent clinical release. [Connector](../standalone/care_api.py) · [Clinical writer](../standalone/clinical_results.py)

Existing embedded deployments have a separate [integration and extension-point record](clinical-integration-embedded.md).
