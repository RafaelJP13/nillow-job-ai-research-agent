import django_filters

from apps.jobs.models import Job


class JobFilter(django_filters.FilterSet):
    city = django_filters.CharFilter(field_name="city", lookup_expr="iexact")
    source = django_filters.CharFilter(field_name="source", lookup_expr="iexact")
    work_modality = django_filters.CharFilter(
        field_name="work_modality",
        lookup_expr="iexact",
    )
    published_after = django_filters.IsoDateTimeFilter(
        field_name="published_at",
        lookup_expr="gte",
    )
    published_before = django_filters.IsoDateTimeFilter(
        field_name="published_at",
        lookup_expr="lte",
    )

    class Meta:
        model = Job
        fields = []
