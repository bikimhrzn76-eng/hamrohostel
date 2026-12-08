from django.db.models import Prefetch, Q
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.tenancy import HasRole, TenantSerializer, TenantViewSet, scoped_or_none
from structure.models import Bed, Building, Room
from .models import OPEN, Admission, Enquiry, Resident, open_admissions

STAFF = {"manager", "warden"}
READERS = {"manager", "warden", "accountant"}


class EnquirySerializer(TenantSerializer):
    class Meta:
        model = Enquiry
        fields = ("id", "name", "phone", "notes", "status", "follow_up_date", "created_at")
        read_only_fields = ("created_at",)


class ResidentSerializer(TenantSerializer):
    admission = serializers.SerializerMethodField()

    class Meta:
        model = Resident
        fields = ("id", "full_name", "phone", "email", "guardian_name", "guardian_phone", "admission")

    def get_admission(self, resident):
        open_ = getattr(resident, "open_admissions", None)
        if not open_:
            return None
        a = open_[0]
        return {"id": a.id, "status": a.status, "bed": a.bed.full_label(), "monthly_rent": str(a.monthly_rent)}


class AdmissionSerializer(TenantSerializer):
    resident_name = serializers.CharField(source="resident.full_name", read_only=True)
    bed_label = serializers.CharField(source="bed.full_label", read_only=True)

    class Meta:
        model = Admission
        fields = ("id", "resident", "resident_name", "bed", "bed_label", "status", "start_date", "end_date", "monthly_rent", "deposit")
        read_only_fields = ("status", "end_date")
        extra_kwargs = {"monthly_rent": {"required": False}, "deposit": {"required": False}}

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if self.instance is None:
            bed, resident = attrs["bed"], attrs["resident"]
            if Admission.objects.filter(bed=bed, status__in=OPEN).exists():
                raise serializers.ValidationError({"bed": "This bed is already taken."})
            if Admission.objects.filter(resident=resident, status__in=OPEN).exists():
                raise serializers.ValidationError({"resident": "This resident already has a bed."})
            attrs.setdefault("monthly_rent", bed.room.monthly_rent)
        return attrs

    def update(self, instance, data):
        data.pop("bed", None)  # moving beds goes through the transfer action
        data.pop("resident", None)
        return super().update(instance, data)


class EnquiryViewSet(TenantViewSet):
    queryset = Enquiry.objects.all()
    serializer_class = EnquirySerializer
    roles = STAFF
    read_roles = STAFF

    @action(detail=True, methods=["post"])
    def convert(self, request, pk=None):
        enquiry = self.get_object()
        resident = Resident.objects.create(organization=enquiry.organization, full_name=enquiry.name, phone=enquiry.phone)
        enquiry.status = Enquiry.Status.CONVERTED
        enquiry.save(update_fields=["status"])
        return Response(ResidentSerializer(resident, context={"request": request}).data, status=201)


class ResidentViewSet(TenantViewSet):
    queryset = Resident.objects.prefetch_related(open_admissions())
    serializer_class = ResidentSerializer
    roles = STAFF
    read_roles = READERS

    def get_queryset(self):
        qs, p = super().get_queryset(), self.request.query_params
        if p.get("q"):
            qs = qs.filter(Q(full_name__icontains=p["q"]) | Q(phone__icontains=p["q"]))
        if p.get("active"):
            qs = qs.filter(admissions__status="active").distinct()
        return qs


class AdmissionViewSet(TenantViewSet):
    queryset = Admission.objects.select_related("resident", "bed__room__building")
    serializer_class = AdmissionSerializer
    roles = STAFF
    read_roles = READERS

    def get_queryset(self):
        qs = super().get_queryset()
        status = self.request.query_params.get("status")
        return qs.filter(status=status) if status else qs

    @action(detail=True, methods=["post"])
    def activate(self, request, pk=None):
        a = self.get_object()
        if a.status != Admission.Status.RESERVED:
            return Response({"detail": "Only a reservation can be moved in."}, status=400)
        a.status, a.start_date = Admission.Status.ACTIVE, timezone.localdate()
        a.save()
        return Response(self.get_serializer(a).data)

    @action(detail=True, methods=["post"])
    def end(self, request, pk=None):
        a = self.get_object()
        if a.status == Admission.Status.ENDED:
            return Response({"detail": "This stay has already ended."}, status=400)
        a.status, a.end_date = Admission.Status.ENDED, timezone.localdate()
        a.save()
        return Response(self.get_serializer(a).data)

    @action(detail=True, methods=["post"])
    def transfer(self, request, pk=None):
        a = self.get_object()
        bed = scoped_or_none(Bed, request, request.data.get("bed"))
        if a.status == Admission.Status.ENDED:
            return Response({"detail": "This stay has ended."}, status=400)
        if bed is None:
            return Response({"bed": "Choose a bed."}, status=400)
        if Admission.objects.filter(bed=bed, status__in=OPEN).exists():
            return Response({"bed": "This bed is already taken."}, status=400)
        a.bed = bed
        a.save()
        return Response(self.get_serializer(a).data)


class OccupancyView(APIView):
    """The live bed board: every building, room and bed with its current state."""

    permission_classes = [HasRole]
    roles = ()
    read_roles = None

    def get(self, request):
        org = request.user.organization_id
        open_ = {a.bed_id: a for a in Admission.objects.filter(organization_id=org, status__in=OPEN).select_related("resident")}
        rooms = Room.objects.order_by("floor", "number").prefetch_related("beds")
        buildings = Building.objects.filter(organization_id=org).prefetch_related(Prefetch("rooms", queryset=rooms))
        counts = {"occupied": 0, "reserved": 0, "vacant": 0}
        data = []
        for b in buildings:
            room_rows = []
            for r in b.rooms.all():
                beds = []
                for bed in r.beds.all():
                    a = open_.get(bed.id)
                    state = "vacant" if not a else ("occupied" if a.status == "active" else "reserved")
                    counts[state] += 1
                    beds.append({"id": bed.id, "label": bed.label, "state": state, "resident": a.resident.full_name if a else None})
                room_rows.append({"id": r.id, "number": r.number, "floor": r.floor, "monthly_rent": str(r.monthly_rent), "beds": beds})
            data.append({"id": b.id, "name": b.name, "rooms": room_rows})
        return Response({"counts": {**counts, "total": sum(counts.values())}, "buildings": data})
