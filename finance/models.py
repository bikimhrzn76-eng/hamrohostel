from django.conf import settings
from django.db import models
from django.utils import timezone

from accounts.tenancy import TenantModel
from residents.models import Admission, Resident

DUE_KINDS = ("charge", "payment", "credit", "reversal")  # everything except deposit movements


class Invoice(TenantModel):
    resident = models.ForeignKey(Resident, on_delete=models.PROTECT, related_name="invoices")
    admission = models.ForeignKey(Admission, on_delete=models.PROTECT, null=True, blank=True)
    period = models.DateField()  # first day of the billed month
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    voided = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-period", "-id"]
        constraints = [models.UniqueConstraint(fields=["admission", "period"], name="one_invoice_per_admission_period")]


class Payment(TenantModel):
    class Method(models.TextChoices):
        CASH = "cash", "Cash"
        BANK = "bank", "Bank transfer"
        ESEWA = "esewa", "eSewa"
        KHALTI = "khalti", "Khalti"
        OTHER = "other", "Other"

    resident = models.ForeignKey(Resident, on_delete=models.PROTECT, related_name="payments")
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, null=True, blank=True, related_name="payments")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    method = models.CharField(max_length=10, choices=Method.choices, default=Method.CASH)
    reference = models.CharField(max_length=80, blank=True)
    received_on = models.DateField(default=timezone.localdate)
    reversed = models.BooleanField(default=False)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-received_on", "-id"]


class LedgerEntry(TenantModel):
    """Append-only. Amounts are from the resident's side: positive means they owe, negative means they paid or are credited.
    Mistakes are corrected with reversal entries, never by editing history."""

    class Kind(models.TextChoices):
        CHARGE = "charge", "Charge"
        PAYMENT = "payment", "Payment"
        CREDIT = "credit", "Credit"
        REVERSAL = "reversal", "Reversal"
        DEPOSIT = "deposit", "Deposit received"
        DEPOSIT_REFUND = "deposit_refund", "Deposit refunded"

    resident = models.ForeignKey(Resident, on_delete=models.PROTECT, related_name="ledger")
    kind = models.CharField(max_length=14, choices=Kind.choices)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    description = models.CharField(max_length=200, blank=True)
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["created_at", "id"]
