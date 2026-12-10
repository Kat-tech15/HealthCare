from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import User, Hospital, OTPverification


@admin.register(Hospital)
class HospitalAdmin(admin.ModelAdmin):
    list_display = ('name', 'location', 'paybill_or_till', 'require_upfront_consultation', 'is_active')
    list_filter = ('is_active', 'require_upfront_consultation')
    search_fields = ('name', 'location', 'paybill_or_till')


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    list_display = ('username', 'first_name', 'last_name', 'hospital', 'role', 'is_active')
    list_filter = ('role', 'hospital', 'is_active')
    search_fields = ('username', 'first_name', 'last_name', 'phone')

    # Exposes Hospital, Role, and Phone when editing an existing user in /admin/
    fieldsets = UserAdmin.fieldsets + (
        ('Hospital & Role Assignment', {'fields': ('hospital', 'role', 'phone')}),
    )

    # Exposes Hospital, Role, and Phone when creating a new user in /admin/
    add_fieldsets = UserAdmin.add_fieldsets + (
        ('Hospital & Role Assignment', {'fields': ('hospital', 'role', 'phone')}),
    )


@admin.register(OTPverification)
class OTPverificationAdmin(admin.ModelAdmin):
    list_display = ('phone', 'purpose', 'code', 'is_verified', 'expires_at')
    list_filter = ('purpose', 'is_verified')
