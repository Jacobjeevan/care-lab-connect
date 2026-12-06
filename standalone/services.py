from labconnect.ledger import Conflict, DeliveryLedger, active, eligible_now, work_rows

from . import models

ledger = DeliveryLedger(
    models, f"{__package__}.clinical", lease_candidate="refresh_for_lease"
)
audit = ledger.audit
confirm = ledger.confirm
expire_attempts = ledger.expire_attempts
lease = ledger.lease
outcome = ledger.outcome
query = ledger.query
require_review = ledger.require_review
revise_assignment = ledger.revise_assignment
save_revision = ledger.save_revision

__all__ = [
    "Conflict",
    "active",
    "audit",
    "confirm",
    "eligible_now",
    "expire_attempts",
    "lease",
    "outcome",
    "query",
    "require_review",
    "revise_assignment",
    "save_revision",
    "work_rows",
]
