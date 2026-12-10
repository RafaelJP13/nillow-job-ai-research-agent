from django.db.models import F
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters, permissions, viewsets
from rest_framework.authentication import TokenAuthentication

from apps.jobs.api.filters import JobFilter
from apps.jobs.api.pagination import JobPagination
from apps.jobs.api.serializers import JobSerializer
from apps.jobs.models import Job


class JobViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = JobSerializer
    authentication_classes = (TokenAuthentication,)
    permission_classes = (permissions.IsAuthenticated,)
    pagination_class = JobPagination
    filter_backends = (DjangoFilterBackend, filters.SearchFilter)
    filterset_class = JobFilter
    search_fields = (
        "title",
        "company__name",
        "city",
        "summary",
        "professional_area",
    )
    queryset = Job.objects.select_related("company").order_by(
        F("published_at").desc(nulls_last=True), "-pk"
    )
