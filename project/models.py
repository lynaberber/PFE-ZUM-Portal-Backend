from django.db import models
from authentication.models import User
from customers.models import Customer
from django.utils import timezone

class ProjectMember(models.Model):
    project = models.ForeignKey(
        'Project',
        on_delete=models.CASCADE,
        related_name='memberships',
    )
    employee = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='project_memberships',
    )
    position = models.CharField(max_length=150, blank=True, default='')

    class Meta:
        unique_together = ('project', 'employee')
        ordering = ['project', 'employee__firstname', 'employee__lastname']
        verbose_name = 'Project Member'
        verbose_name_plural = 'Project Members'

    def __str__(self):
        pos = f" [{self.position}]" if self.position else ""
        return (
            f"{self.employee.firstname} {self.employee.lastname}"
            f" → {self.project.name}{pos}"
        )


class Project(models.Model):
    # -------- Real Project Status --------
    ETAT_ACTIVE    = 'Active'
    ETAT_INACTIVE = 'Inactive'
    STATUS = [
        (ETAT_ACTIVE,    'Active'),
        (ETAT_INACTIVE, 'Inactive')
    ]

    name        = models.CharField(max_length=255, unique=True)
    description = models.CharField(max_length=500)
    status      = models.CharField(max_length=50, choices=STATUS, default=ETAT_ACTIVE)
    starter_at  = models.DateTimeField(null=True)

    project_manager = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='project_manager',
        null=True,
        blank=True,
    )
    scrum_master = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='scrum_master',
        null=True,
        blank=True,
    )
    assigned_to = models.ManyToManyField(
        User,
        through='ProjectMember',
        through_fields=('project', 'employee'),
        related_name='users',
        blank=True,
    )

    end_date     = models.DateField(null=True)
    abbreviation = models.CharField(max_length=10, null=True, default='')
    customer     = models.ForeignKey(
        Customer,
        on_delete=models.CASCADE,
        related_name='customers',
        default='',
    )

    external_pm = models.EmailField(null=True, blank=True)
    external_sm = models.EmailField(null=True, blank=True)

    converted_project_id = models.OneToOneField(
        'forecast_project.ForecastProject',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='converted_real_project',
    )

    @property
    def is_converted(self):
        return self.converted_project_id is not None
    def _compute_status(self) -> str:
        if self.end_date and self.end_date < timezone.now().date():
            return self.ETAT_INACTIVE
        return self.ETAT_ACTIVE
    def save(self, *args, **kwargs):
        self.status=self._compute_status()
        super().save(*args, **kwargs)
    def delete(self, *args, **kwargs):
        if self.converted_project_id_id:  
            try:
                fp = self.converted_project_id 
                fp.status = 'prospect'
                fp.save(update_fields=['status'])
            except Exception:
                pass  
        super().delete(*args, **kwargs)

class ProjectFiles(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE)
    file    = models.FileField(upload_to='uploadFiles', null=True, blank=True, max_length=500)