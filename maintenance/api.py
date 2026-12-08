from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.db.models import Q
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.response import Response

from accounts.tenancy import TenantSerializer, TenantViewSet
from .models import Asset, Ticket

STAFF = {"manager", "warden", "maintenance"}


class AssetSerializer(TenantSerializer):
    flags = serializers.SerializerMethodField()

    class Meta:
        model = Asset
        fields = ("id", "name", "location", "purchased_on", "warranty_until", "service_interval_days", "last_service_on", "next_service_on", "flags")

    def get_flags(self, a):
        today, flags = timezone.localdate(), []
        if a.next_service_on:
            if a.next_service_on < today:
                flags.append("service_overdue")
            elif a.next_service_on <= today + timedelta(days=14):
                flags.append("service_soon")
        if a.warranty_until and today <= a.warranty_until <= today + timedelta(days=30):
            flags.append("warranty_expiring")
        return flags

    def create(self, data):
        if data.get("service_interval_days") and data.get("last_service_on") and not data.get("next_service_on"):
            data["next_service_on"] = data["last_service_on"] + timedelta(days=data["service_interval_days"])
        return super().create(data)


class TicketSerializer(TenantSerializer):
    asset_name = serializers.SerializerMethodField()
    assigned_name = serializers.SerializerMethodField()

    class Meta:
        model = Ticket
        fields = ("id", "title", "description", "priority", "status", "asset", "asset_name", "assigned_to", "assigned_name", "cost", "created_at", "closed_at")
        read_only_fields = ("status", "cost", "created_at", "closed_at")

    def get_asset_name(self, t):
        return t.asset.name if t.asset_id else None

    def get_assigned_name(self, t):
        return t.assigned_to.full_name if t.assigned_to_id else None


class AssetViewSet(TenantViewSet):
    queryset = Asset.objects.all()
    serializer_class = AssetSerializer
    roles = {"manager", "warden"}
    read_roles = STAFF

    def get_queryset(self):
        qs = super().get_queryset()
        if self.request.query_params.get("due"):
            today = timezone.localdate()
            qs = qs.filter(Q(next_service_on__lte=today + timedelta(days=14)) | Q(warranty_until__range=(today, today + timedelta(days=30))))
        return qs


class TicketViewSet(TenantViewSet):
    queryset = Ticket.objects.select_related("asset", "assigned_to")
    serializer_class = TicketSerializer
    roles = read_roles = STAFF

    def get_queryset(self):
        qs, user = super().get_queryset(), self.request.user
        if user.role == "maintenance":  # maintenance staff see only their own work orders
            qs = qs.filter(assigned_to=user)
        status = self.request.query_params.get("status")
        return qs.filter(status=status) if status else qs

    def perform_create(self, serializer):
        serializer.save(organization=self.request.user.organization, created_by=self.request.user)

    @action(detail=True, methods=["post"])
    def start(self, request, pk=None):
        t = self.get_object()
        if t.status != Ticket.Status.OPEN:
            return Response({"detail": "Only an open ticket can be started."}, status=400)
        t.status = Ticket.Status.IN_PROGRESS
        t.save(update_fields=["status"])
        return Response(self.get_serializer(t).data)

    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        t = self.get_object()
        if t.status == Ticket.Status.DONE:
            return Response({"detail": "This ticket is already done."}, status=400)
        cost = request.data.get("cost")
        if cost not in (None, ""):
            try:
                t.cost = Decimal(str(cost))
                if t.cost < 0:
                    raise InvalidOperation
            except InvalidOperation:
                return Response({"cost": "Enter a cost of zero or more."}, status=400)
        t.status, t.closed_at = Ticket.Status.DONE, timezone.now()
        t.save()
        if t.asset_id:  # a finished job counts as a service event for its asset
            a = t.asset
            a.last_service_on = timezone.localdate()
            if a.service_interval_days:
                a.next_service_on = a.last_service_on + timedelta(days=a.service_interval_days)
            a.save()
        return Response(self.get_serializer(t).data)
