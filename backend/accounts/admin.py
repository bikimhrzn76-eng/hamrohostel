from django.contrib import admin

from .models import Organization, User

admin.site.register(Organization, list_display=("name", "city", "created_at"))
admin.site.register(User, list_display=("phone", "full_name", "role", "organization"), search_fields=("phone", "full_name", "email"))
