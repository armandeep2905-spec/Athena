from django.contrib import admin

from .models import (
    Admin,
    Building,
    Course,
    Department,
    EmailOTP,
    Event,
    Floor,
    Institution,
    KnowledgeDocument,
    Reminder,
    Room,
    SignupAuthorization,
    Society,
    SocietyMember,
    Student,
)


@admin.register(EmailOTP)
class EmailOTPAdmin(admin.ModelAdmin):
    list_display = ("email", "purpose", "institution", "created_at", "expires_at", "is_used", "attempts")
    list_filter = ("purpose", "is_used", "institution")
    search_fields = ("email",)
    exclude = ("otp_hash",)
    readonly_fields = ("email", "purpose", "institution", "ip_address", "created_at", "expires_at", "is_used", "verified_at", "attempts")


@admin.register(SignupAuthorization)
class SignupAuthorizationAdmin(admin.ModelAdmin):
    list_display = ("email", "institution", "created_at", "expires_at", "is_used", "used_at")
    list_filter = ("is_used", "institution")
    search_fields = ("email",)
    exclude = ("token_hash",)
    readonly_fields = ("email", "institution", "otp_record", "created_at", "expires_at", "is_used", "used_at")

admin.site.register(Institution)
admin.site.register(Student)
admin.site.register(Admin)
admin.site.register(Department)
admin.site.register(Course)
admin.site.register(Building)
admin.site.register(Floor)
admin.site.register(Room)
admin.site.register(Event)
admin.site.register(KnowledgeDocument)
admin.site.register(Society)
admin.site.register(SocietyMember)
admin.site.register(Reminder)
