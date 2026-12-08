from django.db import models

from accounts.tenancy import TenantModel
from residents.models import Resident

MEALS = ("breakfast", "lunch", "dinner")
MEAL_CHOICES = [(m, m.title()) for m in MEALS]


class Menu(TenantModel):
    date = models.DateField()
    meal = models.CharField(max_length=10, choices=MEAL_CHOICES)
    items = models.TextField(blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "date", "meal"], name="uniq_menu_per_meal")]


class MealOptOut(TenantModel):
    resident = models.ForeignKey(Resident, on_delete=models.CASCADE, related_name="meal_optouts")
    date = models.DateField()
    meal = models.CharField(max_length=10, choices=MEAL_CHOICES)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "resident", "date", "meal"], name="uniq_optout")]


class MealRecord(TenantModel):
    date = models.DateField()
    meal = models.CharField(max_length=10, choices=MEAL_CHOICES)
    prepared = models.PositiveIntegerField(null=True, blank=True)
    leftover = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organization", "date", "meal"], name="uniq_record_per_meal")]
