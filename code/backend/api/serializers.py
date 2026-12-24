from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from core.models import (
    Building,
    Course,
    Department,
    EmailOTP,
    Event,
    Faculty,
    Floor,
    Institution,
    Reminder,
    Room,
    Society,
    Student,
)

from .otp_service import is_email_in_domain, normalize_domain, normalize_email


class UserPublicSerializer(serializers.ModelSerializer):
    """The `user` object shape returned alongside the auth token."""
    name = serializers.SerializerMethodField()
    institutionId = serializers.SerializerMethodField()
    rollNumber = serializers.SerializerMethodField()
    isVerified = serializers.SerializerMethodField()
    role = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["id", "email", "name", "institutionId", "rollNumber", "isVerified", "role"]

    def get_name(self, obj):
        if hasattr(obj, "admin_profile") and obj.admin_profile:
            return obj.admin_profile.name
        if hasattr(obj, "student_profile") and obj.student_profile:
            return obj.student_profile.name
        return obj.get_full_name() or obj.username

    def get_institutionId(self, obj):
        if hasattr(obj, "admin_profile") and obj.admin_profile:
            return obj.admin_profile.institution_id
        if hasattr(obj, "student_profile") and obj.student_profile:
            return obj.student_profile.institution_id
        return None

    def get_rollNumber(self, obj):
        if hasattr(obj, "student_profile") and obj.student_profile:
            return obj.student_profile.roll_number
        return None

    def get_isVerified(self, obj):
        if hasattr(obj, "admin_profile") and obj.admin_profile:
            return True
        if hasattr(obj, "student_profile") and obj.student_profile:
            return obj.student_profile.is_verified
        return False

    def get_role(self, obj):
        if hasattr(obj, "admin_profile") or obj.is_staff or obj.is_superuser:
            return "admin"
        return "student"


def _validate_institution_and_email(email, institution_id):
    """Ensure institution exists, has an email_domain, and email matches exactly."""
    institution = Institution.objects.filter(id=institution_id).first()
    if not institution:
        raise serializers.ValidationError({"institution_id": "Institution not found."})
    domain = normalize_domain(institution.email_domain)
    if not domain:
        raise serializers.ValidationError(
            {"institution_id": "This institution does not have an email domain configured."}
        )
    if not is_email_in_domain(email, domain):
        raise serializers.ValidationError(
            {"email": f"Email must belong to the @{domain} domain for {institution.name}."}
        )
    return institution


def _run_password_validators(password, email="", name=""):
    temp_user = User(username=email or "", email=email or "", first_name=name or "")
    try:
        validate_password(password, user=temp_user)
    except DjangoValidationError as exc:
        raise serializers.ValidationError(list(exc.messages))


class RegisterSendOtpSerializer(serializers.Serializer):
    email = serializers.EmailField()
    institution_id = serializers.IntegerField()

    def validate_email(self, value):
        return normalize_email(value)

    def validate(self, attrs):
        email = attrs["email"]
        institution = _validate_institution_and_email(email, attrs["institution_id"])
        if User.objects.filter(email__iexact=email).exists():
            raise serializers.ValidationError(
                {"email": "An account with this institutional email already exists. Please sign in."}
            )
        attrs["institution"] = institution
        return attrs


class RegisterVerifyOtpSerializer(serializers.Serializer):
    email = serializers.EmailField()
    institution_id = serializers.IntegerField()
    otp = serializers.CharField(max_length=6, min_length=6)

    def validate_email(self, value):
        return normalize_email(value)

    def validate_otp(self, value):
        clean = value.strip()
        if len(clean) != 6 or not clean.isdigit():
            raise serializers.ValidationError("Verification code must be exactly 6 digits.")
        return clean

    def validate(self, attrs):
        institution = _validate_institution_and_email(attrs["email"], attrs["institution_id"])
        attrs["institution"] = institution
        return attrs


class RegisterCompleteSerializer(serializers.Serializer):
    email = serializers.EmailField()
    institution_id = serializers.IntegerField()
    signup_token = serializers.CharField(write_only=True, min_length=16)
    name = serializers.CharField(max_length=255)
    password = serializers.CharField(write_only=True)
    confirm_password = serializers.CharField(write_only=True)

    def validate_email(self, value):
        return normalize_email(value)

    def validate_name(self, value):
        clean = value.strip()
        if not clean:
            raise serializers.ValidationError("Full name is required.")
        return clean

    def validate(self, attrs):
        email = attrs["email"]
        institution = _validate_institution_and_email(email, attrs["institution_id"])
        if attrs["password"] != attrs["confirm_password"]:
            raise serializers.ValidationError({"confirm_password": "Passwords do not match."})
        try:
            _run_password_validators(attrs["password"], email=email, name=attrs["name"])
        except serializers.ValidationError as exc:
            raise serializers.ValidationError({"password": exc.detail})
        if User.objects.filter(email__iexact=email).exists():
            raise serializers.ValidationError(
                {"email": "An account with this email already exists."}
            )
        attrs["institution"] = institution
        return attrs


class SendOtpSerializer(serializers.Serializer):
    """Legacy-compatible OTP request serializer (routes securely by purpose)."""
    email = serializers.EmailField()
    purpose = serializers.ChoiceField(
        choices=["register", "reset_password", "login", "SIGNUP", "LOGIN", "RESET_PASSWORD"]
    )
    institution_id = serializers.IntegerField(required=False)

    def validate_email(self, value):
        return normalize_email(value)


class RegisterSerializer(serializers.Serializer):
    """Legacy-compatible registration serializer; OTP or signup_token is strictly mandatory."""
    name = serializers.CharField(max_length=255)
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)
    confirm_password = serializers.CharField(write_only=True, required=False)
    institution_id = serializers.IntegerField()
    otp = serializers.CharField(max_length=6, min_length=6, required=False)
    signup_token = serializers.CharField(write_only=True, required=False)

    def validate_email(self, value):
        return normalize_email(value)

    def validate_name(self, value):
        clean = value.strip()
        if not clean:
            raise serializers.ValidationError("Full name is required.")
        return clean

    def validate(self, attrs):
        email = attrs["email"]
        institution = _validate_institution_and_email(email, attrs["institution_id"])
        if User.objects.filter(email__iexact=email).exists():
            raise serializers.ValidationError(
                {"email": "An account with this email already exists."}
            )
        if "confirm_password" in attrs and attrs["password"] != attrs["confirm_password"]:
            raise serializers.ValidationError({"confirm_password": "Passwords do not match."})
        try:
            _run_password_validators(attrs["password"], email=email, name=attrs["name"])
        except serializers.ValidationError as exc:
            raise serializers.ValidationError({"password": exc.detail})
        if not attrs.get("otp") and not attrs.get("signup_token"):
            raise serializers.ValidationError(
                {"otp": "Email OTP verification is mandatory to create an account."}
            )
        if attrs.get("otp"):
            clean_otp = attrs["otp"].strip()
            if len(clean_otp) != 6 or not clean_otp.isdigit():
                raise serializers.ValidationError(
                    {"otp": "Verification code must be exactly 6 digits."}
                )
            attrs["otp"] = clean_otp
        attrs["institution"] = institution
        return attrs


class ResetPasswordSerializer(serializers.Serializer):
    email = serializers.EmailField()
    otp = serializers.CharField(max_length=6, min_length=6)
    new_password = serializers.CharField(write_only=True)

    def validate_email(self, value):
        return normalize_email(value)

    def validate_otp(self, value):
        clean = value.strip()
        if len(clean) != 6 or not clean.isdigit():
            raise serializers.ValidationError("Verification code must be exactly 6 digits.")
        return clean

    def validate(self, attrs):
        try:
            _run_password_validators(attrs["new_password"], email=attrs["email"])
        except serializers.ValidationError as exc:
            raise serializers.ValidationError({"new_password": exc.detail})
        return attrs


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)

    def validate_email(self, value):
        return normalize_email(value)


class LoginSendOtpSerializer(serializers.Serializer):
    email = serializers.EmailField()

    def validate_email(self, value):
        return normalize_email(value)


class LoginVerifyOtpSerializer(serializers.Serializer):
    email = serializers.EmailField()
    otp = serializers.CharField(max_length=6, min_length=6)

    def validate_email(self, value):
        return normalize_email(value)

    def validate_otp(self, value):
        clean = value.strip()
        if len(clean) != 6 or not clean.isdigit():
            raise serializers.ValidationError("Verification code must be exactly 6 digits.")
        return clean


class EmailVerifySendOtpSerializer(serializers.Serializer):
    email = serializers.EmailField()

    def validate_email(self, value):
        return normalize_email(value)


class EmailVerifyConfirmSerializer(serializers.Serializer):
    email = serializers.EmailField()
    otp = serializers.CharField(max_length=6, min_length=6)

    def validate_email(self, value):
        return normalize_email(value)

    def validate_otp(self, value):
        clean = value.strip()
        if len(clean) != 6 or not clean.isdigit():
            raise serializers.ValidationError("Verification code must be exactly 6 digits.")
        return clean


class InstitutionSerializer(serializers.ModelSerializer):
    domain = serializers.CharField(source="email_domain", read_only=True)

    class Meta:
        model = Institution
        fields = ["id", "name", "email_domain", "domain", "address"]


class DepartmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Department
        fields = ["id", "department_name", "institution"]


class CourseSerializer(serializers.ModelSerializer):
    department_name = serializers.CharField(source="department.department_name", read_only=True)
    # Aliases so the frontend can seamlessly read either code/name or course_code/course_name
    code = serializers.CharField(source="course_code", read_only=True)
    name = serializers.CharField(source="course_name", read_only=True)
    faculty = serializers.CharField(source="semester", read_only=True)
    syllabusLink = serializers.SerializerMethodField()

    class Meta:
        model = Course
        fields = [
            "id", "course_code", "course_name",
            "code", "name",
            "credits", "semester", "faculty",
            "syllabusLink",
            "department", "department_name",
        ]

    def get_syllabusLink(self, obj):
        return obj.syllabus_link or "https://www.thapar.edu/upload/files/BECSE_2024.pdf"


class FacultySerializer(serializers.ModelSerializer):
    department_name = serializers.CharField(source="department.department_name", read_only=True)
    departmentCode = serializers.SerializerMethodField()

    class Meta:
        model = Faculty
        fields = [
            "id", "name", "designation", "email", "contact", "office",
            "department", "department_name", "departmentCode",
        ]

    def get_departmentCode(self, obj):
        name = obj.department.department_name if obj.department else ""
        code_map = {
            "Computer Science & Engineering": "CSED",
            "Electronics & Communication Engineering": "ECED",
            "Electrical & Instrumentation Engineering": "EIED",
            "Mechanical Engineering": "MED",
            "Civil Engineering": "CED",
            "Chemical Engineering": "CHED",
            "Biotechnology": "BTD",
        }
        return code_map.get(name, name)


class EventSerializer(serializers.ModelSerializer):
    # Aliases so the frontend can seamlessly read title, date, venue
    title = serializers.CharField(source="event_name", read_only=True)
    date = serializers.CharField(source="event_date", read_only=True)
    venue = serializers.CharField(source="location", read_only=True)
    description = serializers.SerializerMethodField()

    class Meta:
        model = Event
        fields = [
            "id", "event_name", "event_date", "location", "institution",
            "title", "date", "venue", "description",
        ]

    def get_description(self, obj):
        return f"Campus event at {obj.location or 'Auditorium'}."


class SocietySerializer(serializers.ModelSerializer):
    # Aliases so the frontend can seamlessly read name and events
    name = serializers.CharField(source="society_name", read_only=True)
    events = serializers.SerializerMethodField()

    class Meta:
        model = Society
        fields = [
            "id", "society_name", "description", "faculty_coordinator", "institution",
            "name", "events",
        ]

    def get_events(self, obj):
        return []


class RoomSerializer(serializers.ModelSerializer):
    class Meta:
        model = Room
        fields = [
            "id", "room_number", "room_name", "room_type",
            "x_coordinate", "y_coordinate", "z_coordinate",
        ]


class FloorSerializer(serializers.ModelSerializer):
    rooms = RoomSerializer(many=True, read_only=True)

    class Meta:
        model = Floor
        fields = ["id", "floor_number", "rooms"]


class BuildingSerializer(serializers.ModelSerializer):
    """Matches the nested shape `map.js` expects for the campus map."""
    floors = FloorSerializer(many=True, read_only=True)

    class Meta:
        model = Building
        fields = ["id", "building_name", "institution", "floors"]


class ReminderSerializer(serializers.ModelSerializer):
    studentId = serializers.IntegerField(source="student_id", read_only=True)
    date = serializers.CharField(source="reminder_date", required=False, allow_blank=True, allow_null=True)
    note = serializers.CharField(source="description", required=False, allow_blank=True, allow_null=True)

    class Meta:
        model = Reminder
        fields = ["id", "studentId", "title", "reminder_date", "description", "date", "note"]

    def create(self, validated_data):
        request = self.context.get("request")
        if request and hasattr(request.user, "student_profile"):
            validated_data["student"] = request.user.student_profile
        return super().create(validated_data)


class ProfileUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255, required=False)
    rollNumber = serializers.CharField(max_length=50, required=False, allow_blank=True, allow_null=True)
    roll_number = serializers.CharField(max_length=50, required=False, allow_blank=True, allow_null=True)


class QuerySerializer(serializers.Serializer):
    question = serializers.CharField()
