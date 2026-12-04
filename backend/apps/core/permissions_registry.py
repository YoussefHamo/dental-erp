"""The role set and permission matrix as code (SECURITY.md s4).

Roles come from docs/spec/03-roles.md. Adding or renaming a role or permission is a
spec-referenced change and must update ROLE_MATRIX; the role matrix test fails until it does.
Kept free of Django imports so models can import it.
"""

from __future__ import annotations

from django.db.models import TextChoices


class RoleCode(TextChoices):
    OWNER = "owner"
    BRANCH_MANAGER = "branch_manager"
    DOCTOR = "doctor"
    RECEPTION = "reception"
    ACCOUNTANT = "accountant"
    WAREHOUSE = "warehouse"
    HR = "hr"
    INSURANCE_AUDITOR = "insurance_auditor"


class P:
    """Permission codenames: <module>.<action>."""

    BRANCHES_READ = "branches.read"
    BRANCHES_MANAGE = "branches.manage"
    AUDIT_READ = "audit.read"
    ROLES_MANAGE = "roles.manage"
    PATIENTS_READ = "patients.read"
    PATIENTS_WRITE = "patients.write"
    PATIENTS_DELETE = "patients.delete"
    PATIENTS_MEDICAL = "patients.medical"
    APPOINTMENTS_READ = "appointments.read"
    APPOINTMENTS_WRITE = "appointments.write"  # book, move, cancel, waitlist
    APPOINTMENTS_COMPLETE = "appointments.complete"  # in chair / done: the clinician's call
    # Money (docs/MONEY-RULES.md s21)
    INVOICES_READ = "invoices.read"
    INVOICES_WRITE = "invoices.write"  # create, edit a draft, issue
    INVOICES_DISCOUNT = "invoices.discount"  # up to the manager limit
    INVOICES_DISCOUNT_UNLIMITED = "invoices.discount_unlimited"  # above it: owner
    INVOICES_VOID = "invoices.void"
    PAYMENTS_TAKE = "payments.take"
    PAYMENTS_REFUND = "payments.refund"
    INSTALLMENTS_MANAGE = "installments.manage"  # set or replace a part-payment plan
    SHIFTS_MANAGE = "shifts.manage"  # open and close your own shift
    SHIFTS_REVIEW = "shifts.review"
    PRICING_MANAGE = "pricing.manage"
    # Contracted companies (MONEY-RULES 23-26). Company price rows need COMPANY_PRICES_MANAGE
    # (owner and branch manager); the cash list stays PRICING_MANAGE (owner only, rule 21).
    COMPANIES_READ = "companies.read"  # full record: contact and contract terms
    COMPANIES_PICK = "companies.pick"  # id and name of active companies, for registration
    COMPANIES_MANAGE = "companies.manage"  # create and edit company records
    COMPANY_PRICES_MANAGE = "companies.prices.manage"  # add rows to a company price list
    # Dental chart (spec 04). Only the doctor marks a procedure Completed: the service checks
    # the role as well as CHART_COMPLETE, so an owner account does not bypass it.
    CHART_READ = "chart.read"
    CHART_WRITE = "chart.write"  # record a procedure on a tooth, set a tooth's state
    CHART_COMPLETE = "chart.complete"  # planned -> in progress / completed
    # Treatment plans (spec 04): the doctor writes the plan; reception records the patient's
    # consent (the manager and the owner may record it too).
    PLANS_READ = "plans.read"
    PLANS_WRITE = "plans.write"
    PLANS_ACCEPT = "plans.accept"
    # Approvals and claims (spec 03-04, slice 5). Reception starts the request at planning, the
    # company reviewer answers it, and the accountant reads what the companies owe.
    APPROVALS_REQUEST = "approvals.request"
    APPROVALS_READ = "approvals.read"
    APPROVALS_DECIDE = "approvals.decide"
    CLAIMS_READ = "claims.read"
    CLAIMS_MANAGE = "claims.manage"  # build, send and settle a company's month


ALL_PERMISSIONS = frozenset(
    value for name, value in vars(P).items() if not name.startswith("_") and isinstance(value, str)
)

ROLE_LABELS: dict[str, tuple[str, str]] = {
    RoleCode.OWNER: ("مالك", "Owner"),
    RoleCode.BRANCH_MANAGER: ("مدير فرع", "Branch manager"),
    RoleCode.DOCTOR: ("دكتور", "Doctor"),
    RoleCode.RECEPTION: ("استقبال", "Reception"),
    RoleCode.ACCOUNTANT: ("محاسب", "Accountant"),
    RoleCode.WAREHOUSE: ("مخزن", "Warehouse"),
    RoleCode.HR: ("HR", "HR"),
    RoleCode.INSURANCE_AUDITOR: ("مراجع شركات", "Insurance auditor"),
}

# Only the owner sees every branch (spec 03-roles: "المالك يشوف كل الفروع").
ALL_BRANCH_ROLES = frozenset({RoleCode.OWNER})

ROLE_MATRIX: dict[str, frozenset[str]] = {
    RoleCode.OWNER: ALL_PERMISSIONS,
    RoleCode.BRANCH_MANAGER: frozenset(
        {
            P.BRANCHES_READ,
            P.AUDIT_READ,
            P.PATIENTS_READ,
            P.PATIENTS_WRITE,
            P.PATIENTS_DELETE,
            P.PATIENTS_MEDICAL,
            P.APPOINTMENTS_READ,
            P.APPOINTMENTS_WRITE,
            P.APPOINTMENTS_COMPLETE,
            P.INVOICES_READ,
            P.INVOICES_WRITE,
            P.INVOICES_DISCOUNT,
            P.INVOICES_VOID,
            P.PAYMENTS_TAKE,
            P.INSTALLMENTS_MANAGE,
            P.SHIFTS_MANAGE,
            P.SHIFTS_REVIEW,
            P.COMPANIES_READ,
            P.COMPANIES_PICK,
            P.COMPANIES_MANAGE,
            P.COMPANY_PRICES_MANAGE,
            P.CHART_READ,
            P.CHART_WRITE,
            P.PLANS_READ,
            P.PLANS_ACCEPT,
            P.APPROVALS_REQUEST,
            P.APPROVALS_READ,
            P.CLAIMS_READ,
            P.CLAIMS_MANAGE,
        }
    ),
    RoleCode.DOCTOR: frozenset(
        {
            P.BRANCHES_READ,
            P.PATIENTS_READ,
            P.PATIENTS_WRITE,
            P.PATIENTS_MEDICAL,
            P.APPOINTMENTS_READ,
            P.APPOINTMENTS_COMPLETE,
            P.CHART_READ,
            P.CHART_WRITE,
            P.CHART_COMPLETE,
            P.PLANS_READ,
            P.PLANS_WRITE,
            P.APPROVALS_READ,
            P.CLAIMS_READ,
        }
    ),
    RoleCode.RECEPTION: frozenset(
        {
            P.BRANCHES_READ,
            P.PATIENTS_READ,
            P.PATIENTS_WRITE,
            P.APPOINTMENTS_READ,
            P.APPOINTMENTS_WRITE,
            P.INVOICES_READ,
            P.INVOICES_WRITE,
            P.PAYMENTS_TAKE,
            P.INSTALLMENTS_MANAGE,
            P.SHIFTS_MANAGE,
            P.COMPANIES_PICK,
            P.CHART_READ,
            P.PLANS_READ,
            P.PLANS_ACCEPT,
            P.APPROVALS_REQUEST,
            P.APPROVALS_READ,
            P.CLAIMS_READ,
        }
    ),
    RoleCode.ACCOUNTANT: frozenset(
        {
            P.BRANCHES_READ,
            P.PATIENTS_READ,
            P.INVOICES_READ,
            P.PAYMENTS_REFUND,
            P.INSTALLMENTS_MANAGE,
            P.SHIFTS_MANAGE,
            P.SHIFTS_REVIEW,
            P.COMPANIES_READ,
            P.COMPANIES_PICK,
            P.APPROVALS_READ,
            P.CLAIMS_READ,
            P.CLAIMS_MANAGE,
        }
    ),
    RoleCode.WAREHOUSE: frozenset({P.BRANCHES_READ}),
    RoleCode.HR: frozenset({P.BRANCHES_READ}),
    RoleCode.INSURANCE_AUDITOR: frozenset(
        {
            P.BRANCHES_READ,
            P.COMPANIES_READ,
            P.COMPANIES_PICK,
            P.APPROVALS_READ,
            P.APPROVALS_DECIDE,
            P.CLAIMS_READ,
            P.CLAIMS_MANAGE,
        }
    ),
}
