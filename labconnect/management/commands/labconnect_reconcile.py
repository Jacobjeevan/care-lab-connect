from django.core.management.base import BaseCommand

from labconnect.tasks import reconcile


class Command(BaseCommand):
    help = "Sweep one page per active analyzer and process pending durable receipts."

    def handle(self, *args, **options):
        reconcile.run()
        self.stdout.write("Completed the reconciliation sweep.")
