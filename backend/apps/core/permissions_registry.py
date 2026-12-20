"""Single registry of permission codenames and role grants for Stage 1."""

from __future__ import annotations


class P:
    APPOINTMENTS_VIEW = "appointments.view"
    APPOINTMENTS_BOOK = "appointments.book"
    APPOINTMENTS_MANAGE_STATUS = "appointments.manage_status"
    APPOINTMENTS_SETTINGS = "appointments.settings"
    PATIENTS_VIEW = "patients.view"
    PATIENTS_CREATE = "patients.create"


ALL_PERMISSIONS: frozenset[str] = frozenset(
    {
        P.APPOINTMENTS_VIEW,
        P.APPOINTMENTS_BOOK,
        P.APPOINTMENTS_MANAGE_STATUS,
        P.APPOINTMENTS_SETTINGS,
        P.PATIENTS_VIEW,
        P.PATIENTS_CREATE,
    }
)

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "owner": ALL_PERMISSIONS,
    "branch_manager": ALL_PERMISSIONS,
    "reception": frozenset(
        {
            P.APPOINTMENTS_VIEW,
            P.APPOINTMENTS_BOOK,
            P.APPOINTMENTS_MANAGE_STATUS,
            P.PATIENTS_VIEW,
            P.PATIENTS_CREATE,
        }
    ),
    "doctor": frozenset(
        {
            P.APPOINTMENTS_VIEW,
            P.APPOINTMENTS_MANAGE_STATUS,
            P.PATIENTS_VIEW,
        }
    ),
}
