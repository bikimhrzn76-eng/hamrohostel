from datetime import date, timedelta

from django.db.models import Sum
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.tenancy import HasRole, TenantSerializer, TenantViewSet
from residents.models import Admission
from .models import MEALS, MealOptOut, MealRecord, Menu

KITCHEN = {"cook", "manager", "warden"}


def parse_day(raw):
    try:
        return date.fromisoformat(raw) if raw else timezone.localdate()
    except ValueError:
        return None


def to_int(value):
    if value in (None, ""):
        return None
    n = int(value)
    if n < 0:
        raise ValueError
    return n


def build_day(org_id, day):
    active = set(Admission.objects.filter(organization_id=org_id, status="active").values_list("resident_id", flat=True))
    optouts = list(MealOptOut.objects.filter(organization_id=org_id, date=day, resident_id__in=active).select_related("resident"))
    menus = {m.meal: m for m in Menu.objects.filter(organization_id=org_id, date=day)}
    records = {r.meal: r for r in MealRecord.objects.filter(organization_id=org_id, date=day)}
    meals = []
    for meal in MEALS:
        outs, rec = [o for o in optouts if o.meal == meal], records.get(meal)
        prepared, leftover = (rec.prepared, rec.leftover) if rec else (None, None)
        meals.append({
            "meal": meal,
            "menu": menus[meal].items if meal in menus else "",
            "expected": len(active) - len(outs),
            "opted_out": [{"id": o.id, "resident": o.resident_id, "name": o.resident.full_name} for o in outs],
            "prepared": prepared,
            "leftover": leftover,
            "wastage_pct": round(leftover * 100 / prepared, 1) if prepared and leftover is not None else None,
        })
    return {"date": day, "residents": len(active), "meals": meals}


class DayView(APIView):
    permission_classes = [HasRole]
    roles = read_roles = KITCHEN

    def get(self, request):
        day = parse_day(request.query_params.get("date"))
        if day is None:
            return Response({"date": "Use the format YYYY-MM-DD."}, status=400)
        return Response(build_day(request.user.organization_id, day))

    def put(self, request):
        data, user = request.data, request.user
        day, meal = parse_day(data.get("date")), data.get("meal")
        if day is None or meal not in MEALS:
            return Response({"detail": "Choose a valid date and meal."}, status=400)
        org = user.organization
        try:
            if "menu" in data:
                Menu.objects.update_or_create(organization=org, date=day, meal=meal, defaults={"items": str(data["menu"])})
            if "prepared" in data or "leftover" in data:
                rec, _ = MealRecord.objects.get_or_create(organization=org, date=day, meal=meal)
                if "prepared" in data:
                    rec.prepared = to_int(data["prepared"])
                if "leftover" in data:
                    rec.leftover = to_int(data["leftover"])
                rec.save()
        except (ValueError, TypeError):
            return Response({"detail": "Portions must be whole numbers, zero or more."}, status=400)
        return Response(build_day(user.organization_id, day))


class SummaryView(APIView):
    permission_classes = [HasRole]
    roles = read_roles = KITCHEN

    def get(self, request):
        since = timezone.localdate() - timedelta(days=14)
        agg = MealRecord.objects.filter(organization_id=request.user.organization_id, date__gte=since, prepared__gt=0,
                                        leftover__isnull=False).aggregate(p=Sum("prepared"), l=Sum("leftover"))
        prepared, leftover = agg["p"] or 0, agg["l"] or 0
        return Response({"prepared": prepared, "leftover": leftover, "days": 14,
                         "wastage_pct": round(leftover * 100 / prepared, 1) if prepared else None})


class OptOutSerializer(TenantSerializer):
    resident_name = serializers.CharField(source="resident.full_name", read_only=True)

    class Meta:
        model = MealOptOut
        fields = ("id", "resident", "resident_name", "date", "meal")

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if MealOptOut.objects.filter(resident=attrs["resident"], date=attrs["date"], meal=attrs["meal"]).exists():
            raise serializers.ValidationError({"meal": "This resident has already opted out of this meal."})
        return attrs


class OptOutViewSet(TenantViewSet):
    queryset = MealOptOut.objects.select_related("resident")
    serializer_class = OptOutSerializer
    roles = read_roles = KITCHEN
    http_method_names = ["get", "post", "delete", "head", "options"]
