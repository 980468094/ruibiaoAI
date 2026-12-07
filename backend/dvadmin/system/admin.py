from django.contrib import admin
from .models import SystemConfig

# Register your models here.

@admin.register(SystemConfig)
class SystemConfigAdmin(admin.ModelAdmin):
    list_display = ['title', 'key', 'value', 'status']
    list_filter = ['status', 'form_item_type']
    search_fields = ['title', 'key']
    list_editable = ['value', 'status']
