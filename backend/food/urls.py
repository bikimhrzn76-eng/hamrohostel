from django.urls import path
from rest_framework.routers import SimpleRouter

from . import api

router = SimpleRouter()
router.register("optouts", api.OptOutViewSet, basename="optout")
urlpatterns = [path("day/", api.DayView.as_view()), path("summary/", api.SummaryView.as_view()), *router.urls]
