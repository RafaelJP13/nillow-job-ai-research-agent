from django.conf import settings
from django.db import models

from apps.companies.models import Company


class Job(models.Model):
    source = models.CharField(max_length=50, default="infojobs", db_index=True)
    source_job_id = models.CharField(max_length=100, db_index=True)
    source_url = models.URLField(max_length=1000)
    normalized_url = models.URLField(max_length=1000)
    title = models.CharField(max_length=255)
    normalized_title = models.CharField(max_length=255, db_index=True)
    description = models.TextField(blank=True)
    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name="jobs")
    city = models.CharField(max_length=100)
    location = models.CharField(max_length=255, blank=True)
    salary_text = models.CharField(max_length=255, blank=True, null=True)
    work_modality = models.CharField(max_length=30, blank=True, null=True)
    requirements = models.JSONField(default=list, blank=True)
    summary = models.TextField(blank=True)
    professional_area = models.CharField(max_length=100, blank=True)
    published_at = models.DateTimeField(blank=True, null=True)
    raw_data = models.JSONField(default=dict, blank=True)
    ai_data = models.JSONField(default=dict, blank=True)
    ai_processed_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-published_at", "-created_at")
        constraints = [
            models.UniqueConstraint(fields=("source", "source_job_id"), name="unique_job_source_id")
        ]

    def __str__(self):
        return f"{self.title} - {self.company.name}"


class JobStatus(models.Model):
    AVAILABLE = "available"
    SENT = "sent"
    REMOVED = "removed"
    CHOICES = (
        (AVAILABLE, "Disponivel"),
        (SENT, "Enviado"),
        (REMOVED, "Removido"),
    )

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name="statuses")
    status = models.CharField(max_length=20, choices=CHOICES, default=AVAILABLE)
    classified_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("user", "job"), name="unique_user_job_status")
        ]


class SearchHistory(models.Model):
    RUNNING = "running"
    COMPLETED = "completed"
    COMPLETED_WITH_WARNINGS = "completed_with_warnings"
    FAILED = "failed"
    CANCELLED = "cancelled"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True)
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(blank=True, null=True)
    status = models.CharField(max_length=30, default=RUNNING)
    cities_requested = models.JSONField(default=list)
    date_filter = models.CharField(max_length=20, blank=True)
    jobs_found = models.PositiveIntegerField(default=0)
    jobs_created = models.PositiveIntegerField(default=0)
    jobs_updated = models.PositiveIntegerField(default=0)
    duplicates_removed = models.PositiveIntegerField(default=0)
    ai_processed = models.PositiveIntegerField(default=0)
    ai_usage = models.JSONField(default=dict, blank=True)
    result_job_ids = models.JSONField(default=list, blank=True)
    resume_text = models.TextField(blank=True)
    match_data = models.JSONField(default=dict, blank=True)
    error_message = models.TextField(blank=True)
