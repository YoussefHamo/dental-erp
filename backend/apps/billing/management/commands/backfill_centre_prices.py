"""The centre twin of a company price, so every branch can price that company's patients.

His companies are price-list: they are priced from their own rows and never from the cash list
(MONEY-RULES 25), and a branch with no row of its own charges the centre row (MONEY-RULES 4). A
company priced on one branch and nowhere at the centre leaves every other branch unable to price
its patients at all: no completion, no bill, and no approval worth answering.

So this copies each branch-level company price to the centre at the same amount and the same
date. Insert only, by design: a price is never edited and never deleted (MONEY-RULES 4). A key
that already has a centre row is left exactly as it is, whatever its amount, and a key whose
branch rows disagree on the amount is not guessed at - it is reported and skipped, because only
the owner can say which amount is the centre's.
"""

from __future__ import annotations

from collections import defaultdict

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.billing.models import ProcedurePrice
from apps.billing.services import pricing
from apps.core.models import User


def _money(amount_pt: int) -> str:
    """Piasters as pounds, without a float anywhere near money (the billing guard scans for one)."""
    egp, piasters = divmod(amount_pt, 100)
    return f"{egp}.{piasters:02d}"


class Command(BaseCommand):
    help = "Copy each branch-level company price to the centre row (branch NULL). Inserts only."

    def add_arguments(self, parser):
        parser.add_argument(
            "--as",
            dest="actor",
            help="Employee id of the owner whose name the audit rows carry.",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Report what would be added and write nothing.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        actor = self._owner(options.get("actor"))
        dry_run = options["dry_run"]
        self.stdout.write(f"Audit rows name {actor.employee_id} ({actor.full_name}).")
        if dry_run:
            self.stdout.write("Dry run: nothing will be written.")

        rows = (
            ProcedurePrice.objects.filter(
                company__isnull=False,
                company__kind="price_list",
                # A company he deleted by hand keeps its rows, and a run must not abort on them:
                # pricing.add_price looks the company up among the live ones and refuses a
                # stranger, so the row is left out here rather than raising halfway through.
                company__is_deleted=False,
                branch__isnull=False,
            )
            .select_related("company", "procedure", "grade", "branch")
            .order_by("branch_id", "procedure_id", "grade_id", "effective_from", "id")
        )
        # One key is one row identity: company, procedure, grade and the day the price starts.
        # The date belongs in it because a price is a dated row, and a change is a new one.
        by_key: dict[tuple, list[ProcedurePrice]] = defaultdict(list)
        for row in rows:
            by_key[(row.company_id, row.procedure_id, row.grade_id, row.effective_from)].append(row)

        added: dict[str, int] = defaultdict(int)
        skipped: dict[str, int] = defaultdict(int)
        conflicts: list[tuple[ProcedurePrice, list[ProcedurePrice]]] = []
        for key, branch_rows in by_key.items():
            company_id, procedure_id, grade_id, effective_from = key
            amounts = {row.amount_pt for row in branch_rows}
            if len(amounts) > 1:
                conflicts.append((branch_rows[0], branch_rows))
                continue
            already = ProcedurePrice.all_objects.filter(
                company_id=company_id,
                procedure_id=procedure_id,
                grade_id=grade_id,
                branch__isnull=True,
                effective_from=effective_from,
            ).exists()
            if already:
                # His centre price, whatever its amount: the command never overwrites a price.
                skipped[branch_rows[0].company.name] += 1
                continue
            if not dry_run:
                pricing.add_price(
                    user=actor,
                    procedure_id=procedure_id,
                    branch_id=None,
                    grade_code=branch_rows[0].grade.code,
                    amount_pt=branch_rows[0].amount_pt,
                    effective_from=effective_from,
                    company_id=company_id,
                )
            added[branch_rows[0].company.name] += 1

        for name in sorted(set(added) | set(skipped)):
            self.stdout.write(
                f"{name}: added {added.get(name, 0)} centre rows, "
                f"skipped {skipped.get(name, 0)} (a centre row already exists)"
            )
        if conflicts:
            self.stdout.write(
                f"{len(conflicts)} keys skipped: the branches disagree on the amount, so the "
                "centre's is the owner's call."
            )
            for row, branch_rows in conflicts:
                told = ", ".join(
                    f"{r.branch.code} {_money(r.amount_pt)}"
                    for r in sorted(branch_rows, key=lambda r: r.branch_id)
                )
                self.stdout.write(
                    f"  {row.company.name} / {row.procedure.code} / {row.grade.code} / "
                    f"{row.effective_from}: {told}"
                )
        verb = "would add" if dry_run else "added"
        self.stdout.write(
            f"done: {verb} {sum(added.values())} centre rows, skipped {sum(skipped.values())}"
        )

    @staticmethod
    def _owner(employee_id: str | None) -> User:
        """The person the audit log names. A centre price is the owner's alone (MONEY-RULES 4)."""
        owners = User.objects.filter(role__code="owner", is_active=True)
        if employee_id:
            found = owners.filter(employee_id=employee_id).first()
            if found is None:
                raise CommandError(f"No active owner with employee id {employee_id}.")
            return found
        single = list(owners.order_by("pk")[:2])
        if len(single) != 1:
            raise CommandError("Say which owner these prices belong to with --as <employee id>.")
        return single[0]
