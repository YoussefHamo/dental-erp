"""The core app's own startup wiring."""

from __future__ import annotations

from django.apps import AppConfig
from django.db.models.signals import post_migrate


def seed_roles_after_migrate(sender, **kwargs) -> None:
    """Hand a permission new to this release to the roles that hold it by default.

    The seeder is idempotent and never takes a permission away (spec 03-roles: after the first
    sight of a codename the role belongs to the owner). It runs here, on `migrate`, so a deploy
    that forgets the seed command cannot leave reception on the whole branch's money
    (MONEY-RULES 38) - a deploy step is a step somebody forgets."""
    from apps.core.services.bootstrap import sync_roles

    sync_roles()


class CoreConfig(AppConfig):
    name = "apps.core"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self) -> None:
        post_migrate.connect(seed_roles_after_migrate, sender=self)
