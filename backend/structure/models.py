from django.db import models

from accounts.tenancy import TenantModel


class Building(TenantModel):
    name = models.CharField(max_length=120)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["organization", "name"], name="uniq_building_per_org")]

    def __str__(self):
        return self.name


class Room(TenantModel):
    building = models.ForeignKey(Building, on_delete=models.PROTECT, related_name="rooms")
    number = models.CharField(max_length=20)
    floor = models.PositiveSmallIntegerField(default=1)
    monthly_rent = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        ordering = ["building__name", "floor", "number"]
        constraints = [models.UniqueConstraint(fields=["building", "number"], name="uniq_room_per_building")]

    def __str__(self):
        return f"{self.building.name} {self.number}"


class Bed(TenantModel):
    room = models.ForeignKey(Room, on_delete=models.PROTECT, related_name="beds")
    label = models.CharField(max_length=10)

    class Meta:
        ordering = ["label"]
        constraints = [models.UniqueConstraint(fields=["room", "label"], name="uniq_bed_per_room")]

    def full_label(self):
        return f"{self.room.building.name} · Room {self.room.number} · Bed {self.label}"
