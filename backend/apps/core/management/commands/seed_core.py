from django.core.management.base import BaseCommand

from apps.core.services.bootstrap import ensure_center_and_branches


class Command(BaseCommand):
    help = "Seed the single center and the 6 fixed branches idempotently."

    def handle(self, *args, **options):
        ensure_center_and_branches()
        self.stdout.write(self.style.SUCCESS("core seed ok"))
