"""The demo centre's people, its patients and the shape of a working day, as data.

Names are Alexandria's own family names and districts, so a demo screen reads like the branch he
runs instead of like lorem ipsum. Nothing here is a real person. Every account is
EMP-<branch>-<slot> and every patient carries source="DEMO-CENTRE"; those two marks are what lets
`seed_demo_centre --purge` take exactly these rows away again.

Demo data only. Nothing in this module is read by the running application.
"""

from __future__ import annotations

BRANCHES = ("MI", "SM", "NS", "WD", "AG", "HV")

# Slot -> role code. One holder of every role in every branch, plus three doctors so a branch's day
# view has more than one column and its counter has people sitting in it. The owner is not here:
# he is one person over all six branches and he already has an account.
ROLES: dict[str, str] = {
    "REC": "reception",
    "MGR": "branch_manager",
    "ACC": "accountant",
    "WHS": "warehouse",
    "HR": "hr",
    "REV": "insurance_auditor",
    "DOC1": "doctor",
    "DOC2": "doctor",
    "DOC3": "doctor",
}
DOCTOR_SLOTS = ("DOC1", "DOC2", "DOC3")

# (slot, full name) per branch. The reception, the manager, the accountant, the storekeeper, the
# HR person, the company reviewer and three doctors: fifty-four people, every branch staffed.
NAMES: dict[str, dict[str, str]] = {
    "MI": {
        "REC": "منى عبد الله",
        "MGR": "كريم سامي",
        "ACC": "هبة محمود",
        "WHS": "عمرو الشاذلي",
        "HR": "نهال عبد العظيم",
        "REV": "نادر فاروق",
        "DOC1": "د. أحمد سمير",
        "DOC2": "د. سلمى حسن",
        "DOC3": "د. محمود عبد الله",
    },
    "SM": {
        "REC": "شيماء رفعت",
        "MGR": "طارق عبد المنعم",
        "ACC": "مينا عادل",
        "WHS": "سيد الغريب",
        "HR": "دعاء الشربيني",
        "REV": "سامح زكي",
        "DOC1": "د. رانيا خالد",
        "DOC2": "د. محمد الششتاوي",
        "DOC3": "د. دعاء إبراهيم",
    },
    "NS": {
        "REC": "إيمان السيد",
        "MGR": "هشام عبد اللطيف",
        "ACC": "بطرس فايز",
        "WHS": "محمود الجندي",
        "HR": "أميرة بدوي",
        "REV": "وليد شعبان",
        "DOC1": "د. عمر فاروق",
        "DOC2": "د. إيمان صبري",
        "DOC3": "د. طارق منير",
    },
    "WD": {
        "REC": "أسماء جمال",
        "MGR": "عبد الرحمن يونس",
        "ACC": "كيرلس سمير",
        "WHS": "رجب أبو زيد",
        "HR": "سارة الحلواني",
        "REV": "مصطفى الحناوي",
        "DOC1": "د. سارة عادل",
        "DOC2": "د. ياسر عبد الحميد",
        "DOC3": "د. منى شعبان",
    },
    "AG": {
        "REC": "فاطمة الزهراء عاطف",
        "MGR": "سامي الشامي",
        "ACC": "مينا مجدي",
        "WHS": "حسن أبو الخير",
        "HR": "نورهان فتحي",
        "REV": "أشرف الديب",
        "DOC1": "د. حسام الدين فتحي",
        "DOC2": "د. آية مصطفى",
        "DOC3": "د. كريم رشدي",
    },
    "HV": {
        "REC": "ياسمين قدري",
        "MGR": "محمد العشري",
        "ACC": "جرجس نبيل",
        "WHS": "عادل الحمصاني",
        "HR": "مي عبد السلام",
        "REV": "عمرو الشامي",
        "DOC1": "د. نور الهدى سامي",
        "DOC2": "د. مصطفى سيد",
        "DOC3": "د. هبة مجدي",
    },
}

# Patients are built from these, branch by branch with a different offset, so two branches never
# show the same forty faces and no name is typed out 240 times.
FIRST_NAMES = (
    "نورهان",
    "محمود",
    "سلمى",
    "أحمد",
    "مريم",
    "كريم",
    "هبة",
    "يوسف",
    "دينا",
    "عمر",
    "رانيا",
    "طارق",
    "مي",
    "حسام",
    "أمنية",
    "شريف",
    "فاطمة",
    "مصطفى",
    "ياسمين",
    "إبراهيم",
    "هالة",
    "علاء",
    "نسرين",
    "شادي",
)
GENDERS = tuple("female" if i % 2 == 0 else "male" for i in range(len(FIRST_NAMES)))
FAMILY_NAMES = (
    "عبد الله",
    "سيد",
    "حسن",
    "فؤاد",
    "محمود",
    "الشربيني",
    "الجندي",
    "الحلواني",
    "الششتاوي",
    "أبو زيد",
    "الديب",
    "الحناوي",
    "عبد العظيم",
    "الشامي",
    "بدوي",
    "الغريب",
    "قدري",
    "العشري",
    "الحمصاني",
    "عبد السلام",
    "منير",
    "رشدي",
    "صبري",
    "عاطف",
)
# Districts the centre's patients come from: Alexandria, not a placeholder.
AREAS = (
    "سموحة",
    "سيدي جابر",
    "المندرة",
    "كليوباترا",
    "محرم بك",
    "العجمي",
    "الورديان",
    "المعمورة",
    "سبورتنج",
    "رشدي",
    "باكوس",
    "السيوف",
)
BIRTH_YEARS = tuple(range(1958, 2021, 3))

# One branch's working day, in the shape a real one has: the morning fills up, the afternoon is
# quieter, a few never come, and the last two hours are the evening rush the centre is open for.
# (doctor slot index, hour, minute, minutes, status, reason)
VISITS = (
    (0, 9, 0, 30, "done", "كشف"),
    (0, 9, 30, 45, "done", "حشو"),
    (0, 10, 30, 30, "arrived", "كشف"),
    (0, 11, 0, 60, "progress", "علاج عصب"),
    (0, 12, 0, 30, "booked", "متابعة"),
    (0, 13, 0, 30, "noshow", "كشف"),
    (0, 17, 0, 30, "confirmed", "تنظيف جير"),
    (0, 19, 30, 45, "booked", "تاج"),
    (0, 21, 0, 30, "confirmed", "كشف"),
    (0, 22, 0, 30, "booked", "متابعة"),
    (1, 9, 0, 30, "done", "كشف"),
    (1, 9, 45, 60, "done", "حشو"),
    (1, 11, 30, 30, "postponed", "خلع"),
    (1, 12, 30, 45, "done", "تنظيف جير"),
    (1, 18, 0, 45, "booked", "علاج عصب"),
    (1, 20, 0, 30, "confirmed", "كشف"),
    (1, 22, 15, 30, "booked", "متابعة"),
    (2, 9, 30, 30, "confirmed", "كشف"),
    (2, 10, 30, 45, "arrived", "حشو"),
    (2, 11, 30, 30, "progress", "خلع"),
    (2, 19, 0, 30, "booked", "تنظيف جير"),
    (2, 20, 30, 60, "confirmed", "تاج"),
    (2, 22, 30, 15, "booked", "كشف"),
)
# The cancellations sit on top of the day, the way seed_demo_day counts them: a person reading the
# screen sees the live visits and the cancellations beside that number.
CANCELLED_VISITS = (
    (1, 15, 0, 30, "cancelled", "كشف"),
    (2, 16, 0, 30, "cancelled", "متابعة"),
)

# The days before today, so the reports and the drawer have history: (days back, visits)
HISTORY_DAYS = (1, 2, 3, 5, 6)
HISTORY_VISITS = (
    (0, 10, 0, 30, "done", "كشف"),
    (0, 11, 0, 45, "done", "حشو"),
    (1, 10, 30, 30, "done", "كشف"),
    (1, 12, 0, 30, "noshow", "كشف"),
    (1, 18, 0, 30, "done", "تنظيف جير"),
    (2, 9, 30, 30, "done", "كشف"),
    (2, 20, 0, 45, "done", "تاج"),
)

# The chart on today's finished visits, one row per visit in the order they finished:
# (procedure code, tooth, dentition, surface, status). Codes are the seeded catalogue's, which is
# what makes a completion priceable. The second visit is still in progress, so the tooth view keeps
# that colour, and the last completed one is the bill the desk has not issued yet.
CHART = (
    ("COMP", "16", "permanent", "occlusal", "completed"),
    ("RCT", "26", "permanent", "whole", "in_progress"),
    ("SCALE", "11", "permanent", "whole", "completed"),
    ("CROWN-ZR", "36", "permanent", "whole", "completed"),
    ("EXT", "48", "permanent", "whole", "completed"),
)

# How the reviewer's queue is filled: one request per state he can find it in.
APPROVALS = (
    ("waiting", "COMP", "14"),
    ("approved", "CROWN-ZR", "24"),
    ("partial", "RCT", "25"),
    ("rejected", "EXT", "38"),
    ("cancelled", "COMP", "46"),
    ("reversed_after_sent", "CROWN-ZR", "35"),
)
# Percent of the price the company takes, per state. 100 is a full approval, 0 is a rejection.
# What happens to each bill the completions issue, in order: paid in full at the desk, paid across
# two methods, and issued with the money still owed. A completion bills itself the moment its price
# is frozen, so a bill that is still a draft cannot come from one - the desk would have to build it
# by hand, and the demo does not put a hand-built bill in front of him.
BILL_STATES = ("paid", "split", "unpaid")
APPROVAL_PERCENT_BP = {"approved": 10_000, "partial": 6_000, "rejected": 0}
# A rejection is the one answer the reviewer cannot give without the company's reason.
APPROVAL_REASONS = {"rejected": "الشركة رفضت الإجراء: خارج بنود التغطية"}

REFUND_REASONS = (
    "دفع مرتين بالغلط",
    "الإجراء اتلغى بعد الدفع",
    "المريض مشي قبل ما يبدأ",
    "تحصيل زيادة في الكاش",
    "الشركة رفضت الإجراء",
)
