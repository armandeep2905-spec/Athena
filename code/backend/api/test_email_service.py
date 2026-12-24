import smtplib
from unittest.mock import MagicMock, patch

import requests
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings

from api.otp_service import create_and_send_otp, send_otp_email
from api.services.email_service import (
    EmailConfigurationError,
    EmailDeliveryError,
    send_transactional_email,
    validate_email_config,
)
from core.models import EmailOTP, Institution


BASE_SMTP_SETTINGS = dict(
    EMAIL_PROVIDER="smtp",
    EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend",
    BREVO_SMTP_HOST="smtp-relay.brevo.com",
    BREVO_SMTP_PORT=587,
    BREVO_SMTP_LOGIN="test-login@smtp-brevo.com",
    BREVO_SMTP_KEY="test-smtp-key-not-real",
    BREVO_API_KEY="",  # Must NOT be required in smtp mode
    BREVO_SENDER_EMAIL="verify@example.edu",
    BREVO_SENDER_NAME="Athena Verification",
    BREVO_REPLY_TO="support@example.edu",
    EMAIL_TIMEOUT=15,
)

BASE_API_SETTINGS = dict(
    EMAIL_PROVIDER="api",
    BREVO_SMTP_LOGIN="",  # Must NOT be required in api mode
    BREVO_SMTP_KEY="",    # Must NOT be required in api mode
    BREVO_API_KEY="test-api-key-not-real",
    BREVO_API_URL="https://api.brevo.com/v3/smtp/email",
    BREVO_SENDER_EMAIL="verify@example.edu",
    BREVO_SENDER_NAME="Athena Verification",
    BREVO_REPLY_TO="support@example.edu",
    EMAIL_TIMEOUT=15,
)


class BrevoEmailServiceTestCase(TestCase):
    """Unit tests for dual-mode Brevo email service (SMTP Relay & Transactional API)."""

    def setUp(self):
        cache.clear()
        mail.outbox = []
        self.institution = Institution.objects.create(
            name="Thapar Institute of Engineering and Technology",
            email_domain="thapar.edu",
        )

    # --- Provider Switching & Config Validation ---
    @override_settings(**BASE_SMTP_SETTINGS)
    def test_provider_smtp_does_not_require_api_key(self):
        self.assertEqual(validate_email_config(), "smtp")

    @override_settings(**BASE_API_SETTINGS)
    def test_provider_api_does_not_require_smtp_credentials(self):
        self.assertEqual(validate_email_config(), "api")

    @override_settings(EMAIL_PROVIDER="sendgrid")
    def test_invalid_provider_raises_configuration_error(self):
        with self.assertRaises(EmailConfigurationError) as ctx:
            send_transactional_email(
                "student@thapar.edu",
                "Test",
                "Hello",
                "<p>Hello</p>",
            )
        self.assertIn("EMAIL_PROVIDER", str(ctx.exception))

    @override_settings(**{**BASE_SMTP_SETTINGS, "BREVO_SMTP_LOGIN": "", "BREVO_SMTP_KEY": ""})
    def test_missing_smtp_configuration_raises_error(self):
        with self.assertRaises(EmailConfigurationError) as ctx:
            send_transactional_email("student@thapar.edu", "Test", "Body", "<p>Body</p>")
        self.assertIn("BREVO_SMTP_LOGIN", str(ctx.exception))
        self.assertIn("BREVO_SMTP_KEY", str(ctx.exception))

    @override_settings(**{**BASE_API_SETTINGS, "BREVO_API_KEY": ""})
    def test_missing_api_configuration_raises_error(self):
        with self.assertRaises(EmailConfigurationError) as ctx:
            send_transactional_email("student@thapar.edu", "Test", "Body", "<p>Body</p>")
        self.assertIn("BREVO_API_KEY", str(ctx.exception))

    @override_settings(**{**BASE_API_SETTINGS, "BREVO_SENDER_EMAIL": ""})
    def test_missing_sender_email_raises_error(self):
        with self.assertRaises(EmailConfigurationError) as ctx:
            send_transactional_email("student@thapar.edu", "Test", "Body", "<p>Body</p>")
        self.assertIn("BREVO_SENDER_EMAIL", str(ctx.exception))

    # --- SMTP Relay Tests ---
    @override_settings(
        **{**BASE_SMTP_SETTINGS, "EMAIL_BACKEND": "django.core.mail.backends.locmem.EmailBackend"}
    )
    def test_smtp_send_success_locmem(self):
        result = send_transactional_email(
            recipient="Student@THAPAR.EDU",
            subject="Athena — Verify Your Email Address",
            text_content="Your code is 123456",
            html_content="<p>Your code is <strong>123456</strong></p>",
        )
        self.assertEqual(result, {"success": True, "provider": "smtp", "message_id": None})
        self.assertEqual(len(mail.outbox), 1)
        sent = mail.outbox[0]
        self.assertEqual(sent.to, ["student@thapar.edu"])
        self.assertEqual(sent.from_email, "Athena Verification <verify@example.edu>")
        self.assertEqual(sent.reply_to, ["support@example.edu"])
        self.assertEqual(len(sent.alternatives), 1)
        self.assertEqual(sent.alternatives[0][1], "text/html")

    @override_settings(**BASE_SMTP_SETTINGS)
    @patch("api.services.email_service.requests.post")
    @patch("api.services.email_service.get_connection")
    def test_smtp_send_uses_brevo_relay_and_not_api(self, mock_get_conn, mock_post):
        mock_conn = MagicMock()
        mock_conn.send_messages.return_value = 1
        mock_get_conn.return_value = mock_conn

        result = send_transactional_email(
            "student@thapar.edu", "Subject", "Plain", "<p>HTML</p>"
        )
        self.assertEqual(result["success"], True)
        self.assertEqual(result["provider"], "smtp")
        mock_get_conn.assert_called_once_with(
            backend="django.core.mail.backends.smtp.EmailBackend",
            host="smtp-relay.brevo.com",
            port=587,
            username="test-login@smtp-brevo.com",
            password="test-smtp-key-not-real",
            use_tls=True,
            timeout=15,
            fail_silently=False,
        )
        mock_post.assert_not_called()

    @override_settings(**BASE_SMTP_SETTINGS)
    @patch("api.services.email_service.requests.post")
    @patch("api.services.email_service.get_connection")
    def test_smtp_auth_failure_raises_delivery_error_without_fallback(self, mock_get_conn, mock_post):
        mock_conn = MagicMock()
        mock_conn.send_messages.side_effect = smtplib.SMTPAuthenticationError(535, b"Auth failed")
        mock_get_conn.return_value = mock_conn

        with self.assertRaises(EmailDeliveryError):
            send_transactional_email("student@thapar.edu", "Subject", "Plain", "<p>HTML</p>")
        # Must NOT fall back to Brevo API
        mock_post.assert_not_called()

    @override_settings(**BASE_SMTP_SETTINGS)
    @patch("api.services.email_service.requests.post")
    @patch("api.services.email_service.get_connection")
    def test_smtp_connection_failure_raises_delivery_error_without_fallback(self, mock_get_conn, mock_post):
        mock_get_conn.side_effect = OSError("Connection timed out")

        with self.assertRaises(EmailDeliveryError):
            send_transactional_email("student@thapar.edu", "Subject", "Plain", "<p>HTML</p>")
        mock_post.assert_not_called()

    # --- Transactional Email API Tests ---
    @override_settings(**BASE_API_SETTINGS)
    @patch("api.services.email_service.get_connection")
    @patch("api.services.email_service.requests.post")
    def test_api_send_success_and_does_not_use_smtp(self, mock_post, mock_get_conn):
        mock_resp = MagicMock()
        mock_resp.status_code = 201
        mock_resp.json.return_value = {"messageId": "<msg-123@smtp-relay.mailin.fr>"}
        mock_post.return_value = mock_resp

        result = send_transactional_email(
            recipient="Student@THAPAR.EDU",
            subject="Athena — Your Login Verification Code",
            text_content="Code: 654321",
            html_content="<p>Code: 654321</p>",
        )
        self.assertEqual(
            result,
            {"success": True, "provider": "api", "message_id": "<msg-123@smtp-relay.mailin.fr>"},
        )
        mock_get_conn.assert_not_called()
        mock_post.assert_called_once()
        args, kwargs = mock_post.call_args
        self.assertEqual(args[0], "https://api.brevo.com/v3/smtp/email")
        self.assertEqual(kwargs["timeout"], 15)
        self.assertEqual(kwargs["headers"]["api-key"], "test-api-key-not-real")
        self.assertEqual(
            kwargs["json"],
            {
                "sender": {"name": "Athena Verification", "email": "verify@example.edu"},
                "to": [{"email": "student@thapar.edu"}],
                "subject": "Athena — Your Login Verification Code",
                "textContent": "Code: 654321",
                "htmlContent": "<p>Code: 654321</p>",
                "replyTo": {"email": "support@example.edu"},
            },
        )

    @override_settings(**BASE_API_SETTINGS)
    @patch("api.services.email_service.requests.post")
    def test_api_invalid_key_raises_delivery_error_without_secret_leak(self, mock_post):
        mock_resp = MagicMock()
        mock_resp.status_code = 401
        mock_resp.json.return_value = {"code": "unauthorized", "message": "Key not found"}
        mock_post.return_value = mock_resp

        with self.assertRaises(EmailDeliveryError) as ctx:
            send_transactional_email("student@thapar.edu", "Subject", "Body", "<p>Body</p>")
        self.assertIn("401", str(ctx.exception))
        self.assertNotIn("test-api-key-not-real", str(ctx.exception))

    @override_settings(**BASE_API_SETTINGS)
    @patch("api.services.email_service.get_connection")
    @patch("api.services.email_service.requests.post")
    def test_api_timeout_raises_delivery_error_without_fallback(self, mock_post, mock_get_conn):
        mock_post.side_effect = requests.Timeout("timed out")

        with self.assertRaises(EmailDeliveryError):
            send_transactional_email("student@thapar.edu", "Subject", "Body", "<p>Body</p>")
        # Must NOT fall back to SMTP
        mock_get_conn.assert_not_called()

    @override_settings(**BASE_API_SETTINGS)
    @patch("api.services.email_service.requests.post")
    def test_api_server_error_raises_delivery_error(self, mock_post):
        mock_resp = MagicMock()
        mock_resp.status_code = 500
        mock_resp.json.return_value = {"code": "internal_error"}
        mock_post.return_value = mock_resp

        with self.assertRaises(EmailDeliveryError) as ctx:
            send_transactional_email("student@thapar.edu", "Subject", "Body", "<p>Body</p>")
        self.assertIn("500", str(ctx.exception))

    # --- OTP Service Integration Tests ---
    @override_settings(**BASE_API_SETTINGS)
    @patch("api.otp_service.send_transactional_email")
    def test_create_and_send_otp_signup_and_login_delegate_to_central_service(self, mock_send):
        mock_send.return_value = {"success": True, "provider": "api", "message_id": "<1>"}

        create_and_send_otp(
            email="signupuser@thapar.edu",
            purpose=EmailOTP.PURPOSE_SIGNUP,
            ip_address="127.0.0.1",
            institution=self.institution,
        )
        create_and_send_otp(
            email="loginuser@thapar.edu",
            purpose=EmailOTP.PURPOSE_LOGIN,
            ip_address="127.0.0.1",
            institution=self.institution,
        )
        self.assertEqual(mock_send.call_count, 2)
        signup_call = mock_send.call_args_list[0].kwargs
        login_call = mock_send.call_args_list[1].kwargs
        self.assertEqual(signup_call["recipient"], "signupuser@thapar.edu")
        self.assertIn("Verify Your Email Address", signup_call["subject"])
        self.assertIn("Athena Verification", signup_call["html_content"])
        self.assertEqual(login_call["recipient"], "loginuser@thapar.edu")
        self.assertIn("Login Verification Code", login_call["subject"])

    @override_settings(**BASE_API_SETTINGS)
    @patch("api.otp_service.send_transactional_email")
    def test_otp_record_cleaned_up_on_email_delivery_error(self, mock_send):
        mock_send.side_effect = EmailDeliveryError("Provider failed")

        with self.assertRaises(EmailDeliveryError):
            create_and_send_otp(
                email="fail@thapar.edu",
                purpose=EmailOTP.PURPOSE_SIGNUP,
                ip_address="127.0.0.1",
                institution=self.institution,
            )
        self.assertFalse(EmailOTP.objects.filter(email="fail@thapar.edu").exists())

    @override_settings(
        **{**BASE_SMTP_SETTINGS, "EMAIL_BACKEND": "django.core.mail.backends.locmem.EmailBackend"}
    )
    def test_send_otp_email_renders_html_and_text_with_branding(self):
        result = send_otp_email(
            to_email="student@thapar.edu",
            otp="482910",
            purpose=EmailOTP.PURPOSE_SIGNUP,
            institution_name="Thapar Institute",
        )
        self.assertEqual(result["success"], True)
        self.assertEqual(len(mail.outbox), 1)
        msg = mail.outbox[0]
        self.assertIn("482910", msg.body)
        self.assertIn("5 minutes", msg.body)
        self.assertIn("Athena Verification", msg.body)
        html = msg.alternatives[0][0]
        self.assertIn("482910", html)
        self.assertIn("Athena Verification", html)
        self.assertIn("Thapar Institute", html)
