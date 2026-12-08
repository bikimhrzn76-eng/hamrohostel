from django.db.models import Count
from rest_framework import serializers

from accounts.tenancy import TenantSerializer, TenantViewSet
from .models import Bed, Building, Room


class BuildingSerializer(TenantSerializer):
    class Meta:
        model = Building
        fields = ("id", "name")

    def validate_name(self, value):
        qs = Building.objects.filter(organization_id=self.context["request"].user.organization_id, name__iexact=value)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("A building with this name already exists.")
        return value


class RoomSerializer(TenantSerializer):
    building_name = serializers.CharField(source="building.name", read_only=True)
    bed_count = serializers.IntegerField(read_only=True)
    beds_to_add = serializers.IntegerField(write_only=True, required=False, min_value=1, max_value=12, default=1)

    class Meta:
        model = Room
        fields = ("id", "building", "building_name", "number", "floor", "monthly_rent", "bed_count", "beds_to_add")

    def validate(self, attrs):
        attrs = super().validate(attrs)
        building, number = attrs.get("building"), attrs.get("number")
        if building and number:
            clash = Room.objects.filter(building=building, number=number).exclude(pk=getattr(self.instance, "pk", None))
            if clash.exists():
                raise serializers.ValidationError({"number": "This room already exists in the building."})
        return attrs

    def create(self, data):
        count = data.pop("beds_to_add", 1)
        room = super().create(data)
        Bed.objects.bulk_create([Bed(organization=room.organization, room=room, label=chr(65 + i)) for i in range(count)])
        return room


class BedSerializer(TenantSerializer):
    class Meta:
        model = Bed
        fields = ("id", "room", "label")

    def validate(self, attrs):
        attrs = super().validate(attrs)
        room, label = attrs.get("room"), attrs.get("label")
        if room and label and Bed.objects.filter(room=room, label=label).exists():
            raise serializers.ValidationError({"label": "This bed already exists in the room."})
        return attrs


class BuildingViewSet(TenantViewSet):
    queryset = Building.objects.all()
    serializer_class = BuildingSerializer
    roles = {"manager"}


class RoomViewSet(TenantViewSet):
    queryset = Room.objects.select_related("building").annotate(bed_count=Count("beds"))
    serializer_class = RoomSerializer
    roles = {"manager"}


class BedViewSet(TenantViewSet):
    queryset = Bed.objects.select_related("room")
    serializer_class = BedSerializer
    roles = {"manager"}
