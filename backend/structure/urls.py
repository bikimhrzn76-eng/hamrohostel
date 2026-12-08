from rest_framework.routers import SimpleRouter

from . import api

router = SimpleRouter()
router.register("buildings", api.BuildingViewSet, basename="building")
router.register("rooms", api.RoomViewSet, basename="room")
router.register("beds", api.BedViewSet, basename="bed")
urlpatterns = router.urls
