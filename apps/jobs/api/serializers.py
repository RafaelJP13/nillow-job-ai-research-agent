from rest_framework import serializers

from apps.jobs.models import Job


class JobSerializer(serializers.ModelSerializer):
    company_name = serializers.CharField(source="company.name", read_only=True)

    class Meta:
        model = Job
        fields = (
            "id",
            "source",
            "source_job_id",
            "title",
            "description",
            "source_url",
            "company_name",
            "city",
            "location",
            "salary_text",
            "work_modality",
            "requirements",
            "summary",
            "professional_area",
            "published_at",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields
