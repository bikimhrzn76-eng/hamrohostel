from rest_framework.routers import SimpleRouter

from . import api

router = SimpleRouter()
router.register("assets", api.AssetViewSet, basename="asset")
router.register("tickets", api.TicketViewSet, basename="ticket")
urlpatterns = router.urls
