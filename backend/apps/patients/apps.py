from django.apps import AppConfig


class PatientsConfig(AppConfig):
    name = "apps.patients"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self) -> None:
        from apps.patients import signals  # noqa: F401
