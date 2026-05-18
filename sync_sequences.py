import os
import django
from django.db.models import F

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'timesheet.settings')
django.setup()

from TT.models import TT
from datetime import datetime

print("Starting sync...")

# Reset all sequences first to ensure clean state
TT.objects.all().update(sequence_number=None)

# Get all years present in the database
years = TT.objects.dates('created_at', 'year')

for year_date in years:
    year = year_date.year
    tts = TT.objects.filter(created_at__year=year).order_by('created_at', 'id')
    for index, tt in enumerate(tts, start=1):
        tt.sequence_number = index
        tt.save()
    print(f"Synced {len(tts)} records for year {year}")

print("Sync complete!")
