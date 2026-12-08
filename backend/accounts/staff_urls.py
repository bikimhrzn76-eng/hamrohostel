from rest_framework.routers import SimpleRouter

from .staff import StaffViewSet

router = SimpleRouter()
router.register("", StaffViewSet, basename="staff")
urlpatterns = router.urls
