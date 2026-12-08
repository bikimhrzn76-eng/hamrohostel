from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.response import Response

from accounts.tenancy import TenantSerializer, TenantViewSet
from .models import LeaveRequest, Visitor

STAFF = {"manager", "warden"}


class VisitorSerializer(TenantSerializer):
    resident_name = serializers.CharField(source="resident.full_name", read_only=True)
    inside = serializers.SerializerMethodField()

    class Meta:
        model = Visitor
        fields = ("id", "resident", "resident_name", "visitor_name", "phone", "purpose", "checked_in_at", "checked_out_at", "inside")
        read_only_fields = ("checked_in_at", "checked_out_at")

    def get_inside(self, v):
        return v.checked_out_at is None


class LeaveSerializer(TenantSerializer):
    resident_name = serializers.CharField(source="resident.full_name", read_only=True)
    overdue = serializers.SerializerMethodField()

    class Meta:
        model = LeaveRequest
        fields = ("id", "resident", "resident_name", "reason", "leave_from", "expected_return", "status", "overdue", "returned_at")
        read_only_fields = ("status", "returned_at")

    def get_overdue(self, leave):
        return leave.status == LeaveRequest.Status.APPROVED and leave.expected_return < timezone.now()

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if "expected_return" in attrs and "leave_from" in attrs and attrs["expected_return"] <= attrs["leave_from"]:
            raise serializers.ValidationError({"expected_return": "The return time must be after the leave time."})
        return attrs


class VisitorViewSet(TenantViewSet):
    queryset = Visitor.objects.select_related("resident")
    serializer_class = VisitorSerializer
    roles = read_roles = STAFF

    def get_queryset(self):
        qs = super().get_queryset()
        return qs.filter(checked_out_at__isnull=True) if self.request.query_params.get("inside") else qs

    def perform_create(self, serializer):
        serializer.save(organization=self.request.user.organization, recorded_by=self.request.user)

    @action(detail=True, methods=["post"])
    def check_out(self, request, pk=None):
        v = self.get_object()
        if v.checked_out_at:
            return Response({"detail": "This visitor has already checked out."}, status=400)
        v.checked_out_at = timezone.now()
        v.save(update_fields=["checked_out_at"])
        return Response(self.get_serializer(v).data)


class LeaveViewSet(TenantViewSet):
    queryset = LeaveRequest.objects.select_related("resident")
    serializer_class = LeaveSerializer
    roles = read_roles = STAFF

    def get_queryset(self):
        qs, status = super().get_queryset(), self.request.query_params.get("status")
        return qs.filter(status=status) if status else qs

    def _move(self, request, allowed_from, to):
        leave = self.get_object()
        if leave.status != allowed_from:
            return Response({"detail": f"Only {allowed_from} requests can be changed this way."}, status=400)
        leave.status = to
        if to == LeaveRequest.Status.RETURNED:
            leave.returned_at = timezone.now()
        else:
            leave.decided_by = request.user
        leave.save()
        return Response(self.get_serializer(leave).data)

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        return self._move(request, LeaveRequest.Status.PENDING, LeaveRequest.Status.APPROVED)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        return self._move(request, LeaveRequest.Status.PENDING, LeaveRequest.Status.REJECTED)

    @action(detail=True, methods=["post"])
    def mark_returned(self, request, pk=None):
        return self._move(request, LeaveRequest.Status.APPROVED, LeaveRequest.Status.RETURNED)
