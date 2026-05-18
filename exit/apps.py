from django.apps import AppConfig


class ExitConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'exit'

    def ready(self):
        # Automation handled by django_crontab only
        pass