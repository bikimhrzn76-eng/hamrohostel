from django.urls import path
from rest_framework.routers import SimpleRouter

from . import api

router = SimpleRouter()
router.register("invoices", api.InvoiceViewSet, basename="invoice")
router.register("payments", api.PaymentViewSet, basename="payment")
router.register("ledger", api.LedgerViewSet, basename="ledger")
urlpatterns = [
    path("summary/", api.SummaryView.as_view()),
    path("balances/", api.BalancesView.as_view()),
    path("statement/<int:pk>/", api.StatementView.as_view()),
    *router.urls,
]
