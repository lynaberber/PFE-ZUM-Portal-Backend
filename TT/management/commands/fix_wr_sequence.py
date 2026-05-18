"""
Management command: fix_wr_sequence
------------------------------------
Backfills missing sequence_number for existing WR plans.
The number is GLOBAL per year: WR-2026-001, WR-2026-002 ...
"""
from django.core.management.base import BaseCommand
from TT.models import TT


class Command(BaseCommand):
    help = 'Fix missing sequence_number for all WR plans (global per year)'

    def handle(self, *args, **options):
        years = TT.objects.dates('created_at', 'year')
        total_fixed = 0

        for year_date in years:
            year = year_date.year
            self.stdout.write(f'\nProcessing year {year}...')

            all_plans = TT.objects.filter(
                created_at__year=year
            ).order_by('created_at', 'id')

            plans_with_seq = list(
                all_plans.exclude(sequence_number__isnull=True)
                .values_list('sequence_number', flat=True)
            )
            max_existing = max(plans_with_seq) if plans_with_seq else 0

            plans_without_seq = all_plans.filter(sequence_number__isnull=True)
            count = plans_without_seq.count()

            if count == 0:
                self.stdout.write('  All plans already have sequence numbers.')
                continue

            self.stdout.write(
                f'  Found {count} plans without sequence_number (starting from {max_existing + 1})'
            )

            next_seq = max_existing + 1
            for plan in plans_without_seq:
                full_name = f"{(plan.user.firstname or '').strip()} {(plan.user.lastname or '').strip()}".strip()
                if not full_name:
                    full_name = str(plan.user)

                plan.sequence_number = next_seq
                plan.save(update_fields=['sequence_number'])
                self.stdout.write(
                    f'  -> TT #{plan.id} ({full_name}) assigned WR-{year}-{str(next_seq).zfill(3)}'
                )
                next_seq += 1
                total_fixed += 1

        self.stdout.write(f'\nDone. Total fixed: {total_fixed} plan(s).')
