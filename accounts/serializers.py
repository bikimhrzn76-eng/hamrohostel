import re

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from rest_framework import serializers

from .models import Organization, User

PHONE_RE = re.compile(r"^(?:\+?977)?(9[78]\d{8})$")


def normalize_phone(raw: str) -> str:
    m = PHONE_RE.match(re.sub(r"[\s-]", "", raw or ""))
    if not m:
        raise serializers.ValidationError("Enter a valid Nepal mobile number, like 98XXXXXXXX.")
    return "+977" + m.group(1)


class OrganizationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Organization
        fields = ("id", "name", "city")


class UserSerializer(serializers.ModelSerializer):
    organization = OrganizationSerializer(read_only=True)

    class Meta:
        model = User
        fields = ("id", "full_name", "phone", "email", "role", "organization")


class LoginSerializer(serializers.Serializer):
    identifier = serializers.CharField()
    password = serializers.CharField(trim_whitespace=False)
    remember = serializers.BooleanField(required=False, default=False)


class RegisterSerializer(serializers.Serializer):
    """Owner signup: creates the organization (tenant) and its first owner."""

    full_name = serializers.CharField(max_length=120)
    phone = serializers.CharField()
    email = serializers.EmailField(required=False, allow_blank=True)
    hostel_name = serializers.CharField(max_length=160)
    city = serializers.CharField(max_length=80)
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate_phone(self, value):
        phone = normalize_phone(value)
        if User.objects.filter(phone=phone).exists():
            raise serializers.ValidationError("An account with this phone number already exists.")
        return phone

    def validate_email(self, value):
        value = value.strip().lower()
        if value and User.objects.filter(email=value).exists():
            raise serializers.ValidationError("An account with this email already exists.")
        return value or None

    def validate(self, attrs):
        candidate = User(full_name=attrs["full_name"], phone=attrs["phone"], email=attrs.get("email"))
        try:
            validate_password(attrs["password"], candidate)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": list(exc.messages)})
        return attrs

    @transaction.atomic
    def create(self, data):
        org = Organization.objects.create(name=data["hostel_name"], city=data["city"])
        return User.objects.create_user(
            phone=data["phone"],
            password=data["password"],
            full_name=data["full_name"],
            email=data.get("email"),
            role=User.Role.OWNER,
            organization=org,
        )


class AdminOrganizationSerializer(serializers.ModelSerializer):
    """What a platform admin sees about a registered hostel: no resident or financial data."""

    owner = serializers.SerializerMethodField()
    members = serializers.IntegerField(source="member_count", read_only=True)

    class Meta:
        model = Organization
        fields = ("id", "name", "city", "created_at", "owner", "members")

    def get_owner(self, org):
        owner = org.owners[0] if org.owners else None
        if not owner:
            return None
        return {"full_name": owner.full_name, "phone": owner.phone, "email": owner.email}
