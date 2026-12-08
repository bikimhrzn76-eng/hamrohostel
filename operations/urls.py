from rest_framework.routers import SimpleRouter

from . import api

router = SimpleRouter()
router.register("visitors", api.VisitorViewSet, basename="visitor")
router.register("leave", api.LeaveViewSet, basename="leave")
urlpatterns = router.urls
