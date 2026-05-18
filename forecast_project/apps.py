from django.apps import AppConfig


class ForecastProjectConfig(AppConfig):
    name = 'forecast_project'

from django.apps import AppConfig


class ForecastProjectConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'forecast_project'

    def ready(self):
        import forecast_project.signals 
