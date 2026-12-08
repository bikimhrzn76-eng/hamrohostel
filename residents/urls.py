from django.urls import path
from rest_framework.routers import SimpleRouter

from . import api

router = SimpleRouter()
router.register("residents", api.ResidentViewSet, basename="resident")
router.register("enquiries", api.EnquiryViewSet, basename="enquiry")
router.register("admissions", api.AdmissionViewSet, basename="admission")
urlpatterns = [path("occupancy/", api.OccupancyView.as_view()), *router.urls]
