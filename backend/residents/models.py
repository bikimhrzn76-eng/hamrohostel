from django.db import models
from django.db.models import Prefetch, Q
from django.utils import timezone

from accounts.tenancy import TenantModel
from structure.models import Bed

OPEN = ("reserved", "active")


class Enquiry(TenantModel):
    class Status(models.TextChoices):
        NEW = "new", "New"
        VISITED = "visited", "Visited"
        APPLIED = "applied", "Applied"
        CONVERTED = "converted", "Converted"
        LOST = "lost", "Lost"

    name = models.CharField(max_length=120)
    phone = models.CharField(max_length=20)
    notes = models.TextField(blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.NEW)
    follow_up_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at"]


class Resident(TenantModel):
    full_name = models.CharField(max_length=120)
    phone = models.CharField(max_length=20)
    email = models.EmailField(blank=True)
    guardian_name = models.CharField(max_length=120, blank=True)
    guardian_phone = models.CharField(max_length=20, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["full_name"]

    def __str__(self):
        return self.full_name


class Admission(TenantModel):
    class Status(models.TextChoices):
        RESERVED = "reserved", "Reserved"
        ACTIVE = "active", "Active"
        ENDED = "ended", "Ended"

    resident = models.ForeignKey(Resident, on_delete=models.PROTECT, related_name="admissions")
    bed = models.ForeignKey(Bed, on_delete=models.PROTECT, related_name="admissions")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.RESERVED)
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    monthly_rent = models.DecimalField(max_digits=10, decimal_places=2)
    deposit = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["bed"], condition=Q(status__in=OPEN), name="one_open_admission_per_bed"),
            models.UniqueConstraint(fields=["resident"], condition=Q(status__in=OPEN), name="one_open_admission_per_resident"),
        ]


def open_admissions():
    """Prefetch each resident's reserved or active admission into `open_admissions`."""
    return Prefetch(
        "admissions",
        queryset=Admission.objects.filter(status__in=OPEN).select_related("bed__room__building"),
        to_attr="open_admissions",
    )
