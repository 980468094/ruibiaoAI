from django.apps import AppConfig


class CreditLibraryConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "credit_library"
    verbose_name = "企业资信库"

    def ready(self):
        # 确保信号注册
        from . import signals  # noqa
