from django.conf import settings
from django.db import models
from django.utils import timezone

from accounts.tenancy import TenantModel
from residents.models import Resident


class Visitor(TenantModel):
    resident = models.ForeignKey(Resident, on_delete=models.PROTECT, related_name="visitors")
    visitor_name = models.CharField(max_length=120)
    phone = models.CharField(max_length=20, blank=True)
    purpose = models.CharField(max_length=160, blank=True)
    checked_in_at = models.DateTimeField(default=timezone.now)
    checked_out_at = models.DateTimeField(null=True, blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-checked_in_at"]


class LeaveRequest(TenantModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        RETURNED = "returned", "Returned"

    resident = models.ForeignKey(Resident, on_delete=models.PROTECT, related_name="leaves")
    reason = models.CharField(max_length=200)
    leave_from = models.DateTimeField()
    expected_return = models.DateTimeField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    returned_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at"]
