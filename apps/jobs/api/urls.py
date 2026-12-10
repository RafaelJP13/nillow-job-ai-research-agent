from rest_framework.routers import DefaultRouter

from apps.jobs.api.views import JobViewSet

app_name = "api"

router = DefaultRouter()
router.register("jobs", JobViewSet, basename="job")

urlpatterns = router.urls
