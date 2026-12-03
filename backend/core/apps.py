from django.apps import AppConfig


class CoreConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'core'

    def ready(self):
        # Connect Anymail webhook signal receivers (delivery tracking + inbound replies).
        from . import email_webhooks  # noqa: F401
        from . import signals  # noqa: F401
        from . import change_history
        change_history.install()
