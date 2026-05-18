import os
import django

# Setup Django environment
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'timesheet.settings')
django.setup()

from authentication.models import User

# Update all users to have a Weekly WR Balance of 2
updated_count = User.objects.all().update(ttamount=2.0)
print(f"✅ Successfully updated {updated_count} users to a Weekly WR Balance of 2.0.")
