from django.core.management.base import BaseCommand

from apps.core.services.bootstrap import ensure_center_and_branches, sync_roles


class Command(BaseCommand):
    help = "Create the center, the six branches and the roles. Safe to run repeatedly."

    def handle(self, *args, **options):
        ensure_center_and_branches()
        sync_roles()
        self.stdout.write("core seed ok")
