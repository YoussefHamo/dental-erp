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
    STAFF_MANAGE = "staff.manage"  # add a person, set their branch and grade, reset a password
    PATIENTS_READ = "patients.read"
    PATIENTS_WRITE = "patients.write"
    PATIENTS_DELETE = "patients.delete"
    PATIENTS_MEDICAL = "patients.medical"
    APPOINTMENTS_READ = "appointments.read"
    APPOINTMENTS_WRITE = "appointments.write"  # book, move, cancel, waitlist
    APPOINTMENTS_COMPLETE = "appointments.complete"  # in chair / done: the clinician's call
    SCHEDULE_MANAGE = "schedule.manage"  # branch hours, clinics, durations, doctors' week
    # Money (docs/MONEY-RULES.md s21)
    INVOICES_READ = "invoices.read"
    INVOICES_WRITE = "invoices.write"  # create, edit a draft, issue
    INVOICES_DISCOUNT = "invoices.discount"  # up to the manager limit
    INVOICES_DISCOUNT_UNLIMITED = "invoices.discount_unlimited"  # above it: owner
    INVOICES_VOID = "invoices.void"
    PAYMENTS_TAKE = "payments.take"
    # A refund is two people and two steps (MONEY-RULES 14, 39): the desk asks, the company
    # reviewer approves, the desk pays out. Three rights, because they are three acts, and no
    # refund row exists without an approved request behind it.
    PAYMENTS_REFUND_REQUEST = "payments.refund_request"  # ask for the money back
    PAYMENTS_REFUND_APPROVE = "payments.refund_approve"  # decide it: مراجع الشركات
    PAYMENTS_REFUND_EXECUTE = "payments.refund_execute"  # pay it out at the desk
    INSTALLMENTS_MANAGE = "installments.manage"  # set or replace a part-payment plan
    SHIFTS_MANAGE = "shifts.manage"  # open and close your own shift
    SHIFTS_REVIEW = "shifts.review"
    # Money on your own shift only (MONEY-RULES 38). Holding it narrows every money list to the
    # cashier's own shifts: the payments they took, the shifts they opened, and the invoices their
    # shift can act on (one that still owes something, one of their own shift, one their hand is
    # on). A patient's own file is not narrowed - the balance beside it is whole - and company
    # money (approvals, claims) is branch money, not drawer money. Reception holds it, so a
    # cashier never lands on the whole branch's takings on day one; the manager, the owner and the
    # company reviewer do not, and a branch that wants its cashiers to see the branch's money takes
    # it away in Settings.
    MONEY_OWN_SHIFT = "money.own_shift"
    # Editing an existing money amount or the insurance part of one (Youssef, 6 Dec). Held by the
    # owner (everything), the branch manager and the company reviewer; everyone else reads.
    MONEY_EDIT = "money.edit"
    PRICING_MANAGE = "pricing.manage"
    # The reports screen (slice: reports). Its own right, not a side effect of invoices.read:
    # a report is a period view over money, and who may read it is decided here.
    REPORTS_READ = "reports.read"
    # Read the price book (slice: price list). Owner and accountant see it whole; reception and
    # the doctor need a price to quote a patient; a branch manager sees their own branches only,
    # which is what spec 03 protects (the consolidated book, not their own branch's prices).
    PRICING_READ = "pricing.read"
    # Contracted companies (MONEY-RULES 23-26). Company price rows need COMPANY_PRICES_MANAGE
    # (owner and branch manager); the cash list stays PRICING_MANAGE (owner only, rule 21).
    COMPANIES_READ = "companies.read"  # full record: contact and contract terms
    COMPANIES_PICK = "companies.pick"  # id and name of active companies, for registration
    COMPANIES_MANAGE = "companies.manage"  # create and edit company records
    COMPANY_PRICES_MANAGE = "companies.prices.manage"  # add rows to a company price list
    # Dental chart (spec 04). Completing a procedure and writing a plan are permissions the doctor
    # role holds by default; the service checks the permission alone, so a grant works and an
    # owner account is not special.
    CHART_READ = "chart.read"
    CHART_WRITE = "chart.write"  # record a procedure on a tooth, set a tooth's state
    CHART_COMPLETE = "chart.complete"  # planned -> in progress / completed; the clinician's call
    # Taking a completion back is the money side of the same act, so it is its own right and
    # grantable to the desk that owns the money (Youssef, 8 Dec).
    CHART_UNCOMPLETE = "chart.uncomplete"
    # Undoing a completed procedure (spec 04, 07; MONEY-RULES 37). Four rows, because the spec
    # splits the act in two: 04 says the doctor has no undo by default and the request goes to
    # reception then the manager, while 03 says the doctor accepts or rejects it. Asking, the
    # money decision (a manager's) and the clinical confirmation (the completing doctor's) are
    # therefore separate, and the owner can hand one named doctor the direct path from Settings.
    CHART_UNDO_REQUEST = "chart.undo_request"  # ask to undo a completed procedure
    CHART_UNDO_APPROVE = "chart.undo_approve"  # decide a clinician's request: the money side
    CHART_UNDO_CONFIRM = "chart.undo_confirm"  # answer a reception request: the clinical fact
    CHART_UNDO_DIRECT = "chart.undo_direct"  # undo at once, no request; owner, grantable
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
    # The CRM (docs/spec/crm.md). The call centre logs calls, moderation logs the written
    # channels, and either may take a complaint; the manager and the owner hold all three. They
    # are capabilities, not roles: one person is given one on the staff screen, because the
    # difference is which channel they answer, not which job they do.
    CRM_CALL_CENTRE = "crm.callcentre"  # log a call
    CRM_MODERATION = "crm.moderation"  # log a WhatsApp, page or social message
    CRM_COMPLAINT_MANAGE = "crm.complaint_manage"  # raise, handle and close a complaint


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

# Reception's rights, named once because the company reviewer holds them too (Youssef, 7 Dec).
# The matrix below gives the reviewer this set less _REVIEWER_WITHHELD, with his own rights on top.
_RECEPTION_PERMISSIONS = frozenset(
    {
        P.BRANCHES_READ,
        P.PATIENTS_READ,
        P.PATIENTS_WRITE,
        P.APPOINTMENTS_READ,
        P.APPOINTMENTS_WRITE,
        P.INVOICES_READ,
        P.INVOICES_WRITE,
        P.PAYMENTS_TAKE,
        # The desk asks for the money back and pays it out; it never approves it (rule 14).
        P.PAYMENTS_REFUND_REQUEST,
        P.PAYMENTS_REFUND_EXECUTE,
        P.INSTALLMENTS_MANAGE,
        P.SHIFTS_MANAGE,
        # A cashier's screens answer for the drawer they stood behind (MONEY-RULES 38).
        P.MONEY_OWN_SHIFT,
        P.PRICING_READ,
        P.COMPANIES_PICK,
        P.CHART_READ,
        P.CHART_UNDO_REQUEST,
        P.PLANS_READ,
        P.PLANS_ACCEPT,
        P.APPROVALS_REQUEST,
        P.APPROVALS_READ,
    }
)

# The company reviewer holds reception's set whole (Youssef, 7 Dec: "no exception"), including the
# two asks he also answers - an approval request and a refund request - so the reviewer can raise
# and decide the same thing. That is his decision, not an oversight: the desk and the review sit on
# one desk at Aljawhara.
#
# One flag of reception's is withheld, on purpose, and it stays withheld: money.own_shift. It
# narrows every money list to the shifts the person opened (MONEY-RULES 38). The reviewer opens
# none, so holding it would leave him answering refunds he cannot see - the queue comes back empty
# and seven rule-14/16 tests fail on exactly that. Without the flag his money lists are the
# branch's, and that is the point: every shift's money in front of him is what makes him
# answerable for all of them. Do not add the flag to this role, and do not write an exemption
# inside the narrowing instead: the withheld flag is the grant.
_REVIEWER_WITHHELD = frozenset({P.MONEY_OWN_SHIFT})

ROLE_MATRIX: dict[str, frozenset[str]] = {
    RoleCode.OWNER: ALL_PERMISSIONS,
    RoleCode.BRANCH_MANAGER: frozenset(
        {
            P.BRANCHES_READ,
            P.AUDIT_READ,
            P.STAFF_MANAGE,
            P.SCHEDULE_MANAGE,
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
            P.PAYMENTS_REFUND_REQUEST,
            P.PAYMENTS_REFUND_EXECUTE,
            P.INSTALLMENTS_MANAGE,
            P.SHIFTS_MANAGE,
            P.SHIFTS_REVIEW,
            P.MONEY_EDIT,
            P.REPORTS_READ,
            P.COMPANIES_READ,
            P.COMPANIES_PICK,
            P.COMPANIES_MANAGE,
            P.COMPANY_PRICES_MANAGE,
            P.PRICING_READ,
            P.CHART_READ,
            P.CHART_WRITE,
            P.CHART_UNCOMPLETE,
            P.CHART_UNDO_REQUEST,
            P.CHART_UNDO_APPROVE,
            P.PLANS_READ,
            P.PLANS_ACCEPT,
            P.APPROVALS_REQUEST,
            P.APPROVALS_READ,
            P.CRM_CALL_CENTRE,
            P.CRM_MODERATION,
            P.CRM_COMPLAINT_MANAGE,
        }
    ),
    RoleCode.DOCTOR: frozenset(
        {
            P.BRANCHES_READ,
            P.PRICING_READ,
            P.PATIENTS_READ,
            P.PATIENTS_WRITE,
            P.PATIENTS_MEDICAL,
            P.APPOINTMENTS_READ,
            P.APPOINTMENTS_COMPLETE,
            P.CHART_READ,
            P.CHART_WRITE,
            P.CHART_COMPLETE,
            P.CHART_UNDO_REQUEST,
            P.CHART_UNDO_CONFIRM,
            P.PLANS_READ,
            P.PLANS_WRITE,
            P.APPROVALS_READ,
        }
    ),
    RoleCode.RECEPTION: _RECEPTION_PERMISSIONS,
    RoleCode.ACCOUNTANT: frozenset(
        {
            P.BRANCHES_READ,
            P.PATIENTS_READ,
            P.INVOICES_READ,
            P.INSTALLMENTS_MANAGE,
            P.SHIFTS_MANAGE,
            P.SHIFTS_REVIEW,
            P.PRICING_READ,
            P.REPORTS_READ,
            P.COMPANIES_READ,
            P.COMPANIES_PICK,
            P.APPROVALS_READ,
            P.CLAIMS_READ,
            P.CLAIMS_MANAGE,
            # The accountant sees the chart, writes on it, completes from it and takes a completion
            # back (Youssef, 8 Dec): "give him the permission to see and read everything normally
            # and to edit normally", and "خليه يكمل كمان" at 07:53. He prices on the recorded
            # doctor's grade and has none of his own, so a row with no doctor refuses him with
            # doctor_required, the same as the owner.
            P.CHART_READ,
            P.CHART_WRITE,
            P.CHART_COMPLETE,
            P.CHART_UNCOMPLETE,
        }
    ),
    RoleCode.WAREHOUSE: frozenset({P.BRANCHES_READ}),
    RoleCode.HR: frozenset({P.BRANCHES_READ, P.STAFF_MANAGE}),
    # The reviewer's own rights - the approval queue he answers, the company's contract terms, the
    # month's claims, the refund decision and the money edit - plus reception's set whole: he
    # registers and edits patients, books and changes appointments and takes the money at the desk
    # the way reception does (Youssef, 7 Dec).
    #
    # The approval side stays one person, and that is his decision (Youssef, 7 Dec): the reviewer
    # may raise the request he answers, and nobody stands between the request and its answer. The
    # asymmetry was raised and it was answered - do not add a guard for it later.
    RoleCode.INSURANCE_AUDITOR: (
        frozenset(
            {
                P.BRANCHES_READ,
                P.COMPANIES_READ,
                P.COMPANIES_PICK,
                P.APPROVALS_READ,
                P.APPROVALS_DECIDE,
                P.PAYMENTS_REFUND_APPROVE,
                P.CLAIMS_READ,
                P.MONEY_EDIT,
            }
        )
        | (_RECEPTION_PERMISSIONS - _REVIEWER_WITHHELD)
        # The un-complete (Youssef, 7 Dec): he finishes a procedure and takes one back in one step,
        # with no second approval - the reversal line sits beside the original, nothing is deleted,
        # and who and when are recorded. Reception does not hold these three, so they are named
        # here rather than coming in with its set. The two rules that still refuse him are in
        # apps/chart/services.py: too old, and a line the payer has already been asked for.
        | {P.CHART_WRITE, P.CHART_COMPLETE, P.CHART_UNCOMPLETE, P.CHART_UNDO_DIRECT}
    ),
}


# The roles spec 03-roles names. They are seeded, editable (the owner role excepted) and cannot be
# deleted; a role the owner creates is none of those.
SYSTEM_ROLE_CODES = frozenset(RoleCode.values)

# What the Settings screen shows: the modules of the system, in reading order, and the permissions
# of each with their two labels. Every permission appears exactly once (a test holds that).
PERMISSION_CATALOGUE: tuple[tuple[str, str, tuple[tuple[str, str, str], ...]], ...] = (
    (
        "الفروع",
        "Branches",
        (
            (P.BRANCHES_READ, "عرض الفروع", "See branches"),
            (P.BRANCHES_MANAGE, "إدارة الفروع", "Manage branches"),
        ),
    ),
    (
        "الأمان والصلاحيات",
        "Security and permissions",
        (
            (P.ROLES_MANAGE, "إدارة الأدوار والصلاحيات", "Manage roles and permissions"),
            (P.STAFF_MANAGE, "إضافة الموظفين وكلمات المرور", "Add staff and reset passwords"),
            (P.AUDIT_READ, "عرض سجل التدقيق", "Read the audit log"),
        ),
    ),
    (
        "المرضى",
        "Patients",
        (
            (P.PATIENTS_READ, "عرض المرضى", "See patients"),
            (P.PATIENTS_WRITE, "تسجيل وتعديل المرضى", "Register and edit patients"),
            (P.PATIENTS_DELETE, "حذف مريض", "Delete a patient"),
            (P.PATIENTS_MEDICAL, "الملف الطبي", "The medical file"),
        ),
    ),
    (
        "المواعيد",
        "Appointments",
        (
            (P.APPOINTMENTS_READ, "عرض المواعيد", "See appointments"),
            (P.APPOINTMENTS_WRITE, "حجز وتعديل المواعيد", "Book and change appointments"),
            (P.APPOINTMENTS_COMPLETE, "دخول الكرسي وإنهاء الزيارة", "In chair and done"),
            (P.SCHEDULE_MANAGE, "ساعات العمل وجدول الدكاترة", "Hours and the doctors' week"),
        ),
    ),
    (
        "الفواتير والمدفوعات",
        "Invoices and payments",
        (
            (P.INVOICES_READ, "عرض الفواتير", "See invoices"),
            (P.INVOICES_WRITE, "إنشاء الفواتير وإصدارها", "Create and issue invoices"),
            (P.INVOICES_DISCOUNT, "خصم في حدود المدير", "Discount up to the manager limit"),
            (P.INVOICES_DISCOUNT_UNLIMITED, "خصم بلا حد", "Unlimited discount"),
            (P.INVOICES_VOID, "إلغاء فاتورة", "Void an invoice"),
            (P.PAYMENTS_TAKE, "تحصيل دفعة", "Take a payment"),
            (P.PAYMENTS_REFUND_REQUEST, "طلب استرداد", "Ask for a refund"),
            (P.PAYMENTS_REFUND_APPROVE, "الموافقة على استرداد", "Approve a refund"),
            (P.PAYMENTS_REFUND_EXECUTE, "صرف الاسترداد", "Pay a refund out"),
            (P.INSTALLMENTS_MANAGE, "تقسيط المتبقي", "Set an installment plan"),
        ),
    ),
    (
        "الشفتات",
        "Shifts",
        (
            (P.SHIFTS_MANAGE, "فتح وإغلاق الشفت", "Open and close a shift"),
            (P.SHIFTS_REVIEW, "مراجعة الشفتات", "Review shifts"),
            (P.MONEY_OWN_SHIFT, "المال على شفتي فقط", "Only my own shift's money"),
            (P.MONEY_EDIT, "تعديل المبالغ", "Edit money amounts"),
        ),
    ),
    (
        "الأسعار",
        "Pricing",
        (
            (P.PRICING_READ, "عرض قوائم الأسعار", "See the price lists"),
            (P.PRICING_MANAGE, "إدارة قوائم الأسعار", "Manage the price lists"),
        ),
    ),
    (
        "التقارير",
        "Reports",
        ((P.REPORTS_READ, "عرض التقارير", "See reports"),),
    ),
    (
        "الشركات والتأمين",
        "Companies and insurance",
        (
            (P.COMPANIES_READ, "عرض الشركات", "See companies"),
            (P.COMPANIES_PICK, "اختيار شركة", "Pick a company"),
            (P.COMPANIES_MANAGE, "إدارة الشركات", "Manage companies"),
            (P.COMPANY_PRICES_MANAGE, "قوائم أسعار الشركات", "Company price lists"),
            (P.APPROVALS_REQUEST, "طلب موافقة", "Ask for an approval"),
            (P.APPROVALS_READ, "عرض الموافقات", "See approvals"),
            (P.APPROVALS_DECIDE, "الرد على الموافقة", "Answer an approval"),
            (P.CLAIMS_READ, "عرض المطالبات", "See claims"),
            (P.CLAIMS_MANAGE, "إدارة مطالبات الشهر", "Manage the month's claims"),
        ),
    ),
    (
        "الشارت وخطط العلاج",
        "Chart and treatment plans",
        (
            (P.CHART_READ, "عرض الشارت", "See the chart"),
            (P.CHART_WRITE, "تسجيل إجراء", "Record a procedure"),
            (P.CHART_COMPLETE, "إنهاء إجراء", "Complete a procedure"),
            (P.CHART_UNCOMPLETE, "الرجوع عن إكمال إجراء", "Take a completion back"),
            (P.CHART_UNDO_REQUEST, "طلب تراجع عن إكمال", "Ask to undo a completion"),
            (P.CHART_UNDO_APPROVE, "اعتماد تراجع (الفلوس)", "Approve an undo: the money"),
            (P.CHART_UNDO_CONFIRM, "تأكيد تراجع (طبي)", "Confirm an undo: the clinical fact"),
            (P.CHART_UNDO_DIRECT, "تراجع مباشر عن إكمال", "Undo a completion directly"),
            (P.PLANS_READ, "عرض الخطط", "See plans"),
            (P.PLANS_WRITE, "كتابة خطة", "Write a plan"),
            (P.PLANS_ACCEPT, "تسجيل موافقة المريض", "Record the patient's consent"),
        ),
    ),
    (
        "الكول سنتر والشكاوى",
        "Call centre and complaints",
        (
            (P.CRM_CALL_CENTRE, "تسجيل مكالمة", "Log a call"),
            (
                P.CRM_MODERATION,
                "تسجيل رسالة واتساب أو صفحة",
                "Log a WhatsApp, page or social message",
            ),
            (P.CRM_COMPLAINT_MANAGE, "تسجيل ومتابعة الشكاوى", "Raise and handle complaints"),
        ),
    ),
)


def catalogue() -> list[dict]:
    """The permission catalogue the Settings screen renders, grouped by module."""
    return [
        {
            "module_ar": name_ar,
            "module_en": name_en,
            "permissions": [
                {"codename": codename, "name_ar": label_ar, "name_en": label_en}
                for codename, label_ar, label_en in permissions
            ],
        }
        for name_ar, name_en, permissions in PERMISSION_CATALOGUE
    ]
