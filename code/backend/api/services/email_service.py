"""
Centralized transactional email service for Athena.

Supports two mutually exclusive Brevo delivery providers controlled by
settings.EMAIL_PROVIDER:
  - "smtp": Brevo SMTP Relay via Django's SMTP backend (STARTTLS)
  - "api":  Brevo Transactional Email API (HTTPS POST /v3/smtp/email)

No automatic fallback is performed between providers so an ambiguous timeout
can never result in duplicate OTP emails.
"""

import logging
from email.utils import formataddr

import requests
from django.conf import settings
from django.core.mail import EmailMultiAlternatives, get_connection

logger = logging.getLogger(__name__)

BREVO_API_ENDPOINT = "https://api.brevo.com/v3/smtp/email"
SUPPORTED_PROVIDERS = ("smtp", "api")
NON_NETWORK_BACKENDS = (
    "django.core.mail.backends.locmem.EmailBackend",
    "django.core.mail.backends.console.EmailBackend",
    "django.core.mail.backends.dummy.EmailBackend",
    "django.core.mail.backends.filebased.EmailBackend",
)


class EmailServiceError(Exception):
    """Base error for transactional email delivery."""


class EmailConfigurationError(EmailServiceError):
    """Raised when EMAIL_PROVIDER or required provider credentials are invalid."""


class EmailDeliveryError(EmailServiceError):
    """Raised when the selected email provider fails to accept the message."""


def _get_provider():
    provider = str(getattr(settings, "EMAIL_PROVIDER", "smtp")).strip().lower()
    if provider not in SUPPORTED_PROVIDERS:
        raise EmailConfigurationError(
            f"Invalid EMAIL_PROVIDER '{provider}'. Expected one of: {', '.join(SUPPORTED_PROVIDERS)}."
        )
    return provider


def _get_common_sender():
    sender_email = str(getattr(settings, "BREVO_SENDER_EMAIL", "")).strip()
    sender_name = str(getattr(settings, "BREVO_SENDER_NAME", "Athena Verification")).strip() or "Athena Verification"
    reply_to = str(getattr(settings, "BREVO_REPLY_TO", "")).strip()
    return sender_email, sender_name, reply_to


def _get_timeout():
    raw = getattr(settings, "EMAIL_TIMEOUT", 15)
    try:
        timeout = int(raw)
        return timeout if timeout > 0 else 15
    except (TypeError, ValueError):
        return 15


def validate_email_config(provider=None):
    """
    Validate configuration for the active (or specified) provider only.
    SMTP credentials are never required when provider='api', and BREVO_API_KEY
    is never required when provider='smtp'.
    """
    active_provider = provider if provider is not None else _get_provider()
    if isinstance(active_provider, str):
        active_provider = active_provider.strip().lower()
    if active_provider not in SUPPORTED_PROVIDERS:
        raise EmailConfigurationError(
            f"Invalid EMAIL_PROVIDER '{active_provider}'. Expected one of: {', '.join(SUPPORTED_PROVIDERS)}."
        )

    sender_email, _, _ = _get_common_sender()
    email_backend = getattr(settings, "EMAIL_BACKEND", "")

    if active_provider == "smtp":
        # Allow automated tests / local console dev using non-network Django backends
        if email_backend in NON_NETWORK_BACKENDS:
            return active_provider

        missing = []
        if not str(getattr(settings, "BREVO_SMTP_HOST", "")).strip():
            missing.append("BREVO_SMTP_HOST")
        if not getattr(settings, "BREVO_SMTP_PORT", None):
            missing.append("BREVO_SMTP_PORT")
        if not str(getattr(settings, "BREVO_SMTP_LOGIN", "")).strip():
            missing.append("BREVO_SMTP_LOGIN")
        if not str(getattr(settings, "BREVO_SMTP_KEY", "")).strip():
            missing.append("BREVO_SMTP_KEY")
        if not sender_email:
            missing.append("BREVO_SENDER_EMAIL")
        if missing:
            raise EmailConfigurationError(
                f"Missing required SMTP configuration: {', '.join(missing)}."
            )
        return active_provider

    # API provider validation
    missing = []
    if not str(getattr(settings, "BREVO_API_KEY", "")).strip():
        missing.append("BREVO_API_KEY")
    if not sender_email:
        missing.append("BREVO_SENDER_EMAIL")
    if missing:
        raise EmailConfigurationError(
            f"Missing required Brevo API configuration: {', '.join(missing)}."
        )
    return active_provider


def _send_via_smtp(recipient, subject, text_content, html_content, reply_to=None):
    sender_email, sender_name, default_reply_to = _get_common_sender()
    effective_reply_to = (reply_to or default_reply_to or "").strip()
    email_backend = getattr(settings, "EMAIL_BACKEND", "")

    # Fallback sender label only for non-network test/console backends when unset
    if not sender_email and email_backend in NON_NETWORK_BACKENDS:
        sender_email = getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@athena.local")

    from_header = (
        formataddr((sender_name, sender_email))
        if "@" in sender_email and "<" not in sender_email
        else sender_email
    )

    try:
        if email_backend in NON_NETWORK_BACKENDS:
            connection = get_connection(backend=email_backend, fail_silently=False)
        else:
            connection = get_connection(
                backend="django.core.mail.backends.smtp.EmailBackend",
                host=settings.BREVO_SMTP_HOST,
                port=int(settings.BREVO_SMTP_PORT),
                username=settings.BREVO_SMTP_LOGIN,
                password=settings.BREVO_SMTP_KEY,
                use_tls=True,
                timeout=_get_timeout(),
                fail_silently=False,
            )

        message = EmailMultiAlternatives(
            subject=subject,
            body=text_content,
            from_email=from_header,
            to=[recipient],
            reply_to=[effective_reply_to] if effective_reply_to else None,
            connection=connection,
        )
        if html_content:
            message.attach_alternative(html_content, "text/html")

        sent_count = message.send(fail_silently=False)
        if sent_count < 1:
            raise EmailDeliveryError("SMTP relay did not accept the message.")

        logger.info("Transactional email accepted via Brevo SMTP (recipient=%s).", recipient)
        return {"success": True, "provider": "smtp", "message_id": None}
    except EmailServiceError:
        raise
    except Exception as exc:
        logger.error(
            "Brevo SMTP delivery failed (recipient=%s, error_type=%s).",
            recipient,
            type(exc).__name__,
        )
        raise EmailDeliveryError("Failed to send email via SMTP relay.") from exc


def _send_via_api(recipient, subject, text_content, html_content, reply_to=None):
    sender_email, sender_name, default_reply_to = _get_common_sender()
    effective_reply_to = (reply_to or default_reply_to or "").strip()
    api_key = str(getattr(settings, "BREVO_API_KEY", "")).strip()
    endpoint = str(getattr(settings, "BREVO_API_URL", BREVO_API_ENDPOINT)).strip() or BREVO_API_ENDPOINT
    timeout = _get_timeout()

    payload = {
        "sender": {"name": sender_name, "email": sender_email},
        "to": [{"email": recipient}],
        "subject": subject,
        "textContent": text_content,
    }
    if html_content:
        payload["htmlContent"] = html_content
    if effective_reply_to:
        payload["replyTo"] = {"email": effective_reply_to}

    headers = {
        "accept": "application/json",
        "content-type": "application/json",
        "api-key": api_key,
    }

    try:
        response = requests.post(
            endpoint,
            json=payload,
            headers=headers,
            timeout=timeout,
        )
    except requests.Timeout as exc:
        logger.error("Brevo API request timed out (recipient=%s).", recipient)
        raise EmailDeliveryError("Email API request timed out.") from exc
    except requests.RequestException as exc:
        logger.error(
            "Brevo API request error (recipient=%s, error_type=%s).",
            recipient,
            type(exc).__name__,
        )
        raise EmailDeliveryError("Failed to connect to email API.") from exc

    if response.status_code not in (200, 201, 202):
        # Log only HTTP status and Brevo error code (never headers, API key, or body with OTP)
        error_code = None
        try:
            body = response.json()
            if isinstance(body, dict):
                error_code = body.get("code")
        except ValueError:
            pass
        logger.error(
            "Brevo API rejected email (recipient=%s, status=%s, code=%s).",
            recipient,
            response.status_code,
            error_code,
        )
        raise EmailDeliveryError(
            f"Email API rejected the message (HTTP {response.status_code})."
        )

    message_id = None
    try:
        data = response.json()
        if isinstance(data, dict):
            message_id = data.get("messageId")
    except ValueError:
        pass

    logger.info(
        "Transactional email accepted via Brevo API (recipient=%s, message_id=%s).",
        recipient,
        message_id,
    )
    return {"success": True, "provider": "api", "message_id": message_id}


def send_transactional_email(recipient, subject, text_content, html_content, reply_to=None):
    """
    Send a transactional email via the active Brevo provider (EMAIL_PROVIDER).

    Returns:
        dict: {"success": True, "provider": "smtp" | "api", "message_id": str | None}

    Raises:
        EmailConfigurationError: invalid provider or missing required settings.
        EmailDeliveryError: SMTP/API error or timeout. No automatic fallback occurs.
    """
    clean_recipient = (recipient or "").strip().lower()
    if not clean_recipient or "@" not in clean_recipient:
        raise EmailConfigurationError("A valid recipient email address is required.")

    provider = validate_email_config()
    if provider == "smtp":
        return _send_via_smtp(clean_recipient, subject, text_content, html_content, reply_to=reply_to)
    return _send_via_api(clean_recipient, subject, text_content, html_content, reply_to=reply_to)
