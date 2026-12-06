import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from standalone.tasks import reconcile


class Command(BaseCommand):
    help = "Poll durable receipts and reconcile authoritative orders over the configured CARE API."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true")
        parser.add_argument("--interval", type=float, default=3)

    def handle(self, *args, **options):
        while True:
            close_old_connections()
            reconcile()
            if options["once"]:
                return
            time.sleep(max(0.1, options["interval"]))
