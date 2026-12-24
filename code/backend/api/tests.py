import re
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from api.serializers import (
    EventSerializer,
    FacultySerializer,
    InstitutionSerializer,
    SocietySerializer,
)
from core.models import (
    Admin,
    Department,
    EmailOTP,
    Event,
    Faculty,
    Institution,
    SignupAuthorization,
    Society,
    Student,
)


def extract_otp_from_email(email_message):
    """Extract the 6-digit OTP code from Django's test outbox message body."""
    match = re.search(r"\b(\d{6})\b", email_message.body)
    assert match is not None, f"Could not find 6-digit OTP in email body:\n{email_message.body}"
    return match.group(1)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    DEFAULT_FROM_EMAIL="Athena <noreply@athena.edu>",
)
class AuthSignupOtpTestCase(TestCase):
    """Comprehensive tests for mandatory OTP signup and security policies."""

    def setUp(self):
        cache.clear()
        mail.outbox = []
        self.client = APIClient()
        self.tiet = Institution.objects.create(
            name="Thapar Institute of Engineering and Technology",
            email_domain="thapar.edu",
            address="Patiala, Punjab",
        )
        self.other_college = Institution.objects.create(
            name="Example Engineering College",
            email_domain="example.ac.in",
            address="Delhi, India",
        )

    def _send_signup_otp(self, email, institution_id=None, **extra):
        return self.client.post(
            "/api/auth/register/send-otp",
            {"email": email, "institution_id": institution_id or self.tiet.id},
            format="json",
            **extra,
        )

    def _verify_signup_otp(self, email, otp, institution_id=None):
        return self.client.post(
            "/api/auth/register/verify-otp",
            {
                "email": email,
                "institution_id": institution_id or self.tiet.id,
                "otp": otp,
            },
            format="json",
        )

    def _complete_signup(self, email, signup_token, name="Test Student", password="StrongPassword!99", confirm_password=None, institution_id=None):
        return self.client.post(
            "/api/auth/register/complete",
            {
                "email": email,
                "institution_id": institution_id or self.tiet.id,
                "signup_token": signup_token,
                "name": name,
                "password": password,
                "confirm_password": password if confirm_password is None else confirm_password,
            },
            format="json",
        )

    def test_full_signup_flow_hashes_password_and_verifies_student(self):
        email = "NewStudent@THAPAR.EDU"
        norm_email = "newstudent@thapar.edu"

        # Step 1: Send OTP
        send_res = self._send_signup_otp(email)
        self.assertEqual(send_res.status_code, status.HTTP_200_OK)
        self.assertNotIn("dev_otp", send_res.data)
        self.assertNotIn("otp", send_res.data)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [norm_email])
        self.assertIn("5 minutes", mail.outbox[0].body)
        self.assertIn("Never share", mail.outbox[0].body)

        otp = extract_otp_from_email(mail.outbox[0])
        self.assertNotIn(otp, str(send_res.data))
        self.assertNotIn(otp, mail.outbox[0].subject)

        # OTP must be hashed in DB, never plaintext
        otp_record = EmailOTP.objects.get(email=norm_email, purpose=EmailOTP.PURPOSE_SIGNUP)
        self.assertNotEqual(otp_record.otp_hash, otp)
        self.assertNotIn(otp, otp_record.otp_hash)
        self.assertNotIn(otp, str(otp_record))
        self.assertEqual(otp_record.institution, self.tiet)

        # Step 2: Verify OTP -> returns short-lived signup_token; User not yet created
        verify_res = self._verify_signup_otp(email, otp)
        self.assertEqual(verify_res.status_code, status.HTTP_200_OK)
        self.assertTrue(verify_res.data["verified"])
        self.assertIn("signup_token", verify_res.data)
        self.assertFalse(User.objects.filter(email__iexact=norm_email).exists())

        # SignupAuthorization token stored hashed, never plaintext
        signup_token = verify_res.data["signup_token"]
        auth_obj = SignupAuthorization.objects.get(email=norm_email)
        self.assertNotEqual(auth_obj.token_hash, signup_token)

        # Step 3: Complete registration
        complete_res = self._complete_signup(
            email=email,
            signup_token=signup_token,
            name="Arman Sharma",
            password="CampusUser!2026",
        )
        self.assertEqual(complete_res.status_code, status.HTTP_201_CREATED)
        self.assertIn("token", complete_res.data)
        self.assertEqual(complete_res.data["user"]["email"], norm_email)
        self.assertTrue(complete_res.data["user"]["isVerified"])
        self.assertEqual(complete_res.data["user"]["institutionId"], self.tiet.id)

        user = User.objects.get(email=norm_email)
        self.assertNotEqual(user.password, "CampusUser!2026")
        self.assertTrue(user.check_password("CampusUser!2026"))
        self.assertTrue(user.student_profile.is_verified)

        # Token must be single-use
        auth_obj.refresh_from_db()
        self.assertTrue(auth_obj.is_used)
        reuse_res = self._complete_signup(email=email, signup_token=signup_token)
        self.assertEqual(reuse_res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_multi_institution_exact_domain_validation(self):
        # Valid email for second institution
        ok_res = self._send_signup_otp("alice@example.ac.in", institution_id=self.other_college.id)
        self.assertEqual(ok_res.status_code, status.HTTP_200_OK)

        # Reject wrong institution domain
        for bad_email in [
            "user@gmail.com",
            "user@example.ac.in",
            "user@sub.thapar.edu",
            "user@thapar.edu.evil.com",
            "user@fake-thapar.edu",
        ]:
            res = self._send_signup_otp(bad_email, institution_id=self.tiet.id)
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, msg=f"Should reject {bad_email}")
        self.assertEqual(len(mail.outbox), 1)  # Only alice's email sent

    def test_signup_otp_incorrect_and_attempt_limit(self):
        email = "attempts@thapar.edu"
        self._send_signup_otp(email)
        real_otp = extract_otp_from_email(mail.outbox[0])
        wrong_otp = "000000" if real_otp != "000000" else "999999"

        for i in range(4):
            res = self._verify_signup_otp(email, wrong_otp)
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn(f"{4 - i} attempt(s) remaining", res.data["detail"])

        # 5th incorrect attempt locks out OTP
        fifth = self._verify_signup_otp(email, wrong_otp)
        self.assertEqual(fifth.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

        # Even the real OTP must now fail
        after_lock = self._verify_signup_otp(email, real_otp)
        self.assertEqual(after_lock.status_code, status.HTTP_400_BAD_REQUEST)

    def test_signup_otp_expired(self):
        email = "expired@thapar.edu"
        self._send_signup_otp(email)
        otp = extract_otp_from_email(mail.outbox[0])
        EmailOTP.objects.filter(email=email).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )

        res = self._verify_signup_otp(email, otp)
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("expired", res.data["detail"].lower())

    def test_signup_otp_reused(self):
        email = "reused@thapar.edu"
        self._send_signup_otp(email)
        otp = extract_otp_from_email(mail.outbox[0])

        first = self._verify_signup_otp(email, otp)
        self.assertEqual(first.status_code, status.HTTP_200_OK)

        second = self._verify_signup_otp(email, otp)
        self.assertEqual(second.status_code, status.HTTP_400_BAD_REQUEST)

    def test_signup_resend_cooldown_and_latest_only(self):
        email = "cooldown@thapar.edu"
        first_res = self._send_signup_otp(email)
        self.assertEqual(first_res.status_code, status.HTTP_200_OK)
        first_otp = extract_otp_from_email(mail.outbox[0])

        # Immediate resend must be blocked
        blocked_res = self._send_signup_otp(email)
        self.assertEqual(blocked_res.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
        self.assertIn("Retry-After", blocked_res)

        # Advance created_at past 60s cooldown and resend
        EmailOTP.objects.filter(email=email).update(
            created_at=timezone.now() - timedelta(seconds=61)
        )
        second_res = self._send_signup_otp(email)
        self.assertEqual(second_res.status_code, status.HTTP_200_OK)
        second_otp = extract_otp_from_email(mail.outbox[1])

        # If by coincidence the random codes matched, we only check active count == 1
        if first_otp != second_otp:
            self.assertEqual(self._verify_signup_otp(email, first_otp).status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self._verify_signup_otp(email, second_otp).status_code, status.HTTP_200_OK)

    def test_signup_rate_limit_per_ip(self):
        for i in range(15):
            res = self._send_signup_otp(f"student{i}@thapar.edu", REMOTE_ADDR="203.0.113.10")
            self.assertEqual(res.status_code, status.HTTP_200_OK)

        blocked = self._send_signup_otp("student15@thapar.edu", REMOTE_ADDR="203.0.113.10")
        self.assertEqual(blocked.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    def test_signup_without_otp_blocked(self):
        # Complete endpoint without valid signup token
        res1 = self._complete_signup("bypass@thapar.edu", "not-a-real-signup-token-123456")
        self.assertEqual(res1.status_code, status.HTTP_400_BAD_REQUEST)

        # Legacy register endpoint without OTP
        res2 = self.client.post(
            "/api/auth/register/",
            {
                "name": "Bypass User",
                "email": "bypass@thapar.edu",
                "password": "StrongPassword!99",
                "institution_id": self.tiet.id,
            },
            format="json",
        )
        self.assertEqual(res2.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(User.objects.filter(email="bypass@thapar.edu").exists())

    def test_signup_token_bound_to_email_and_institution(self):
        email = "bound@thapar.edu"
        self._send_signup_otp(email)
        otp = extract_otp_from_email(mail.outbox[0])
        verify_res = self._verify_signup_otp(email, otp)
        token = verify_res.data["signup_token"]

        # Different email must fail
        diff_email = self._complete_signup("other@thapar.edu", token)
        self.assertEqual(diff_email.status_code, status.HTTP_400_BAD_REQUEST)

        # Different institution must fail
        diff_inst = self._complete_signup(email, token, institution_id=self.other_college.id)
        self.assertEqual(diff_inst.status_code, status.HTTP_400_BAD_REQUEST)

        # Original email + institution still succeeds because token was not consumed
        ok_res = self._complete_signup(email, token)
        self.assertEqual(ok_res.status_code, status.HTTP_201_CREATED)

    def test_signup_duplicate_email_blocked(self):
        User.objects.create_user(
            username="existing@thapar.edu",
            email="existing@thapar.edu",
            password="StrongPassword!99",
        )
        res = self._send_signup_otp("existing@thapar.edu")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(len(mail.outbox), 0)

    def test_smtp_failure_handled_gracefully(self):
        with patch("api.otp_service.send_otp_email", side_effect=RuntimeError("SMTP down")):
            res = self._send_signup_otp("smtpfail@thapar.edu")
        self.assertEqual(res.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertFalse(EmailOTP.objects.filter(email="smtpfail@thapar.edu").exists())


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class AuthLoginTestCase(TestCase):
    """Tests for password login, OTP login, purpose isolation, and safe re-verification."""

    def setUp(self):
        cache.clear()
        mail.outbox = []
        self.client = APIClient()
        self.tiet = Institution.objects.create(
            name="Thapar Institute of Engineering and Technology",
            email_domain="thapar.edu",
        )
        self.verified_user = User.objects.create_user(
            username="verified@thapar.edu",
            email="verified@thapar.edu",
            password="CorrectPassword!123",
            first_name="Verified Student",
        )
        self.verified_student = Student.objects.create(
            user=self.verified_user,
            institution=self.tiet,
            name="Verified Student",
            is_verified=True,
        )

        self.unverified_user = User.objects.create_user(
            username="unverified@thapar.edu",
            email="unverified@thapar.edu",
            password="CorrectPassword!123",
        )
        self.unverified_student = Student.objects.create(
            user=self.unverified_user,
            institution=self.tiet,
            name="Unverified Student",
            is_verified=False,
        )

        self.inactive_user = User.objects.create_user(
            username="inactive@thapar.edu",
            email="inactive@thapar.edu",
            password="CorrectPassword!123",
            is_active=False,
        )
        Student.objects.create(
            user=self.inactive_user,
            institution=self.tiet,
            name="Inactive Student",
            is_verified=True,
        )

    # --- Password Login ---
    def test_password_login_success(self):
        res = self.client.post(
            "/api/auth/login",
            {"email": "VERIFIED@thapar.edu", "password": "CorrectPassword!123"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn("token", res.data)
        self.assertEqual(res.data["user"]["email"], "verified@thapar.edu")
        self.assertTrue(res.data["user"]["isVerified"])

    def test_password_login_incorrect_password(self):
        res = self.client.post(
            "/api/auth/login",
            {"email": "verified@thapar.edu", "password": "WrongPassword!"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(res.data["detail"], "Invalid email or password.")

    def test_password_login_unknown_email(self):
        res = self.client.post(
            "/api/auth/login",
            {"email": "nobody@thapar.edu", "password": "CorrectPassword!123"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(res.data["detail"], "Invalid email or password.")

    def test_password_login_inactive_user(self):
        res = self.client.post(
            "/api/auth/login",
            {"email": "inactive@thapar.edu", "password": "CorrectPassword!123"},
            format="json",
        )
        self.assertIn(res.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))
        self.assertNotIn("token", res.data)

    def test_password_login_unverified_student(self):
        res = self.client.post(
            "/api/auth/login",
            {"email": "unverified@thapar.edu", "password": "CorrectPassword!123"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(res.data.get("code"), "email_not_verified")
        self.assertNotIn("token", res.data)

    def test_admin_password_login_preserved(self):
        admin_user = User.objects.create_user(
            username="admin@thapar.edu",
            email="admin@thapar.edu",
            password="AdminPassword!123",
            is_staff=True,
        )
        Admin.objects.create(user=admin_user, institution=self.tiet, name="Campus Admin")
        res = self.client.post(
            "/api/auth/login",
            {"email": "admin@thapar.edu", "password": "AdminPassword!123"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["user"]["role"], "admin")

    # --- OTP Login ---
    def test_otp_login_success_and_same_token_as_password_login(self):
        existing_token, _ = Token.objects.get_or_create(user=self.verified_user)

        send_res = self.client.post(
            "/api/auth/login/send-otp",
            {"email": "verified@thapar.edu"},
            format="json",
        )
        self.assertEqual(send_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(mail.outbox), 1)
        otp = extract_otp_from_email(mail.outbox[0])

        verify_res = self.client.post(
            "/api/auth/login/verify-otp",
            {"email": "verified@thapar.edu", "otp": otp},
            format="json",
        )
        self.assertEqual(verify_res.status_code, status.HTTP_200_OK)
        self.assertEqual(verify_res.data["token"], existing_token.key)
        self.assertEqual(verify_res.data["user"]["email"], "verified@thapar.edu")
        self.assertEqual(Token.objects.filter(user=self.verified_user).count(), 1)

        # Reused OTP rejected
        reused = self.client.post(
            "/api/auth/login/verify-otp",
            {"email": "verified@thapar.edu", "otp": otp},
            format="json",
        )
        self.assertEqual(reused.status_code, status.HTTP_400_BAD_REQUEST)

    def test_otp_login_unknown_account_does_not_create_user_or_send_email(self):
        res = self.client.post(
            "/api/auth/login/send-otp",
            {"email": "ghost@thapar.edu"},
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(mail.outbox), 0)
        self.assertFalse(User.objects.filter(email="ghost@thapar.edu").exists())
        self.assertFalse(EmailOTP.objects.filter(email="ghost@thapar.edu").exists())

    def test_otp_login_unverified_and_inactive_accounts_send_no_otp(self):
        res1 = self.client.post("/api/auth/login/send-otp", {"email": "unverified@thapar.edu"}, format="json")
        res2 = self.client.post("/api/auth/login/send-otp", {"email": "inactive@thapar.edu"}, format="json")
        self.assertEqual(res1.status_code, status.HTTP_200_OK)
        self.assertEqual(res2.status_code, status.HTTP_200_OK)
        self.assertEqual(len(mail.outbox), 0)

    def test_otp_login_incorrect_expired_and_attempt_limit(self):
        self.client.post("/api/auth/login/send-otp", {"email": "verified@thapar.edu"}, format="json")
        real_otp = extract_otp_from_email(mail.outbox[0])
        wrong_otp = "111111" if real_otp != "111111" else "222222"

        # Expired test
        EmailOTP.objects.filter(email="verified@thapar.edu").update(
            expires_at=timezone.now() - timedelta(seconds=5)
        )
        exp_res = self.client.post(
            "/api/auth/login/verify-otp",
            {"email": "verified@thapar.edu", "otp": real_otp},
            format="json",
        )
        self.assertEqual(exp_res.status_code, status.HTTP_400_BAD_REQUEST)

        # Fresh OTP for attempt limit test
        EmailOTP.objects.filter(email="verified@thapar.edu").update(
            created_at=timezone.now() - timedelta(seconds=61)
        )
        mail.outbox = []
        self.client.post("/api/auth/login/send-otp", {"email": "verified@thapar.edu"}, format="json")
        real_otp2 = extract_otp_from_email(mail.outbox[0])
        wrong_otp2 = "111111" if real_otp2 != "111111" else "222222"

        for _ in range(4):
            r = self.client.post("/api/auth/login/verify-otp", {"email": "verified@thapar.edu", "otp": wrong_otp2}, format="json")
            self.assertEqual(r.status_code, status.HTTP_400_BAD_REQUEST)
        lock = self.client.post("/api/auth/login/verify-otp", {"email": "verified@thapar.edu", "otp": wrong_otp2}, format="json")
        self.assertEqual(lock.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    def test_purpose_isolation_signup_otp_cannot_login_and_vice_versa(self):
        # Signup OTP cannot authenticate login
        self.client.post(
            "/api/auth/register/send-otp",
            {"email": "newiso@thapar.edu", "institution_id": self.tiet.id},
            format="json",
        )
        signup_otp = extract_otp_from_email(mail.outbox[0])
        login_attempt = self.client.post(
            "/api/auth/login/verify-otp",
            {"email": "newiso@thapar.edu", "otp": signup_otp},
            format="json",
        )
        self.assertEqual(login_attempt.status_code, status.HTTP_400_BAD_REQUEST)

        # Login OTP cannot verify signup
        mail.outbox = []
        self.client.post("/api/auth/login/send-otp", {"email": "verified@thapar.edu"}, format="json")
        login_otp = extract_otp_from_email(mail.outbox[0])
        signup_attempt = self.client.post(
            "/api/auth/register/verify-otp",
            {"email": "verified@thapar.edu", "institution_id": self.tiet.id, "otp": login_otp},
            format="json",
        )
        self.assertEqual(signup_attempt.status_code, status.HTTP_400_BAD_REQUEST)

    def test_safe_email_reverification_flow(self):
        send_res = self.client.post(
            "/api/auth/verify-email/send-otp",
            {"email": "unverified@thapar.edu"},
            format="json",
        )
        self.assertEqual(send_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(mail.outbox), 1)
        otp = extract_otp_from_email(mail.outbox[0])

        confirm_res = self.client.post(
            "/api/auth/verify-email/confirm",
            {"email": "unverified@thapar.edu", "otp": otp},
            format="json",
        )
        self.assertEqual(confirm_res.status_code, status.HTTP_200_OK)
        self.unverified_student.refresh_from_db()
        self.assertTrue(self.unverified_student.is_verified)

        # Now password login succeeds
        login_res = self.client.post(
            "/api/auth/login",
            {"email": "unverified@thapar.edu", "password": "CorrectPassword!123"},
            format="json",
        )
        self.assertEqual(login_res.status_code, status.HTTP_200_OK)

    def test_password_reset_flow(self):
        send_res = self.client.post(
            "/api/auth/send-otp/",
            {"email": "verified@thapar.edu", "purpose": "reset_password"},
            format="json",
        )
        self.assertEqual(send_res.status_code, status.HTTP_200_OK)
        otp = extract_otp_from_email(mail.outbox[0])

        reset_res = self.client.post(
            "/api/auth/reset-password/",
            {"email": "verified@thapar.edu", "otp": otp, "new_password": "NewStrongPassword!456"},
            format="json",
        )
        self.assertEqual(reset_res.status_code, status.HTTP_200_OK)

        old_login = self.client.post(
            "/api/auth/login",
            {"email": "verified@thapar.edu", "password": "CorrectPassword!123"},
            format="json",
        )
        self.assertEqual(old_login.status_code, status.HTTP_401_UNAUTHORIZED)

        new_login = self.client.post(
            "/api/auth/login",
            {"email": "verified@thapar.edu", "password": "NewStrongPassword!456"},
            format="json",
        )
        self.assertEqual(new_login.status_code, status.HTTP_200_OK)


class SerializerFieldAliasesTestCase(TestCase):
    """Test suite for backend database field normalization and aliases."""

    def setUp(self):
        self.institution = Institution.objects.create(
            name="Thapar Institute of Engineering and Technology",
            email_domain="thapar.edu",
        )
        self.department = Department.objects.create(
            institution=self.institution,
            department_name="Computer Science & Engineering",
        )

    def test_institution_serializer_domain_alias(self):
        """TC_SERIALIZER_01: Serializer should provide 'domain' alias for 'email_domain'."""
        serializer = InstitutionSerializer(self.institution)
        self.assertEqual(serializer.data["domain"], "thapar.edu")
        self.assertEqual(serializer.data["email_domain"], "thapar.edu")

    def test_event_serializer_aliases(self):
        """TC_SERIALIZER_02: EventSerializer should provide title, date, and venue aliases."""
        event = Event.objects.create(
            institution=self.institution,
            event_name="HackTU 6.0",
            event_date="2026-10-10",
            location="Main Auditorium",
        )
        serializer = EventSerializer(event)
        self.assertEqual(serializer.data["title"], "HackTU 6.0")
        self.assertEqual(serializer.data["date"], "2026-10-10")
        self.assertEqual(serializer.data["venue"], "Main Auditorium")

    def test_society_serializer_aliases(self):
        """TC_SERIALIZER_03: SocietySerializer should provide 'name' alias for 'society_name'."""
        society = Society.objects.create(
            institution=self.institution,
            society_name="Creative Computing Society",
            description="Technical society at Thapar.",
        )
        serializer = SocietySerializer(society)
        self.assertEqual(serializer.data["name"], "Creative Computing Society")
        self.assertIn("events", serializer.data)

    def test_faculty_serializer_department_code(self):
        """TC_SERIALIZER_04: FacultySerializer should correctly map departmentCode."""
        faculty = Faculty.objects.create(
            department=self.department,
            name="Dr. Sample Faculty",
            designation="Associate Professor",
            email="sample@thapar.edu",
            office="LP-101",
        )
        serializer = FacultySerializer(faculty)
        self.assertEqual(serializer.data["departmentCode"], "CSED")
        self.assertEqual(serializer.data["email"], "sample@thapar.edu")


class EndpointsTestCase(TestCase):
    """Test suite for public GET endpoints."""

    def setUp(self):
        self.client = APIClient()
        self.institution = Institution.objects.create(
            name="Thapar Institute of Engineering and Technology",
            email_domain="thapar.edu",
        )

    def test_institutions_list_endpoint(self):
        """TC_API_01: GET /api/institutions/ returns HTTP 200."""
        response = self.client.get("/api/institutions/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_faculty_list_endpoint(self):
        """TC_API_02: GET /api/faculty/ returns HTTP 200."""
        response = self.client.get("/api/faculty/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_societies_list_endpoint(self):
        """TC_API_03: GET /api/societies/ returns HTTP 200."""
        response = self.client.get("/api/societies/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_events_list_endpoint(self):
        """TC_API_04: GET /api/events/ returns HTTP 200."""
        response = self.client.get("/api/events/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
