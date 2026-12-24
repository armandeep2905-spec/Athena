"""
Secure OTP generation, hashing, rate limiting, email delivery, and
server-side signup authorization helpers for Athena authentication.
"""

import hashlib
import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core.cache import cache
from django.db import transaction
from django.db.models import F
from django.template.loader import render_to_string
from django.utils import timezone

from api.services.email_service import send_transactional_email
from core.models import EmailOTP, SignupAuthorization

logger = logging.getLogger(__name__)

# Purpose metadata for Athena-branded email templates
PURPOSE_EMAIL_COPY = {
    EmailOTP.PURPOSE_SIGNUP: {
        "title": "Verify Your Institutional Email",
        "action": "verify your email address and complete your signup",
        "subject": "Athena — Verify Your Email Address",
    },
    EmailOTP.PURPOSE_LOGIN: {
        "title": "Your Sign-In Code",
        "action": "sign in",
        "subject": "Athena — Your Login Verification Code",
    },
    EmailOTP.PURPOSE_RESET_PASSWORD: {
        "title": "Reset Your Password",
        "action": "reset your password",
        "subject": "Athena — Password Reset Code",
    },
    EmailOTP.PURPOSE_EMAIL_VERIFY: {
        "title": "Re-Verify Your Institutional Email",
        "action": "verify your existing student email address",
        "subject": "Athena — Verify Your Student Email",
    },
}


def get_otp_setting(name, default):
    return getattr(settings, name, default)


def normalize_email(email):
    return (email or "").strip().lower()


def normalize_domain(domain):
    return (domain or "").strip().lower().lstrip("@")


def is_email_in_domain(email, institution_domain):
    """Strictly verify exact email domain match (no subdomains, no suffix tricks)."""
    clean_email = normalize_email(email)
    clean_domain = normalize_domain(institution_domain)
    if not clean_email or not clean_domain or clean_email.count("@") != 1:
        return False
    local_part, email_domain = clean_email.split("@", 1)
    if not local_part or not email_domain:
        return False
    return email_domain == clean_domain


def get_client_ip(request):
    """Extract client IP address safely without blindly trusting spoofable headers."""
    if get_otp_setting("TRUST_PROXY_HEADERS", False):
        forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if forwarded_for:
            return forwarded_for.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR") or "unknown"


def generate_otp():
    """Generate a cryptographically secure 6-digit OTP preserving leading zeros."""
    length = get_otp_setting("OTP_LENGTH", 6)
    return f"{secrets.randbelow(10 ** length):0{length}d}"


def hash_otp(otp):
    """Hash an OTP using Django's configured password hasher (PBKDF2 with random salt)."""
    return make_password(otp)


def verify_otp_hash(otp, otp_hash):
    """Verify a submitted OTP against its stored hash in constant time."""
    if not otp or not otp_hash:
        return False
    return check_password(otp, otp_hash)


def hash_signup_token(raw_token):
    """Hash a high-entropy random signup authorization token using SHA-256."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_signup_token():
    """Return (raw_token, token_hash) for short-lived server-side signup authorization."""
    raw_token = secrets.token_urlsafe(32)
    return raw_token, hash_signup_token(raw_token)


def check_ip_rate_limit(scope, identifier, limit=None, window_seconds=None):
    """
    Sliding-bucket counter in Django cache for endpoint-level IP/key throttling.
    Returns (allowed: bool, retry_after_seconds: int).
    """
    if limit is None:
        limit = get_otp_setting("AUTH_IP_RATE_LIMIT", 30)
    if window_seconds is None:
        window_seconds = get_otp_setting("AUTH_IP_RATE_LIMIT_WINDOW_SECONDS", 300)

    safe_id = hashlib.sha256(str(identifier).encode("utf-8")).hexdigest()[:24]
    key = f"athena_rl:{scope}:{safe_id}"
    added = cache.add(key, 1, timeout=window_seconds)
    if added:
        return True, 0
    try:
        count = cache.incr(key)
    except ValueError:
        cache.set(key, 1, timeout=window_seconds)
        return True, 0
    if count > limit:
        return False, window_seconds
    return True, 0


def check_otp_send_rate_limits(email, purpose, ip_address):
    """
    Enforce resend cooldown, per-email rate limit, and per-IP rate limit
    using persistent EmailOTP records (works across multiple workers).
    Returns (allowed: bool, error_message: str | None, retry_after: int).
    """
    now = timezone.now()
    cooldown_seconds = get_otp_setting("OTP_RESEND_COOLDOWN_SECONDS", 60)
    window_minutes = get_otp_setting("OTP_RATE_LIMIT_WINDOW_MINUTES", 15)
    email_limit = get_otp_setting("OTP_EMAIL_RATE_LIMIT", 5)
    ip_limit = get_otp_setting("OTP_IP_RATE_LIMIT", 15)

    # 1. Resend cooldown for this (email, purpose)
    last_otp = (
        EmailOTP.objects.filter(email=email, purpose=purpose)
        .order_by("-created_at", "-id")
        .first()
    )
    if last_otp:
        elapsed = (now - last_otp.created_at).total_seconds()
        if elapsed < cooldown_seconds:
            retry_after = max(1, int(cooldown_seconds - elapsed))
            return (
                False,
                f"Please wait {retry_after} seconds before requesting another verification code.",
                retry_after,
            )

    window_start = now - timedelta(minutes=window_minutes)

    # 2. Per-email rate limit within window
    email_count = EmailOTP.objects.filter(
        email=email,
        purpose=purpose,
        created_at__gte=window_start,
    ).count()
    if email_count >= email_limit:
        return (
            False,
            "Too many verification code requests for this email. Please try again later.",
            window_minutes * 60,
        )

    # 3. Per-IP rate limit within window
    if ip_address and ip_address != "unknown":
        ip_count = EmailOTP.objects.filter(
            ip_address=ip_address,
            created_at__gte=window_start,
        ).count()
        if ip_count >= ip_limit:
            return (
                False,
                "Too many verification code requests from your network. Please try again later.",
                window_minutes * 60,
            )

    return True, None, 0


def send_otp_email(to_email, otp, purpose, institution_name=None):
    """Render and deliver an Athena-branded OTP email via the central email service."""
    copy = PURPOSE_EMAIL_COPY.get(purpose, PURPOSE_EMAIL_COPY[EmailOTP.PURPOSE_SIGNUP])
    expiry_minutes = get_otp_setting("OTP_EXPIRY_MINUTES", 5)
    sender_name = get_otp_setting("BREVO_SENDER_NAME", "Athena Verification")
    context = {
        "purpose_title": copy["title"],
        "purpose_action": copy["action"],
        "otp": otp,
        "expiry_minutes": expiry_minutes,
        "institution_name": institution_name,
        "sender_name": sender_name,
    }

    text_body = render_to_string("emails/otp_email.txt", context)
    html_body = render_to_string("emails/otp_email.html", context)

    return send_transactional_email(
        recipient=to_email,
        subject=copy["subject"],
        text_content=text_body,
        html_content=html_body,
    )


def create_and_send_otp(email, purpose, ip_address, institution=None):
    """
    Atomically invalidate previous active OTPs for (email, purpose), store a new
    hashed OTP, and send it via SMTP. On SMTP failure, remove the undelivered OTP
    so it cannot be used and raise the error for graceful handling.
    """
    clean_email = normalize_email(email)
    expiry_minutes = get_otp_setting("OTP_EXPIRY_MINUTES", 5)
    otp = generate_otp()
    otp_hashed = hash_otp(otp)
    expires_at = timezone.now() + timedelta(minutes=expiry_minutes)
    safe_ip = ip_address if ip_address and ip_address != "unknown" else None

    with transaction.atomic():
        EmailOTP.objects.filter(
            email=clean_email,
            purpose=purpose,
            is_used=False,
        ).update(is_used=True)

        otp_record = EmailOTP.objects.create(
            email=clean_email,
            institution=institution,
            otp_hash=otp_hashed,
            purpose=purpose,
            ip_address=safe_ip,
            expires_at=expires_at,
        )

    try:
        send_otp_email(
            to_email=clean_email,
            otp=otp,
            purpose=purpose,
            institution_name=institution.name if institution else None,
        )
    except Exception as exc:
        logger.error(
            "Failed to deliver %s OTP email to %s (%s).",
            purpose,
            clean_email,
            type(exc).__name__,
        )
        # Ensure undelivered OTP can never be validated or consumed
        EmailOTP.objects.filter(pk=otp_record.pk).delete()
        raise

    return otp_record


def verify_and_consume_otp(email, otp, purpose, institution=None):
    """
    Atomically verify and consume the latest active OTP for (email, purpose).
    Enforces expiry, max attempts, purpose isolation, institution matching,
    and single-use consumption against concurrent requests.

    Returns (success: bool, otp_record: EmailOTP | None, error: (status_code, message) | None).
    """
    clean_email = normalize_email(email)
    clean_otp = (otp or "").strip()
    expected_length = get_otp_setting("OTP_LENGTH", 6)
    max_attempts = get_otp_setting("OTP_MAX_ATTEMPTS", 5)

    if len(clean_otp) != expected_length or not clean_otp.isdigit():
        return False, None, (400, "Please enter a valid 6-digit verification code.")

    now = timezone.now()
    with transaction.atomic():
        queryset = EmailOTP.objects.select_for_update().filter(
            email=clean_email,
            purpose=purpose,
            is_used=False,
        )
        if institution is not None:
            queryset = queryset.filter(institution=institution)

        otp_record = queryset.order_by("-created_at", "-id").first()
        if not otp_record:
            return (
                False,
                None,
                (400, "Invalid or expired verification code. Please request a new code."),
            )

        if now > otp_record.expires_at:
            otp_record.is_used = True
            otp_record.save(update_fields=["is_used"])
            return (
                False,
                None,
                (400, "This verification code has expired. Please request a new code."),
            )

        if otp_record.attempts >= max_attempts:
            otp_record.is_used = True
            otp_record.save(update_fields=["is_used"])
            return (
                False,
                None,
                (429, "Maximum verification attempts reached. Please request a new code."),
            )

        if not verify_otp_hash(clean_otp, otp_record.otp_hash):
            EmailOTP.objects.filter(pk=otp_record.pk).update(attempts=F("attempts") + 1)
            otp_record.refresh_from_db(fields=["attempts"])
            if otp_record.attempts >= max_attempts:
                EmailOTP.objects.filter(pk=otp_record.pk).update(is_used=True)
                return (
                    False,
                    None,
                    (429, "Maximum verification attempts reached. Please request a new code."),
                )
            remaining = max_attempts - otp_record.attempts
            return (
                False,
                None,
                (400, f"Invalid verification code. {remaining} attempt(s) remaining."),
            )

        # Conditional atomic update prevents double-consumption on concurrent requests
        updated = EmailOTP.objects.filter(pk=otp_record.pk, is_used=False).update(
            is_used=True,
            verified_at=now,
        )
        if updated != 1:
            return (
                False,
                None,
                (400, "This verification code has already been used. Please request a new code."),
            )

        # Invalidate any other unused OTPs for this email & purpose
        EmailOTP.objects.filter(
            email=clean_email,
            purpose=purpose,
            is_used=False,
        ).update(is_used=True)

        otp_record.is_used = True
        otp_record.verified_at = now
        return True, otp_record, None


def create_signup_authorization(email, institution, otp_record):
    """
    Create a short-lived, single-use server-side signup authorization token
    bound to the verified email and institution. Returns the raw token once.
    """
    clean_email = normalize_email(email)
    expiry_minutes = get_otp_setting("SIGNUP_AUTH_EXPIRY_MINUTES", 15)
    raw_token, token_hash = generate_signup_token()
    expires_at = timezone.now() + timedelta(minutes=expiry_minutes)

    with transaction.atomic():
        # Invalidate any prior unused signup authorizations for this email
        SignupAuthorization.objects.filter(email=clean_email, is_used=False).update(is_used=True)
        SignupAuthorization.objects.create(
            email=clean_email,
            institution=institution,
            token_hash=token_hash,
            otp_record=otp_record,
            expires_at=expires_at,
        )

    return raw_token, expiry_minutes * 60


def consume_signup_authorization(raw_token, email, institution_id):
    """
    Atomically validate and consume a signup authorization token.
    Ensures exact match on email, institution, expiry, and single-use status.
    Returns (success: bool, error_message: str | None).
    """
    if not raw_token:
        return False, "Email verification is required before completing registration."

    clean_email = normalize_email(email)
    token_hash = hash_signup_token(raw_token.strip())
    now = timezone.now()

    auth_record = (
        SignupAuthorization.objects.select_for_update()
        .filter(token_hash=token_hash, is_used=False)
        .first()
    )
    if not auth_record:
        return False, "Invalid or already used verification session. Please verify your email again."

    if auth_record.email != clean_email or auth_record.institution_id != institution_id:
        return False, "Verification session does not match this email or institution."

    if now > auth_record.expires_at:
        auth_record.is_used = True
        auth_record.save(update_fields=["is_used"])
        return False, "Verification session has expired. Please verify your email again."

    updated = SignupAuthorization.objects.filter(pk=auth_record.pk, is_used=False).update(
        is_used=True,
        used_at=now,
    )
    if updated != 1:
        return False, "Verification session has already been used. Please verify your email again."

    return True, None
