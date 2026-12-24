# Generated manually for Athena OTP security upgrade (non-destructive)

from django.db import migrations, models
import django.db.models.deletion


def invalidate_legacy_otps(apps, schema_editor):
    """Mark any pre-upgrade plaintext EmailOTP records as used so they cannot be accepted."""
    EmailOTP = apps.get_model("core", "EmailOTP")
    EmailOTP.objects.all().update(is_used=True)


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0004_emailotp"),
    ]

    operations = [
        migrations.RunPython(invalidate_legacy_otps, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name="emailotp",
            name="otp",
        ),
        migrations.AddField(
            model_name="emailotp",
            name="institution",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="email_otps",
                to="core.institution",
            ),
        ),
        migrations.AddField(
            model_name="emailotp",
            name="ip_address",
            field=models.GenericIPAddressField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="emailotp",
            name="otp_hash",
            field=models.CharField(default="", max_length=128),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="emailotp",
            name="verified_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AlterField(
            model_name="emailotp",
            name="attempts",
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AlterField(
            model_name="emailotp",
            name="purpose",
            field=models.CharField(
                choices=[
                    ("SIGNUP", "Signup Verification"),
                    ("LOGIN", "Login Verification"),
                    ("RESET_PASSWORD", "Password Reset"),
                    ("EMAIL_VERIFY", "Email Re-Verification"),
                ],
                max_length=20,
            ),
        ),
        migrations.AddIndex(
            model_name="emailotp",
            index=models.Index(
                fields=["email", "created_at"],
                name="core_emailo_email_d97035_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="emailotp",
            index=models.Index(
                fields=["ip_address", "created_at"],
                name="core_emailo_ip_addr_51bd9d_idx",
            ),
        ),
        migrations.CreateModel(
            name="SignupAuthorization",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("email", models.EmailField(db_index=True, max_length=254)),
                (
                    "token_hash",
                    models.CharField(db_index=True, max_length=64, unique=True),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("expires_at", models.DateTimeField()),
                ("is_used", models.BooleanField(default=False)),
                ("used_at", models.DateTimeField(blank=True, null=True)),
                (
                    "institution",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="signup_authorizations",
                        to="core.institution",
                    ),
                ),
                (
                    "otp_record",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="signup_authorizations",
                        to="core.emailotp",
                    ),
                ),
            ],
            options={
                "indexes": [
                    models.Index(
                        fields=["email", "institution", "is_used"],
                        name="core_signup_email_0902d1_idx",
                    ),
                ],
            },
        ),
    ]
