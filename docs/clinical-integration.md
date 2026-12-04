# CARE clinical integration

The backend pin is `cdc603dd0fef1d3e8977fcad92c8e888fe20c1f0`. The frontend pin is `ce84840af1d125808d0f202285c530648d00da0b`. Both pins expose the resources below. No CARE fork is required.

| Staff or instrument action | Pinned CARE source | Contract used |
|---|---|---|
| Place a catalogue order | `care/emr/api/viewsets/service_request.py`, `resources/activity_definition/service_request.py` | The facility-scoped `apply_activity_definition/` action binds an encounter, patient and exact activity definition and validates requester permissions. Its default is a draft proposal. Work requires active status, order intent and permission to perform. |
| Expand a panel | `care/emr/models/activity_definition.py`, `models/observation_definition.py` | Follow the order's actual FK and its exact `observation_result_requirements`. CARE stores internal IDs in this array. Resolve via the ORM and match the resulting external UUID to a facility-approved mapping. Never interpret an incoming analyzer string as an internal database ID. |
| Print and scan | `care/emr/api/viewsets/service_request.py` and `specimen.py`; FE `src/pages/Facility/services/serviceRequests/components/{PrintableQRCodeArea,MultiQRCodePrintSheet,CollectedSpecimenRow}.tsx` | Staff create or collect a specimen on a service request. The QR label encodes accession or CARE specimen UUID fallback. CARE fills a missing accession with the UUID. Core also has a substring list filter. Lab Connect performs exact scoped matching and rejects canonical/alias collisions. |
| Accept a collected specimen | `care/emr/resources/specimen/spec.py`, `care/emr/models/specimen.py` | Require available status and evidence of collection or receipt. Patient, encounter and facility must agree with the order. A tube can carry additional deliberately linked same-encounter orders. Explicitly choose among multiple aliquots or eligible benches. |
| Record a result | `care/emr/api/viewsets/diagnostic_report.py`, `resources/diagnostic_report/spec.py`, `resources/observation_definition/observation.py`, `utils/compute_observation_interpretation.py` | Use core resource deserialization, definition conversion, CARE's interpretation evaluator and the bound user's authorization on the specific order. Link the exact definition, patient, encounter and service request. Use a preliminary laboratory report. CARE's observation-level data-entry enum contains final, amended and entered-in-error. Release is controlled by the report status. |
| Review and release | FE `src/pages/Facility/services/serviceRequests/components/{DiagnosticReportForm,DiagnosticReportReviewContent,DiagnosticReportItem}.tsx`; backend `care/emr/resources/diagnostic_report/spec.py` | Staff review and release through CARE. A source F flag is recorded independently in Lab Connect. Signed reports and existing observations are protected. A proposed correction carries its source, prior value, linked observation and reviewer decision. |
| Audit and permissions | `care/security/authorization/service_request.py`, `care/audit_log/receivers.py`, `care/emr/models/base.py` | Check CARE encounter/location authorization for the bound active user; write audit actor fields and normal CARE ORM saves. The plugin additionally records mapping IDs, revision, work identity, reviewer, receipt, immutable wire and source fields. |

Paths abbreviated to `models/`, `resources/` or `utils/` in the table are relative to `care/emr/` in the backend checkout.

## Operational policy

Plugin migration 0003 installs PostgreSQL AFTER triggers on the pinned service request, specimen and activity definition tables. Dispatch-relevant changes write an AuthorityEvent in the same transaction, including bulk updates. The journal holds the resource identity, operation and selected eligibility fields for enrolled facilities. It stores an accession fingerprint and excludes free text and patient names. A rollback removes the corresponding events. The plugin owns the journal and reversible trigger definitions.

After locking the device, tube, order and panel, reconciliation reads the committed event head for these resources. Each assignment records the head it has seen. If a source changed, reconciliation withdraws the previous delivery before calculating the current one, even when an intermediate cancellation was reversed while the worker was unavailable. A possibly presented order enters operator reconciliation. Events carry each contributing authoritative revision; assignment history records the resulting delivery decisions.

A bounded Celery sweep cycles over facility specimens in increasing internal row order and commits the cursor with the projected assignment page. At the end it reconciles missing/soft-deleted specimens and starts again from zero. A changed earlier row is revisited on the next cycle. Exact lookups, leases and confirm-before-send also reconcile authoritative state under PostgreSQL locks. The agent never grants offline authority. Multiple matching benches or aliquots create an operator case. A prior possibly transmitted attempt blocks automatic rerouting. Separately authorized reruns carry another work identity. A returned work/version echo disambiguates a rerun; missing, inconsistent or ambiguous evidence opens review.

The evidence ledger retains the literal instrument value and time, normalized time with offset, comparator, source and canonical units, flags, intervals, status, raw receipt, mapping identity and order revision. Missing, bounded or unit-incompatible values require clinical review. No numeric bound is silently interpreted as an equality. Patient reporting excludes controls and calibrators. CARE computes its own interpretation from the definition's qualified ranges. Source flags and ranges remain available even when they differ from CARE's interpretation.

## Corrections and downtime

1. Compare the source and original in the clinical case. Inspect the ordered test, units, instrument run and report in CARE. A receipt represents durable custody, not a clinical post.
2. For a missing or incorrect mapping, an approver creates a new immutable revision. A reviewer requests a case preview. It exposes the proposed target definition, assignment, mapping, source fields and any original value. Submit the returned digest with a reason. The server recomputes the preview while locked and checks authorization. A changed preview requires a fresh decision.
3. After release, use the facility's documented signed-report amendment route. Record the amendment reference and reviewer decision in the linked case. The plugin never edits an existing signed report. The pinned CARE release has no amended DiagnosticReport status.
4. During downtime, pause the source, continue manual recording in CARE and retain the spool. On recovery, resume the source. Existing observations, changed orders, late partials and corrections are compared before posting. A repeated new analyzer run remains separate even when its values equal a previous run. An authorized repeat with its own echoed work/version can populate a separate preliminary report and retain the parent observation. Critical source flags HH and LL open an operator alert, and source flags and intervals are included in the CARE observation note.

## Operator APIs

All operations below use the authenticated CARE user under `/api/labconnect/v1/facilities/{facility}/clinical/`.

| Method and path | Input or output |
|---|---|
| POST `tube/` | Look up one exact accession or alias, checking the requesting user’s permission on the tube. |
| GET `provenance/?report=<report UUID>` | Review all source analytes attached to this CARE report, with clock, custody, flags and mapping evidence. |
| POST `aliases/` | `{"specimen_id":"<external UUID>","alias":"E0382"}` |
| POST `tube-links/` | `{"specimen_id":"<external UUID>","service_request_id":"<external UUID>"}` |
| POST `routes/` | Same IDs plus `definition_id` and `device_id`. Approves one ordered assay on one tube at one bench. |
| GET `cases/` | Facility review queue with opaque analyte and receipt IDs. |
| GET `cases/{id}/` | Original and proposed values, mapping, decision digest and eligibility to reprocess. |
| POST `cases/{id}/` | `{"action":"reprocess","preview":"<64 hex digits>","note":"Reviewed corrected assay approval"}`. Other actions are `dismiss` and `document_amendment`. |
