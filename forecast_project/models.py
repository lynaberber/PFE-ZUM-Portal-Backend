from django.db import models
from authentication.models import User
from customers.models import Customer
from project.models import Project
from django.utils import timezone


class ForecastProjectMember(models.Model):
    project  = models.ForeignKey(
        'ForecastProject',
        on_delete=models.CASCADE,
        related_name='memberships',
    )
    employee = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='forecast_memberships',
    )
    position = models.CharField(max_length=150, blank=True, default='')

    class Meta:
        unique_together = ('project', 'employee')
        ordering = ['project', 'employee__firstname', 'employee__lastname']
        verbose_name = 'Forecast Project Member'
        verbose_name_plural = 'Forecast Project Members'

    def __str__(self):
        pos = f" [{self.position}]" if self.position else ""
        return (
            f"{self.employee.firstname} {self.employee.lastname}"
            f" → {self.project.name}{pos}"
        )


class ForecastProject(models.Model):

    STATUS_PROSPECT  = 'prospect'
    STATUS_CONVERTED = 'converted'

    STATUS_CHOICES = [
        (STATUS_PROSPECT,  'Prospect'),
        (STATUS_CONVERTED, 'Converted'),
    ]

    # Basic fields
    name         = models.CharField(max_length=255, unique=True)
    description  = models.CharField(max_length=500)
    abbreviation = models.CharField(max_length=10, null=True, blank=True)

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_PROSPECT,
    )

    # Date fields
    starter_at = models.DateTimeField(null=True, blank=True)
    end_date   = models.DateField(null=True, blank=True)

    # Relations
    customer = models.ForeignKey(
        Customer,
        on_delete=models.CASCADE,
        related_name='forecast_projects',
    )

    project_manager = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='managed_forecasts',
    )

    scrum_master = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='scrum_forecasts',
    )

    assigned_to = models.ManyToManyField(
        User,
        through='ForecastProjectMember',
        through_fields=('project', 'employee'),
        blank=True,
        related_name='assigned_forecasts',
    )
    # ────────────────────────────────────────────────────────────────────────

    converted_project = models.OneToOneField(
        Project,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name='source_forecast',
    )
    external_pm = models.EmailField(null=True, blank=True)
    external_sm = models.EmailField(null=True, blank=True)

    # Timestamps
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Forecast Project'
        verbose_name_plural = 'Forecast Projects'

    def __str__(self):
        return f"{self.name} ({self.get_status_display()})"

    @property
    def is_converted(self):
        return self.status == self.STATUS_CONVERTED and self.converted_project is not None

    def can_convert(self):
        return self.status == self.STATUS_PROSPECT and self.converted_project is None


class ForecastProjectFiles(models.Model):
    """
    Files attached to forecast projects.
    """
    forecast_project = models.ForeignKey(
        ForecastProject,
        on_delete=models.CASCADE,
        related_name='files',
    )
    file = models.FileField(
        upload_to='uploadFiles/forecast_projects/',
        null=True, blank=True,
        max_length=500,
    )
    uploaded_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-uploaded_at']
        verbose_name = 'Forecast Project File'
        verbose_name_plural = 'Forecast Project Files'

    def __str__(self):
        return f"File for {self.forecast_project.name}"

    @property
    def file_size(self):
        if self.file and hasattr(self.file, 'size'):
            return self.file.size
        return None

    @property
    def file_name(self):
        if self.file:
            return self.file.name.split('/')[-1]
        return None