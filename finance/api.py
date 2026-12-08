from datetime import date
from decimal import Decimal

from django.db import transaction
from django.db.models import DecimalField, Q, Sum, Value
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.tenancy import HasRole, TenantReadViewSet, TenantSerializer, TenantViewSet
from residents.models import Admission, Resident, open_admissions
from .models import DUE_KINDS, Invoice, LedgerEntry, Payment

ROLES = {"accountant", "manager"}
ZERO = Decimal("0.00")
Kind = LedgerEntry.Kind


class InvoiceSerializer(TenantSerializer):
    resident_name = serializers.CharField(source="resident.full_name", read_only=True)
    paid = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    status = serializers.SerializerMethodField()

    class Meta:
        model = Invoice
        fields = ("id", "resident", "resident_name", "period", "amount", "paid", "status")

    def get_status(self, inv):
        if inv.voided:
            return "void"
        paid = inv.paid or ZERO
        return "paid" if paid >= inv.amount else "partial" if paid > 0 else "open"


class PaymentSerializer(TenantSerializer):
    resident_name = serializers.CharField(source="resident.full_name", read_only=True)

    class Meta:
        model = Payment
        fields = ("id", "resident", "resident_name", "invoice", "amount", "method", "reference", "received_on", "reversed", "created_at")
        read_only_fields = ("reversed", "created_at")

    def validate_amount(self, value):
        if value <= 0:
            raise serializers.ValidationError("Enter an amount above zero.")
        return value

    def validate(self, attrs):
        attrs = super().validate(attrs)
        invoice = attrs.get("invoice")
        if invoice and (invoice.resident_id != attrs["resident"].id or invoice.voided):
            raise serializers.ValidationError({"invoice": "This invoice cannot take this payment."})
        return attrs


class LedgerEntrySerializer(serializers.ModelSerializer):
    resident_name = serializers.CharField(source="resident.full_name", read_only=True)

    class Meta:
        model = LedgerEntry
        fields = ("id", "resident", "resident_name", "kind", "amount", "description", "created_at")


SIGN = {"charge": 1, "credit": -1, "deposit": 1, "deposit_refund": -1}


class AdjustmentSerializer(serializers.Serializer):
    resident = serializers.PrimaryKeyRelatedField(queryset=Resident.objects.all())
    kind = serializers.ChoiceField(choices=list(SIGN))
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"))
    description = serializers.CharField(max_length=200)

    def validate_resident(self, resident):
        if resident.organization_id != self.context["request"].user.organization_id:
            raise serializers.ValidationError("Resident not found.")
        return resident


class InvoiceViewSet(TenantReadViewSet):
    serializer_class = InvoiceSerializer
    roles = read_roles = ROLES
    privileged_actions = ("void",)
    queryset = Invoice.objects.select_related("resident").annotate(
        paid=Coalesce(Sum("payments__amount", filter=Q(payments__reversed=False)), Value(ZERO), output_field=DecimalField(max_digits=12, decimal_places=2))
    )

    @action(detail=False, methods=["post"])
    def generate(self, request):
        try:
            year, month = map(int, str(request.data.get("period", "")).split("-")[:2])
            period = date(year, month, 1)
        except (ValueError, TypeError):
            return Response({"period": "Choose a month."}, status=400)
        org, created, skipped = request.user.organization, 0, 0
        with transaction.atomic():
            for adm in Admission.objects.filter(organization=org, status="active").select_related("resident"):
                if Invoice.objects.filter(admission=adm, period=period).exists():
                    skipped += 1
                    continue
                inv = Invoice.objects.create(organization=org, resident=adm.resident, admission=adm, period=period, amount=adm.monthly_rent)
                LedgerEntry.objects.create(organization=org, resident=adm.resident, kind=Kind.CHARGE, amount=adm.monthly_rent,
                                           description=f"Rent for {period:%B %Y}", invoice=inv, created_by=request.user)
                created += 1
        return Response({"created": created, "skipped": skipped})

    @action(detail=True, methods=["post"])
    def void(self, request, pk=None):
        inv = self.get_object()
        if inv.voided:
            return Response({"detail": "This invoice is already void."}, status=400)
        if inv.paid:
            return Response({"detail": "Reverse the payments on this invoice first."}, status=400)
        with transaction.atomic():
            inv.voided = True
            inv.save(update_fields=["voided"])
            LedgerEntry.objects.create(organization=inv.organization, resident=inv.resident, kind=Kind.REVERSAL, amount=-inv.amount,
                                       description=f"Invoice for {inv.period:%B %Y} voided", invoice=inv, created_by=request.user)
        return Response({"status": "void"})


class PaymentViewSet(TenantViewSet):
    queryset = Payment.objects.select_related("resident")
    serializer_class = PaymentSerializer
    roles = read_roles = ROLES
    privileged_actions = ("reverse",)
    http_method_names = ["get", "post", "head", "options"]  # payments are never edited, only reversed

    def perform_create(self, serializer):
        user = self.request.user
        with transaction.atomic():
            p = serializer.save(organization=user.organization, created_by=user)
            LedgerEntry.objects.create(organization=user.organization, resident=p.resident, kind=Kind.PAYMENT, amount=-p.amount,
                                       description=f"Payment by {p.get_method_display()}", payment=p, invoice=p.invoice, created_by=user)

    @action(detail=True, methods=["post"])
    def reverse(self, request, pk=None):
        p = self.get_object()
        reason = str(request.data.get("reason", "")).strip()
        if p.reversed:
            return Response({"detail": "This payment was already reversed."}, status=400)
        if not reason:
            return Response({"reason": "Give a reason."}, status=400)
        with transaction.atomic():
            p.reversed = True
            p.save(update_fields=["reversed"])
            LedgerEntry.objects.create(organization=p.organization, resident=p.resident, kind=Kind.REVERSAL, amount=p.amount,
                                       description=f"Payment reversed: {reason}"[:200], payment=p, invoice=p.invoice, created_by=request.user)
        return Response(self.get_serializer(p).data)


class LedgerViewSet(TenantReadViewSet):
    queryset = LedgerEntry.objects.select_related("resident")
    serializer_class = LedgerEntrySerializer
    roles = read_roles = ROLES

    def get_queryset(self):
        qs, resident = super().get_queryset(), self.request.query_params.get("resident")
        return qs.filter(resident_id=resident) if resident else qs

    @action(detail=False, methods=["post"])
    def adjust(self, request):
        s = AdjustmentSerializer(data=request.data, context={"request": request})
        s.is_valid(raise_exception=True)
        d = s.validated_data
        if d["kind"] == "deposit_refund" and request.user.role not in ("owner", "manager"):
            raise PermissionDenied("Only an owner or manager can refund a deposit.")
        entry = LedgerEntry.objects.create(organization=request.user.organization, resident=d["resident"], kind=d["kind"],
                                           amount=SIGN[d["kind"]] * d["amount"], description=d["description"], created_by=request.user)
        return Response(LedgerEntrySerializer(entry).data, status=201)


class StatementView(APIView):
    permission_classes = [HasRole]
    roles = read_roles = ROLES

    def get(self, request, pk):
        org = request.user.organization_id
        resident = get_object_or_404(Resident, pk=pk, organization_id=org)
        balance, deposit, rows = ZERO, ZERO, []
        for e in LedgerEntry.objects.filter(organization_id=org, resident=resident):
            if e.kind in DUE_KINDS:
                balance += e.amount
            else:
                deposit += e.amount
            rows.append({"id": e.id, "date": e.created_at, "kind": e.kind, "description": e.description, "amount": e.amount,
                         "balance": balance if e.kind in DUE_KINDS else None})
        return Response({"resident": {"id": resident.id, "name": resident.full_name}, "balance": balance, "deposit_held": deposit, "entries": rows[::-1]})


class BalancesView(APIView):
    permission_classes = [HasRole]
    roles = read_roles = ROLES

    def get(self, request):
        org = request.user.organization_id
        totals = {}
        for row in LedgerEntry.objects.filter(organization_id=org).values("resident", "kind").annotate(total=Sum("amount")):
            t = totals.setdefault(row["resident"], {"due": ZERO, "deposit": ZERO})
            t["due" if row["kind"] in DUE_KINDS else "deposit"] += row["total"]
        out = []
        for r in Resident.objects.filter(organization_id=org).prefetch_related(open_admissions()):
            t = totals.get(r.id, {"due": ZERO, "deposit": ZERO})
            if r.open_admissions or t["due"] or t["deposit"]:
                bed = r.open_admissions[0].bed.full_label() if r.open_admissions else None
                out.append({"resident": r.id, "name": r.full_name, "bed": bed, "balance": t["due"], "deposit_held": t["deposit"]})
        return Response(sorted(out, key=lambda x: x["balance"], reverse=True))


class SummaryView(APIView):
    permission_classes = [HasRole]
    roles = read_roles = ROLES

    def get(self, request):
        org = request.user.organization_id
        per_resident = LedgerEntry.objects.filter(organization_id=org, kind__in=DUE_KINDS).values("resident").annotate(bal=Sum("amount"))
        owing = [r["bal"] for r in per_resident if r["bal"] > 0]
        month_start = timezone.localdate().replace(day=1)
        collected = LedgerEntry.objects.filter(organization_id=org, created_at__date__gte=month_start).filter(
            Q(kind=Kind.PAYMENT) | Q(kind=Kind.REVERSAL, payment__isnull=False)).aggregate(t=Sum("amount"))["t"] or ZERO
        return Response({"outstanding": sum(owing, ZERO), "residents_with_dues": len(owing), "collected_month": -collected})
