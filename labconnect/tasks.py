"""CARE Celery tasks. A periodic sweep also recovers receipts if the broker was offline."""

from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .clinical import ACTIVE, process_receipt, reconcile_page
from .models import Device, Issue, Receipt


@shared_task(name="labconnect.reconcile", ignore_result=True)
def reconcile():
    devices = Device.objects.filter(
        status__in=ACTIVE,
        paused=False,
        gateway__revoked=False,
        gateway__tenant=settings.LABCONNECT_TENANT,
    ).order_by("pk")
    for device in devices.iterator():
        if device.effective_paused:
            continue
        try:
            reconcile_page(device)
        except Exception:
            # Keep a broken facility/configuration from blocking another one. No raw error strings in logs.
            Issue.objects.get_or_create(
                device=device,
                code="work_sync_failed",
                open=True,
                defaults={
                    "detail": "Order synchronization failed. Check the worker and CARE dependencies."
                },
            )
        pending = Receipt.objects.filter(device=device, status="pending").order_by(
            "received_at", "pk"
        )
        # Backoff per receipt. A repeatedly failing record cannot consume every worker slot.
        eligible = pending.filter(
            ~Q(metadata__has_key="retry_at")
            | Q(metadata__retry_at__lte=timezone.now().isoformat())
        )
        for pk in list(eligible.values_list("pk", flat=True)[:32]):
            try:
                process_receipt(pk)
            except Exception:
                with transaction.atomic():
                    receipt = Receipt.objects.select_for_update().get(pk=pk)
                    if receipt.status != "pending":
                        continue
                    count = int(receipt.metadata.get("processing_failures", 0)) + 1
                    receipt.metadata.update(
                        processing_failures=count,
                        retry_at=(
                            timezone.now()
                            + timedelta(seconds=min(600, 2 ** min(count, 10)))
                        ).isoformat(),
                    )
                    receipt.save(update_fields=["metadata"])
                    Issue.objects.get_or_create(
                        device=device,
                        receipt=receipt,
                        code="worker_retry",
                        open=True,
                        defaults={
                            "detail": "Processing is pending. Check CARE and terminology availability. The worker will retry."
                        },
                    )
