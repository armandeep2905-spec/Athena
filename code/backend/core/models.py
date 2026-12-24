from django.contrib.auth.models import User
from django.db import models


class Institution(models.Model):
    name = models.CharField(max_length=255)
    email_domain = models.CharField(max_length=255, blank=True, null=True)
    address = models.TextField(blank=True, null=True)

    def __str__(self):
        return self.name


class Student(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="student_profile")
    institution = models.ForeignKey(Institution, on_delete=models.CASCADE, related_name="students")
    name = models.CharField(max_length=255)
    roll_number = models.CharField(max_length=50, blank=True, null=True)
    is_verified = models.BooleanField(default=False)

    def __str__(self):
        return self.name


class Admin(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="admin_profile")
    institution = models.ForeignKey(Institution, on_delete=models.CASCADE, related_name="admins")
    name = models.CharField(max_length=255)

    def __str__(self):
        return self.name


class Department(models.Model):
    institution = models.ForeignKey(Institution, on_delete=models.CASCADE, related_name="departments")
    department_name = models.CharField(max_length=255)

    def __str__(self):
        return self.department_name


class Course(models.Model):
    department = models.ForeignKey(Department, on_delete=models.CASCADE, related_name="courses")
    course_code = models.CharField(max_length=50)
    course_name = models.CharField(max_length=255)
    credits = models.FloatField(blank=True, null=True)
    semester = models.CharField(max_length=100, blank=True, null=True)
    syllabus_link = models.CharField(max_length=500, blank=True, null=True)

    def __str__(self):
        return f"{self.course_code} — {self.course_name}"


class Faculty(models.Model):
    department = models.ForeignKey(Department, on_delete=models.CASCADE, related_name="faculty_members")
    name = models.CharField(max_length=255)
    designation = models.CharField(max_length=255, blank=True, null=True)
    email = models.CharField(max_length=255, blank=True, null=True)
    contact = models.CharField(max_length=255, blank=True, null=True)
    office = models.CharField(max_length=255, blank=True, null=True)

    def __str__(self):
        return f"{self.name} ({self.department.department_name})"


class Building(models.Model):
    institution = models.ForeignKey(Institution, on_delete=models.CASCADE, related_name="buildings")
    building_name = models.CharField(max_length=255)

    def __str__(self):
        return self.building_name


class Floor(models.Model):
    building = models.ForeignKey(Building, on_delete=models.CASCADE, related_name="floors")
    floor_number = models.IntegerField()

    def __str__(self):
        return f"{self.building.building_name} — Floor {self.floor_number}"


class Room(models.Model):
    floor = models.ForeignKey(Floor, on_delete=models.CASCADE, related_name="rooms")
    room_number = models.CharField(max_length=50)
    room_name = models.CharField(max_length=255, blank=True, null=True)
    room_type = models.CharField(max_length=100, blank=True, null=True)
    x_coordinate = models.FloatField(blank=True, null=True)
    y_coordinate = models.FloatField(blank=True, null=True)
    z_coordinate = models.FloatField(blank=True, null=True)

    def __str__(self):
        return self.room_name or self.room_number


class Event(models.Model):
    institution = models.ForeignKey(Institution, on_delete=models.CASCADE, related_name="events")
    event_name = models.CharField(max_length=255)
    event_date = models.CharField(max_length=100, blank=True, null=True)
    location = models.CharField(max_length=255, blank=True, null=True)

    def __str__(self):
        return self.event_name


class KnowledgeDocument(models.Model):
    institution = models.ForeignKey(Institution, on_delete=models.CASCADE, related_name="knowledge_documents")
    title = models.CharField(max_length=255)
    file_path = models.CharField(max_length=500, blank=True, null=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.title


class Society(models.Model):
    institution = models.ForeignKey(Institution, on_delete=models.CASCADE, related_name="societies")
    society_name = models.CharField(max_length=255)
    description = models.TextField(blank=True, null=True)
    faculty_coordinator = models.CharField(max_length=255, blank=True, null=True)

    def __str__(self):
        return self.society_name


class SocietyMember(models.Model):
    society = models.ForeignKey(Society, on_delete=models.CASCADE, related_name="members")
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="society_memberships")
    role = models.CharField(max_length=100, default="Member")

    def __str__(self):
        return f"{self.student.name} @ {self.society.society_name}"


class Reminder(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="reminders")
    title = models.CharField(max_length=255)
    reminder_date = models.CharField(max_length=100, blank=True, null=True)
    description = models.TextField(blank=True, null=True)

    def __str__(self):
        return self.title


class EmailOTP(models.Model):
    PURPOSE_SIGNUP = "SIGNUP"
    PURPOSE_LOGIN = "LOGIN"
    PURPOSE_RESET_PASSWORD = "RESET_PASSWORD"
    PURPOSE_EMAIL_VERIFY = "EMAIL_VERIFY"

    PURPOSE_CHOICES = (
        (PURPOSE_SIGNUP, "Signup Verification"),
        (PURPOSE_LOGIN, "Login Verification"),
        (PURPOSE_RESET_PASSWORD, "Password Reset"),
        (PURPOSE_EMAIL_VERIFY, "Email Re-Verification"),
    )

    email = models.EmailField(db_index=True)
    institution = models.ForeignKey(
        Institution,
        on_delete=models.CASCADE,
        related_name="email_otps",
        null=True,
        blank=True,
    )
    otp_hash = models.CharField(max_length=128)
    purpose = models.CharField(max_length=20, choices=PURPOSE_CHOICES)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    is_used = models.BooleanField(default=False)
    verified_at = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveIntegerField(default=0)

    class Meta:
        indexes = [
            models.Index(fields=["email", "purpose", "is_used"]),
            models.Index(fields=["email", "created_at"]),
            models.Index(fields=["ip_address", "created_at"]),
        ]

    def is_valid(self):
        from django.utils import timezone
        return not self.is_used and timezone.now() <= self.expires_at and self.attempts < 5

    def __str__(self):
        return f"{self.email} ({self.purpose}) [{self.created_at:%Y-%m-%d %H:%M}]"


class SignupAuthorization(models.Model):
    """Short-lived, single-use server-side proof of verified email ownership for signup."""

    email = models.EmailField(db_index=True)
    institution = models.ForeignKey(
        Institution,
        on_delete=models.CASCADE,
        related_name="signup_authorizations",
    )
    token_hash = models.CharField(max_length=64, unique=True, db_index=True)
    otp_record = models.ForeignKey(
        EmailOTP,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="signup_authorizations",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    is_used = models.BooleanField(default=False)
    used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["email", "institution", "is_used"]),
        ]

    def is_valid(self):
        from django.utils import timezone
        return not self.is_used and timezone.now() <= self.expires_at

    def __str__(self):
        return f"SignupAuth({self.email}, inst={self.institution_id}, used={self.is_used})"
