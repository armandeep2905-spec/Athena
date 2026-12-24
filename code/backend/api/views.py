import logging

from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from rest_framework import permissions, status, viewsets
from rest_framework.authtoken.models import Token
from rest_framework.response import Response
from rest_framework.views import APIView

from core.models import Building, Course, EmailOTP, Event, Faculty, Institution, Reminder, Society, Student
from core.rag_service import get_rag_service

from .otp_service import (
    check_ip_rate_limit,
    check_otp_send_rate_limits,
    consume_signup_authorization,
    create_and_send_otp,
    create_signup_authorization,
    get_client_ip,
    get_otp_setting,
    is_email_in_domain,
    normalize_email,
    verify_and_consume_otp,
)
from .serializers import (
    BuildingSerializer,
    CourseSerializer,
    EmailVerifyConfirmSerializer,
    EmailVerifySendOtpSerializer,
    EventSerializer,
    FacultySerializer,
    InstitutionSerializer,
    LoginSendOtpSerializer,
    LoginSerializer,
    LoginVerifyOtpSerializer,
    ProfileUpdateSerializer,
    QuerySerializer,
    RegisterCompleteSerializer,
    RegisterSendOtpSerializer,
    RegisterSerializer,
    RegisterVerifyOtpSerializer,
    ReminderSerializer,
    ResetPasswordSerializer,
    SendOtpSerializer,
    SocietySerializer,
    UserPublicSerializer,
)

logger = logging.getLogger(__name__)

GENERIC_LOGIN_OTP_MESSAGE = (
    "If an eligible account exists for this email, a verification code has been sent."
)
GENERIC_EMAIL_VERIFY_MESSAGE = (
    "If an unverified student account exists for this email, a verification code has been sent."
)
GENERIC_RESET_OTP_MESSAGE = (
    "If an account exists for this email, a password reset code has been sent."
)


def _otp_response_metadata():
    return {
        "expires_in": get_otp_setting("OTP_EXPIRY_MINUTES", 5) * 60,
        "resend_cooldown": get_otp_setting("OTP_RESEND_COOLDOWN_SECONDS", 60),
    }


def _rate_limit_response(message, retry_after):
    response = Response(
        {"detail": message, "retry_after": retry_after},
        status=status.HTTP_429_TOO_MANY_REQUESTS,
    )
    if retry_after:
        response["Retry-After"] = str(retry_after)
    return response


def _check_user_login_eligibility(user):
    """Verify user is active and has either a verified student profile or admin privileges."""
    if not user.is_active:
        return False, status.HTTP_403_FORBIDDEN, "This account is inactive. Please contact support.", "account_inactive"

    student = getattr(user, "student_profile", None)
    if student is not None:
        if not student.is_verified:
            return (
                False,
                status.HTTP_403_FORBIDDEN,
                "Your email address has not been verified yet. Please verify your email before signing in.",
                "email_not_verified",
            )
        return True, status.HTTP_200_OK, None, None

    admin = getattr(user, "admin_profile", None)
    if admin is not None or user.is_staff or user.is_superuser:
        return True, status.HTTP_200_OK, None, None

    return (
        False,
        status.HTTP_403_FORBIDDEN,
        "No student profile is associated with this account.",
        "profile_missing",
    )


def _get_user_institution(user):
    student = getattr(user, "student_profile", None)
    if student is not None:
        return student.institution
    admin = getattr(user, "admin_profile", None)
    if admin is not None:
        return admin.institution
    return None


def _issue_auth_response(user, http_status=status.HTTP_200_OK):
    """Return the canonical Athena DRF Token + user payload."""
    token, _ = Token.objects.get_or_create(user=user)
    return Response(
        {"token": token.key, "user": UserPublicSerializer(user).data},
        status=http_status,
    )


class RegisterSendOtpView(APIView):
    """
    POST /api/auth/register/send-otp
    Validates institution email domain, checks duplicate accounts, enforces rate limits,
    and sends a 6-digit hashed SIGNUP OTP via SMTP.
    """
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        ip = get_client_ip(request)
        serializer = RegisterSendOtpSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        email = serializer.validated_data["email"]
        institution = serializer.validated_data["institution"]

        allowed, err_msg, retry_after = check_otp_send_rate_limits(
            email, EmailOTP.PURPOSE_SIGNUP, ip
        )
        if not allowed:
            return _rate_limit_response(err_msg, retry_after)

        try:
            create_and_send_otp(
                email=email,
                purpose=EmailOTP.PURPOSE_SIGNUP,
                ip_address=ip,
                institution=institution,
            )
        except Exception:
            return Response(
                {"detail": "Unable to send verification email right now. Please try again shortly."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        return Response(
            {
                "message": "Verification code sent to your institutional email.",
                **_otp_response_metadata(),
            },
            status=status.HTTP_200_OK,
        )


class RegisterVerifyOtpView(APIView):
    """
    POST /api/auth/register/verify-otp
    Verifies a 6-digit SIGNUP OTP atomically and issues a short-lived, single-use
    server-side signup authorization token tied to the email and institution.
    """
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        ip = get_client_ip(request)
        allowed, retry_after = check_ip_rate_limit("verify_otp", ip)
        if not allowed:
            return _rate_limit_response("Too many verification attempts. Please try again later.", retry_after)

        serializer = RegisterVerifyOtpSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        email = serializer.validated_data["email"]
        institution = serializer.validated_data["institution"]
        otp = serializer.validated_data["otp"]

        ok, otp_record, error = verify_and_consume_otp(
            email=email,
            otp=otp,
            purpose=EmailOTP.PURPOSE_SIGNUP,
            institution=institution,
        )
        if not ok:
            status_code, message = error
            return Response({"detail": message}, status=status_code)

        if User.objects.filter(email__iexact=email).exists():
            return Response(
                {"detail": "An account with this institutional email already exists. Please sign in."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        raw_token, expires_in = create_signup_authorization(
            email=email,
            institution=institution,
            otp_record=otp_record,
        )

        return Response(
            {
                "verified": True,
                "signup_token": raw_token,
                "email": email,
                "institution_id": institution.id,
                "expires_in": expires_in,
                "message": "Email verified successfully. Please complete your registration.",
            },
            status=status.HTTP_200_OK,
        )


class RegisterCompleteView(APIView):
    """
    POST /api/auth/register/complete
    Atomically consumes the server-side signup authorization token, creates the Django User
    (hashing password via create_user) and verified Student profile, and issues DRF Token.
    """
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        ip = get_client_ip(request)
        allowed, retry_after = check_ip_rate_limit("register_complete", ip)
        if not allowed:
            return _rate_limit_response("Too many registration attempts. Please try again later.", retry_after)

        serializer = RegisterCompleteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        email = data["email"]
        institution = data["institution"]
        signup_token = data["signup_token"]

        try:
            with transaction.atomic():
                ok, err_msg = consume_signup_authorization(
                    raw_token=signup_token,
                    email=email,
                    institution_id=institution.id,
                )
                if not ok:
                    return Response({"detail": err_msg}, status=status.HTTP_400_BAD_REQUEST)

                if User.objects.filter(email__iexact=email).exists():
                    return Response(
                        {"detail": "An account with this email already exists."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                user = User.objects.create_user(
                    username=email,
                    email=email,
                    password=data["password"],
                    first_name=data["name"],
                )
                Student.objects.create(
                    user=user,
                    institution=institution,
                    name=data["name"],
                    is_verified=True,
                )
        except IntegrityError:
            return Response(
                {"detail": "An account with this email already exists."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return _issue_auth_response(user, status.HTTP_201_CREATED)


class SendOtpView(APIView):
    """
    POST /api/auth/send-otp/ (legacy-compatible dispatcher)
    Enforces purpose separation, institution domain checks, hashing, and rate limits.
    """
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        ip = get_client_ip(request)
        serializer = SendOtpSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"]
        raw_purpose = serializer.validated_data["purpose"]

        if raw_purpose in ("register", "SIGNUP"):
            institution_id = serializer.validated_data.get("institution_id")
            if not institution_id:
                return Response(
                    {"institution_id": ["Institution selection is required for signup OTP."]},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            sub = RegisterSendOtpView()
            return sub.post(request)

        if raw_purpose in ("login", "LOGIN"):
            sub = LoginSendOtpView()
            return sub.post(request)

        # Password reset purpose
        allowed, err_msg, retry_after = check_otp_send_rate_limits(
            email, EmailOTP.PURPOSE_RESET_PASSWORD, ip
        )
        if not allowed:
            return _rate_limit_response(err_msg, retry_after)

        user = User.objects.filter(email__iexact=email).first()
        if user and user.is_active:
            institution = _get_user_institution(user)
            try:
                create_and_send_otp(
                    email=email,
                    purpose=EmailOTP.PURPOSE_RESET_PASSWORD,
                    ip_address=ip,
                    institution=institution,
                )
            except Exception:
                return Response(
                    {"detail": "Unable to send verification email right now. Please try again shortly."},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )

        return Response(
            {
                "message": GENERIC_RESET_OTP_MESSAGE,
                **_otp_response_metadata(),
            },
            status=status.HTTP_200_OK,
        )


class RegisterView(APIView):
    """
    POST /api/auth/register (legacy-compatible endpoint)
    Still strictly enforces mandatory SIGNUP OTP (or signup_token) verification.
    No account can ever be created without verified institutional email ownership.
    """
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        ip = get_client_ip(request)
        allowed, retry_after = check_ip_rate_limit("register_complete", ip)
        if not allowed:
            return _rate_limit_response("Too many registration attempts. Please try again later.", retry_after)

        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        email = data["email"]
        institution = data["institution"]

        try:
            with transaction.atomic():
                if data.get("signup_token"):
                    ok, err_msg = consume_signup_authorization(
                        raw_token=data["signup_token"],
                        email=email,
                        institution_id=institution.id,
                    )
                    if not ok:
                        return Response({"detail": err_msg}, status=status.HTTP_400_BAD_REQUEST)
                else:
                    ok, _, error = verify_and_consume_otp(
                        email=email,
                        otp=data["otp"],
                        purpose=EmailOTP.PURPOSE_SIGNUP,
                        institution=institution,
                    )
                    if not ok:
                        status_code, message = error
                        return Response({"detail": message}, status=status_code)

                if User.objects.filter(email__iexact=email).exists():
                    return Response(
                        {"detail": "An account with this email already exists."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                user = User.objects.create_user(
                    username=email,
                    email=email,
                    password=data["password"],
                    first_name=data["name"],
                )
                Student.objects.create(
                    user=user,
                    institution=institution,
                    name=data["name"],
                    is_verified=True,
                )
        except IntegrityError:
            return Response(
                {"detail": "An account with this email already exists."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return _issue_auth_response(user, status.HTTP_201_CREATED)


class ResetPasswordView(APIView):
    """
    POST /api/auth/reset-password/
    Verifies a RESET_PASSWORD OTP atomically and updates the user's hashed password.
    """
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        ip = get_client_ip(request)
        allowed, retry_after = check_ip_rate_limit("verify_otp", ip)
        if not allowed:
            return _rate_limit_response("Too many verification attempts. Please try again later.", retry_after)

        serializer = ResetPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        email = data["email"]
        otp = data["otp"]
        new_password = data["new_password"]

        ok, _, error = verify_and_consume_otp(
            email=email,
            otp=otp,
            purpose=EmailOTP.PURPOSE_RESET_PASSWORD,
        )
        if not ok:
            status_code, message = error
            return Response({"detail": message}, status=status_code)

        user = User.objects.filter(email__iexact=email, is_active=True).first()
        if not user:
            return Response(
                {"detail": "Invalid or expired password reset code. Please request a new code."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            user.set_password(new_password)
            user.save(update_fields=["password"])

        return Response(
            {"message": "Password reset successfully. You can now sign in with your new password."},
            status=status.HTTP_200_OK,
        )


class LoginView(APIView):
    """POST /api/auth/login — password login via Django authenticate()."""
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        ip = get_client_ip(request)
        allowed, retry_after = check_ip_rate_limit("login", ip)
        if not allowed:
            return _rate_limit_response("Too many sign-in attempts. Please try again later.", retry_after)

        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"]
        password = serializer.validated_data["password"]

        user_obj = User.objects.filter(email__iexact=email).first()
        if user_obj is None:
            return Response(
                {"detail": "Invalid email or password."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        user = authenticate(request, username=user_obj.username, password=password)
        if user is None:
            return Response(
                {"detail": "Invalid email or password."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        eligible, status_code, message, error_code = _check_user_login_eligibility(user)
        if not eligible:
            return Response({"detail": message, "code": error_code}, status=status_code)

        return _issue_auth_response(user, status.HTTP_200_OK)


class LoginSendOtpView(APIView):
    """
    POST /api/auth/login/send-otp
    Sends a 6-digit LOGIN OTP only if an eligible existing account matches the email.
    Never creates accounts and uses generic responses to avoid account enumeration.
    """
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        ip = get_client_ip(request)
        serializer = LoginSendOtpSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"]

        allowed, err_msg, retry_after = check_otp_send_rate_limits(
            email, EmailOTP.PURPOSE_LOGIN, ip
        )
        if not allowed:
            return _rate_limit_response(err_msg, retry_after)

        user = User.objects.filter(email__iexact=email).first()
        if user is not None:
            eligible, _, _, _ = _check_user_login_eligibility(user)
            if eligible:
                institution = _get_user_institution(user)
                try:
                    create_and_send_otp(
                        email=email,
                        purpose=EmailOTP.PURPOSE_LOGIN,
                        ip_address=ip,
                        institution=institution,
                    )
                except Exception:
                    return Response(
                        {"detail": "Unable to send verification email right now. Please try again shortly."},
                        status=status.HTTP_503_SERVICE_UNAVAILABLE,
                    )

        return Response(
            {
                "message": GENERIC_LOGIN_OTP_MESSAGE,
                **_otp_response_metadata(),
            },
            status=status.HTTP_200_OK,
        )


class LoginVerifyOtpView(APIView):
    """
    POST /api/auth/login/verify-otp
    Verifies a LOGIN OTP atomically and issues the existing DRF Token for an eligible user.
    Never creates a new account.
    """
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        ip = get_client_ip(request)
        allowed, retry_after = check_ip_rate_limit("verify_otp", ip)
        if not allowed:
            return _rate_limit_response("Too many verification attempts. Please try again later.", retry_after)

        serializer = LoginVerifyOtpSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"]
        otp = serializer.validated_data["otp"]

        ok, _, error = verify_and_consume_otp(
            email=email,
            otp=otp,
            purpose=EmailOTP.PURPOSE_LOGIN,
        )
        if not ok:
            status_code, message = error
            return Response({"detail": message}, status=status_code)

        user = User.objects.filter(email__iexact=email).first()
        if user is None:
            return Response(
                {"detail": "Authentication failed. Please request a new code."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        eligible, status_code, message, error_code = _check_user_login_eligibility(user)
        if not eligible:
            return Response({"detail": message, "code": error_code}, status=status_code)

        return _issue_auth_response(user, status.HTTP_200_OK)


class EmailReverifySendOtpView(APIView):
    """
    POST /api/auth/verify-email/send-otp
    Safe re-verification flow for existing unverified Student accounts.
    Uses the isolated EMAIL_VERIFY purpose.
    """
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        ip = get_client_ip(request)
        serializer = EmailVerifySendOtpSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"]

        allowed, err_msg, retry_after = check_otp_send_rate_limits(
            email, EmailOTP.PURPOSE_EMAIL_VERIFY, ip
        )
        if not allowed:
            return _rate_limit_response(err_msg, retry_after)

        user = User.objects.filter(email__iexact=email, is_active=True).first()
        student = getattr(user, "student_profile", None) if user else None
        if student and not student.is_verified:
            institution = student.institution
            if institution and is_email_in_domain(email, institution.email_domain):
                try:
                    create_and_send_otp(
                        email=email,
                        purpose=EmailOTP.PURPOSE_EMAIL_VERIFY,
                        ip_address=ip,
                        institution=institution,
                    )
                except Exception:
                    return Response(
                        {"detail": "Unable to send verification email right now. Please try again shortly."},
                        status=status.HTTP_503_SERVICE_UNAVAILABLE,
                    )

        return Response(
            {
                "message": GENERIC_EMAIL_VERIFY_MESSAGE,
                **_otp_response_metadata(),
            },
            status=status.HTTP_200_OK,
        )


class EmailReverifyConfirmView(APIView):
    """
    POST /api/auth/verify-email/confirm
    Atomically confirms email ownership for an existing unverified Student account.
    """
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        ip = get_client_ip(request)
        allowed, retry_after = check_ip_rate_limit("verify_otp", ip)
        if not allowed:
            return _rate_limit_response("Too many verification attempts. Please try again later.", retry_after)

        serializer = EmailVerifyConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"]
        otp = serializer.validated_data["otp"]

        ok, otp_record, error = verify_and_consume_otp(
            email=email,
            otp=otp,
            purpose=EmailOTP.PURPOSE_EMAIL_VERIFY,
        )
        if not ok:
            status_code, message = error
            return Response({"detail": message}, status=status_code)

        with transaction.atomic():
            user = User.objects.filter(email__iexact=email, is_active=True).first()
            student = getattr(user, "student_profile", None) if user else None
            if not student or (
                otp_record.institution_id and student.institution_id != otp_record.institution_id
            ):
                return Response(
                    {"detail": "Unable to verify this account."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            student.is_verified = True
            student.save(update_fields=["is_verified"])

        return Response(
            {"message": "Email verified successfully. You can now sign in."},
            status=status.HTTP_200_OK,
        )


class InstitutionViewSet(viewsets.ReadOnlyModelViewSet):
    """Replaces institutions.js mock — GET /api/institutions/, GET /api/institutions/{id}/"""
    queryset = Institution.objects.all()
    serializer_class = InstitutionSerializer
    permission_classes = [permissions.AllowAny]


class CourseViewSet(viewsets.ReadOnlyModelViewSet):
    """Replaces courses.js mock — GET /api/courses/"""
    queryset = Course.objects.select_related("department").all().order_by("id")
    serializer_class = CourseSerializer
    permission_classes = [permissions.AllowAny]
    pagination_class = None


class FacultyViewSet(viewsets.ReadOnlyModelViewSet):
    """Replaces faculty.js mock — GET /api/faculty/"""
    queryset = Faculty.objects.select_related("department").all().order_by("id")
    serializer_class = FacultySerializer
    permission_classes = [permissions.AllowAny]
    pagination_class = None


class EventViewSet(viewsets.ReadOnlyModelViewSet):
    """Replaces events.js mock — GET /api/events/"""
    queryset = Event.objects.all()
    serializer_class = EventSerializer
    permission_classes = [permissions.AllowAny]


class SocietyViewSet(viewsets.ReadOnlyModelViewSet):
    """Replaces societies.js mock — GET /api/societies/"""
    queryset = Society.objects.all()
    serializer_class = SocietySerializer
    permission_classes = [permissions.AllowAny]


class BuildingViewSet(viewsets.ReadOnlyModelViewSet):
    """Replaces map.js mock — GET /api/map/locations/, GET /api/map/locations/{id}/"""
    queryset = Building.objects.prefetch_related("floors__rooms").all()
    serializer_class = BuildingSerializer
    permission_classes = [permissions.AllowAny]


def _get_or_create_student_profile(user):
    """
    Ensure every authenticated user (including staff/admin accounts) has a valid
    Student profile attached so reminders and academic tracking work seamlessly.
    """
    if hasattr(user, "student_profile") and user.student_profile:
        return user.student_profile
    institution = None
    if hasattr(user, "admin_profile") and user.admin_profile:
        institution = user.admin_profile.institution
    if not institution:
        institution = Institution.objects.first()
    student, _ = Student.objects.get_or_create(
        user=user,
        defaults={
            "institution": institution,
            "name": (
                user.admin_profile.name
                if hasattr(user, "admin_profile") and user.admin_profile
                else user.get_full_name() or user.username
            ),
            "is_verified": True,
        },
    )
    return student


class ReminderViewSet(viewsets.ModelViewSet):
    """
    CRUD /api/reminders/ — scoped strictly to the logged-in student account.
    Supports GET (list), POST (create), GET {id}, PATCH/PUT {id}, DELETE {id}.
    """
    serializer_class = ReminderSerializer
    permission_classes = [permissions.IsAuthenticated]
    pagination_class = None

    def get_queryset(self):
        user = self.request.user
        if not user or not user.is_authenticated:
            return Reminder.objects.none()
        student = _get_or_create_student_profile(user)

        # Seed initial starter reminders if this student account has none yet
        if not Reminder.objects.filter(student=student).exists():
            starter_reminders = [
                {
                    "title": "Software Engineering Assignment Due",
                    "reminder_date": "2026-09-12",
                    "description": "Submit UCS503 project report on GitHub. Include all team member journals.",
                },
                {
                    "title": "Mid-Semester Examinations",
                    "reminder_date": "2026-09-25",
                    "description": "Mid-semester exams begin. Check date sheet for subject-wise schedule.",
                },
                {
                    "title": "Hackathon Registration Deadline",
                    "reminder_date": "2026-09-18",
                    "description": "Register your team for Build for Good hackathon before the deadline.",
                },
                {
                    "title": "Library Book Return",
                    "reminder_date": "2026-09-14",
                    "description": "Return 'Design Patterns' by Gamma et al. to the central library.",
                },
            ]
            for sr in starter_reminders:
                Reminder.objects.create(student=student, **sr)

        return Reminder.objects.filter(student=student).order_by("-id")

    def perform_create(self, serializer):
        student = _get_or_create_student_profile(self.request.user)
        serializer.save(student=student)


class ProfileView(APIView):
    """
    GET /api/auth/me/ — retrieves current authenticated user profile.
    PATCH /api/auth/me/ — updates student name and roll number.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        return Response(UserPublicSerializer(request.user).data)

    def patch(self, request):
        serializer = ProfileUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        user = request.user
        student = _get_or_create_student_profile(user)
        if "name" in data and data["name"]:
            clean_name = data["name"].strip()
            student.name = clean_name
            user.first_name = clean_name
            user.save(update_fields=["first_name"])
            if hasattr(user, "admin_profile") and user.admin_profile:
                user.admin_profile.name = clean_name
                user.admin_profile.save(update_fields=["name"])
        roll = data.get("rollNumber") or data.get("roll_number")
        if roll is not None:
            student.roll_number = str(roll).strip()
        student.save()
        return Response(UserPublicSerializer(user).data)


class QueryView(APIView):
    """
    POST /api/query/ — live RAG pipeline grounded on official TIET documents,
    retrieving from FTS5 SQLite index and answering via Google Gemini API.
    """
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        serializer = QuerySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        question = serializer.validated_data["question"]

        try:
            rag_service = get_rag_service()
            response_data = rag_service.answer_query(question)
        except Exception as e:
            print(f"[QueryView] Error answering query: {e}")
            response_data = {
                "answer": "I could not retrieve an answer right now. Please consult the Thapar academic regulations or contact the Dean of Academic Affairs (DoAA).",
                "sources": [],
                "locationId": None,
            }

        return Response(response_data, status=status.HTTP_200_OK)
