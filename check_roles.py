import os
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'timesheet.settings')
django.setup()

from authentication.models import User

users = User.objects.all()
for u in users:
    print(f"User: {u.email}, Role: {u.role.name if u.role else 'NONE'}")
