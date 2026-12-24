from django.urls import path, re_path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register(r"institutions", views.InstitutionViewSet, basename="institution")
router.register(r"courses", views.CourseViewSet, basename="course")
router.register(r"faculty", views.FacultyViewSet, basename="faculty")
router.register(r"events", views.EventViewSet, basename="event")
router.register(r"societies", views.SocietyViewSet, basename="society")
router.register(r"map/locations", views.BuildingViewSet, basename="building")
router.register(r"reminders", views.ReminderViewSet, basename="reminder")

urlpatterns = [
    # New multi-step OTP signup endpoints
    re_path(r"^auth/register/send-otp/?$", views.RegisterSendOtpView.as_view(), name="auth-register-send-otp"),
    re_path(r"^auth/register/verify-otp/?$", views.RegisterVerifyOtpView.as_view(), name="auth-register-verify-otp"),
    re_path(r"^auth/register/complete/?$", views.RegisterCompleteView.as_view(), name="auth-register-complete"),
    # Password login & OTP login endpoints
    re_path(r"^auth/login/?$", views.LoginView.as_view(), name="auth-login"),
    re_path(r"^auth/login/send-otp/?$", views.LoginSendOtpView.as_view(), name="auth-login-send-otp"),
    re_path(r"^auth/login/verify-otp/?$", views.LoginVerifyOtpView.as_view(), name="auth-login-verify-otp"),
    # Safe email re-verification for existing unverified accounts
    re_path(r"^auth/verify-email/send-otp/?$", views.EmailReverifySendOtpView.as_view(), name="auth-verify-email-send-otp"),
    re_path(r"^auth/verify-email/confirm/?$", views.EmailReverifyConfirmView.as_view(), name="auth-verify-email-confirm"),
    # Backward-compatible auth endpoints
    re_path(r"^auth/send-otp/?$", views.SendOtpView.as_view(), name="auth-send-otp"),
    re_path(r"^auth/register/?$", views.RegisterView.as_view(), name="auth-register"),
    re_path(r"^auth/reset-password/?$", views.ResetPasswordView.as_view(), name="auth-reset-password"),
    re_path(r"^auth/me/?$", views.ProfileView.as_view(), name="auth-me"),
    re_path(r"^query/?$", views.QueryView.as_view(), name="query"),
] + router.urls
