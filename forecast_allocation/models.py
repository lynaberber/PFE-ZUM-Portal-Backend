from django.utils import timezone
from django.db import models
from authentication.models import User
from forecast_project.models import ForecastProject, ForecastProjectMember
from django.core.exceptions import ValidationError
# import numpy as np
from datetime import date, timedelta

# Create your models here.

def calculate_working_days(start_date, end_date):
    if not start_date or not end_date:
        return 0
    holidays = {
      (1, 1),   # January 1st
      (3, 20),  # March 20th
      (5, 1),   # May 1st
      (7, 25),  # July 25th
      (12, 17), # December 17th
    }
    day_count=0
    current = start_date
    while current <= end_date:
        is_weekend = current.weekday() >= 5  # 5=Saturday, 6=Sunday
        is_holiday = (current.month, current.day) in holidays
        if not is_weekend and not is_holiday:
            day_count += 1
        current += timedelta(days=1)
    return day_count
class ForecastAllocation(models.Model):
    forecast_project_member = models.ForeignKey(ForecastProjectMember, on_delete=models.CASCADE , related_name='allocations')
    forecast_allocation_percentage = models.FloatField(editable=False)  
    forecast_start_date = models.DateField()
    forecast_end_date = models.DateField()
    forecast_billable_hours = models.FloatField()
    normal_hours = models.FloatField(editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def clean(self):
        errors = {}

        # Project must be Prospect
        if self.forecast_project_member_id:
                member = self.forecast_project_member
                if member.project.status != ForecastProject.STATUS_PROSPECT:
                    errors['forecast_project_member'] = (
                        'Only Forecast Projects with status "Prospect" can be allocated.'
                    )

        if self.forecast_start_date and self.forecast_end_date:
                if self.forecast_end_date < self.forecast_start_date:
                    errors['forecast_end_date'] = (
                        'Forecast End Date must be on or after Forecast Start Date.'
                    )

        if errors:
                raise ValidationError(errors)

    def _compute_normal_hours(self):
        working_days = calculate_working_days(
            self.forecast_start_date,
            self.forecast_end_date
        )
        return round(working_days * 8, 2)

    def _compute_allocation_percentage(self):
        if not self.normal_hours:
            return 0
        return round(
            (float(self.forecast_billable_hours) / float(self.normal_hours)) * 100,
            2
        )


    def save(self, *args, **kwargs):
        if not self.pk:
            self.full_clean()
        self.normal_hours = self._compute_normal_hours()
        self.forecast_allocation_percentage = self._compute_allocation_percentage()
        super().save(*args, **kwargs)

