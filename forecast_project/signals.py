
from django.db.models.signals import post_delete
from django.dispatch import receiver
from project.models import Project


@receiver(post_delete, sender=Project)
def revert_forecast_on_project_delete(sender, instance, **kwargs):
    from forecast_project.models import ForecastProject   

    ForecastProject.objects.filter(
        converted_project=instance,
        status=ForecastProject.STATUS_CONVERTED
    ).update(
        status=ForecastProject.STATUS_PROSPECT,
        converted_project=None
    )