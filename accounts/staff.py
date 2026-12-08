from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import mixins, serializers, viewsets

from .models import User
from .serializers import normalize_phone
from .tenancy import HasRole

STAFF_ROLES = ["manager", "warden", "accountant", "cook", "maintenance"]


class StaffSerializer(serializers.ModelSerializer):
    phone = serializers.CharField()
    email = serializers.EmailField(required=False, allow_blank=True, allow_null=True)
    role = serializers.ChoiceField(choices=STAFF_ROLES)
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    class Meta:
        model = User
        fields = ("id", "full_name", "phone", "email", "role", "is_active", "password")
        read_only_fields = ("is_active",)

    def validate_phone(self, value):
        phone = normalize_phone(value)
        if User.objects.filter(phone=phone).exists():
            raise serializers.ValidationError("An account with this phone number already exists.")
        return phone

    def validate_email(self, value):
        value = (value or "").strip().lower()
        if value and User.objects.filter(email=value).exists():
            raise serializers.ValidationError("An account with this email already exists.")
        return value or None

    def validate(self, attrs):
        try:
            validate_password(attrs["password"], User(full_name=attrs["full_name"], phone=attrs["phone"]))
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": list(exc.messages)})
        return attrs

    def create(self, data):
        password, phone = data.pop("password"), data.pop("phone")
        org = self.context["request"].user.organization
        return User.objects.create_user(phone=phone, password=password, organization=org, **data)


class StaffToggleSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ("is_active",)


class StaffViewSet(mixins.ListModelMixin, mixins.CreateModelMixin, mixins.UpdateModelMixin, viewsets.GenericViewSet):
    """Owners create and deactivate staff accounts. Managers can view them."""

    permission_classes = [HasRole]
    roles = ()
    read_roles = {"manager"}
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        return User.objects.filter(organization_id=self.request.user.organization_id).exclude(role=User.Role.OWNER).order_by("full_name")

    def get_serializer_class(self):
        return StaffToggleSerializer if self.action in ("update", "partial_update") else StaffSerializer
