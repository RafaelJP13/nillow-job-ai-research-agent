import re
from datetime import datetime

import requests
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.companies.models import Company
from apps.jobs.models import Job, SearchHistory
from apps.jobs.services import normalize_text


class OllamaService:
    def process_batch(self, jobs):
        if not jobs:
            return {}
        prompt = (
            "Analise vagas de emprego e retorne somente um JSON valido. "
            "Para cada vaga use: title, city, location, salary, work_modality, "
            "requirements, summary, professional_area. Use null quando ausente "
            "e nao invente informacoes.\n"
            + str([
                {
                    "source_job_id": job.source_job_id,
                    "title": job.title,
                    "description": job.description,
                    "location": job.location,
                }
                for job in jobs
            ])
        )
        try:
            response = requests.post(
                f"{settings.OLLAMA_URL}/api/generate",
                json={
                    "model": settings.OLLAMA_MODEL,
                    "prompt": prompt,
                    "stream": False,
                    "format": "json",
                },
                timeout=60,
            )
            response.raise_for_status()
            data = response.json()
            text = data.get("response", "")
            match = re.search(r"\{.*\}|\[.*\]", text, re.DOTALL)
            if not match:
                return {}
            return __import__("json").loads(match.group(0))
        except (requests.RequestException, ValueError):
            return {}


class SearchService:
    def __init__(self, collector, ai_service=None):
        self.collector = collector
        self.ai_service = ai_service or OllamaService()

    def run(self, user, cities, date_filter=None, max_pages=10, history=None):
        if history is None:
            history = SearchHistory.objects.create(
                user=user if getattr(user, "is_authenticated", False) else None,
                cities_requested=cities,
                date_filter=date_filter or "",
            )
        created_count = 0
        updated_count = 0
        duplicate_count = 0
        result_job_ids = []

        def persist_immediately(data):
            nonlocal created_count, updated_count, duplicate_count
            if not SearchHistory.objects.filter(
                pk=history.pk,
                status=SearchHistory.RUNNING,
            ).exists():
                return

            company_name = data.get("company") or "Empresa não informada"
            normalized_company = normalize_text(company_name)
            company, _ = Company.objects.get_or_create(
                normalized_name=normalized_company,
                defaults={"name": company_name},
            )
            published_at = None
            if data.get("published_at"):
                try:
                    published_at = timezone.make_aware(
                        datetime.strptime(
                            data["published_at"],
                            "%Y/%m/%d %H:%M:%S",
                        )
                    )
                except ValueError:
                    published_at = None

            defaults = {
                "normalized_url": data["normalized_url"],
                "title": data["title"],
                "normalized_title": data["normalized_title"],
                "description": data.get("description", ""),
                "company": company,
                "city": data["city"],
                "location": data.get("location", ""),
                "work_modality": data.get("work_modality"),
                "salary_text": data.get("salary_text"),
                "published_at": published_at,
                "raw_data": data.get("raw_data", {}),
                "source_url": data["source_url"],
            }
            with transaction.atomic():
                job, created = Job.objects.update_or_create(
                    source=data["source"],
                    source_job_id=data["source_job_id"],
                    defaults=defaults,
                )
                if created:
                    created_count += 1
                else:
                    updated_count += 1
                    duplicate_count += 1

            if job.pk not in result_job_ids:
                result_job_ids.append(job.pk)
            history.jobs_found = len(result_job_ids)
            history.jobs_created = created_count
            history.jobs_updated = updated_count
            history.duplicates_removed = duplicate_count
            history.result_job_ids = result_job_ids
            history.save(update_fields=[
                "jobs_found",
                "jobs_created",
                "jobs_updated",
                "duplicates_removed",
                "result_job_ids",
            ])

        result = self.collector.collect(
            cities,
            date_filter=date_filter,
            max_pages=max_pages,
            on_job=persist_immediately,
            should_continue=lambda: SearchHistory.objects.filter(
                pk=history.pk,
                status=SearchHistory.RUNNING,
            ).exists(),
        )

        history.refresh_from_db()
        if history.status == SearchHistory.CANCELLED:
            return history, result

        unprocessed = list(
            Job.objects.filter(ai_processed_at__isnull=True).order_by("-created_at")[
                : settings.MAX_JOBS_PER_AI_BATCH
            ]
        )
        ai_processed = self._process_ai(unprocessed)

        history.jobs_found = len(result.jobs)
        history.jobs_created = created_count
        history.jobs_updated = updated_count
        history.duplicates_removed = duplicate_count
        history.ai_processed = ai_processed
        history.result_job_ids = result_job_ids
        history.status = (
            SearchHistory.COMPLETED_WITH_WARNINGS
            if result.warnings or result.errors
            else SearchHistory.COMPLETED
        )
        history.error_message = "\n".join(result.errors)
        history.finished_at = timezone.now()
        history.save()
        return history, result

    def _process_ai(self, jobs):
        if not jobs:
            return 0
        payload = self.ai_service.process_batch(jobs)
        if not payload:
            return 0

        items = payload if isinstance(payload, list) else payload.get("jobs", [])
        if not isinstance(items, list):
            return 0
        by_id = {
            str(item.get("source_job_id")): item
            for item in items
            if isinstance(item, dict)
        }
        processed = 0
        for job in jobs:
            data = by_id.get(job.source_job_id)
            if not data:
                continue
            job.summary = data.get("summary") or ""
            job.professional_area = data.get("professional_area") or ""
            job.salary_text = data.get("salary")
            job.work_modality = data.get("work_modality") or job.work_modality
            job.requirements = data.get("requirements") or []
            job.location = data.get("location") or job.location
            job.ai_data = data
            job.ai_processed_at = timezone.now()
            job.save()
            processed += 1
        return processed
