import json
import logging
import math
import re
from datetime import datetime
from itertools import islice

import requests
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.companies.models import Company
from apps.jobs.models import Job, SearchHistory
from apps.jobs.services import normalize_text

logger = logging.getLogger(__name__)

MIN_RESUME_MATCH_SCORE = 50
MAX_FALLBACK_MATCHES = 12
EMBEDDING_BATCH_SIZE = 20


class OllamaService:
    def process_batch(self, jobs, resume_text=""):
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
                timeout=180,
            )
            response.raise_for_status()
            data = response.json()
            text = data.get("response", "")
            match = re.search(r"\{.*\}|\[.*\]", text, re.DOTALL)
            if not match:
                return {}
            return json.loads(match.group(0))
        except requests.RequestException:
            logger.exception("Ollama request failed while processing job batch")
            return {}
        except (TypeError, ValueError):
            logger.exception("Ollama returned an invalid JSON response for job batch")
            return {}


class OllamaEmbeddingService:
    def embed(self, texts):
        if not texts:
            return []
        response = requests.post(
            f"{settings.OLLAMA_URL}/api/embed",
            json={
                "model": settings.OLLAMA_EMBEDDING_MODEL,
                "input": texts,
            },
            timeout=120,
        )
        try:
            response.raise_for_status()
        except requests.HTTPError as exc:
            if response.status_code == 404:
                raise RuntimeError(
                    f"Modelo de embeddings '{settings.OLLAMA_EMBEDDING_MODEL}' não instalado. "
                    f"Execute: ollama pull {settings.OLLAMA_EMBEDDING_MODEL}"
                ) from exc
            raise
        data = response.json()
        embeddings = data.get("embeddings") if isinstance(data, dict) else None
        if not isinstance(embeddings, list) or len(embeddings) != len(texts):
            raise ValueError("O Ollama retornou uma quantidade inválida de embeddings.")
        if not embeddings:
            return []

        try:
            vectors = [[float(value) for value in vector] for vector in embeddings]
        except (TypeError, ValueError) as exc:
            raise ValueError("O Ollama retornou embeddings inválidos.") from exc
        dimensions = len(vectors[0])
        if not dimensions or any(len(vector) != dimensions for vector in vectors):
            raise ValueError("O Ollama retornou embeddings com dimensões inconsistentes.")
        if any(not math.isfinite(value) for vector in vectors for value in vector):
            raise ValueError("O Ollama retornou valores inválidos nos embeddings.")
        return vectors


class SearchService:
    def __init__(self, collector, ai_service=None, embedding_service=None):
        self.collector = collector
        self.ai_service = ai_service or OllamaService()
        self.embedding_service = embedding_service or OllamaEmbeddingService()

    def run(self, user, cities, date_filter=None, max_pages=10, history=None, resume_text=""):
        if history is None:
            history = SearchHistory.objects.create(
                user=user if getattr(user, "is_authenticated", False) else None,
                cities_requested=cities,
                date_filter=date_filter or "",
                resume_text=resume_text,
            )
        elif resume_text and not history.resume_text:
            history.resume_text = resume_text
            history.save(update_fields=["resume_text"])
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
            update_fields = [
                "jobs_found",
                "jobs_created",
                "jobs_updated",
                "duplicates_removed",
            ]
            if not history.resume_text:
                history.result_job_ids = result_job_ids
                update_fields.append("result_job_ids")
            history.save(update_fields=update_fields)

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

        if history.resume_text:
            current_jobs = list(
                Job.objects.filter(pk__in=result_job_ids)
                .select_related("company")
                .order_by("pk")
            )
            resume_embeddings = self.embedding_service.embed([history.resume_text])
            if len(resume_embeddings) != 1:
                raise ValueError("O Ollama não retornou o embedding do currículo.")
            resume_embedding = resume_embeddings[0]
            match_data = {}
            ai_processed = 0
            for batch in self._chunks(current_jobs, EMBEDDING_BATCH_SIZE):
                if not SearchHistory.objects.filter(
                    pk=history.pk,
                    status=SearchHistory.RUNNING,
                ).exists():
                    history.refresh_from_db()
                    return history, result
                job_texts = [self._job_embedding_text(job) for job in batch]
                job_embeddings = self.embedding_service.embed(job_texts)
                if len(job_embeddings) != len(batch):
                    raise ValueError(
                        "O Ollama não retornou um embedding para cada vaga."
                    )
                batch_matches = {
                    str(job.pk): {
                        "score": self._similarity_score(resume_embedding, embedding),
                        "summary": "",
                        "missing_requirements": [],
                    }
                    for job, embedding in zip(batch, job_embeddings)
                }
                match_data.update(batch_matches)
                ai_processed += len(batch_matches)
                history.match_data = match_data
                history.result_job_ids = self._matching_result_ids(current_jobs, match_data)
                history.ai_processed = ai_processed
                history.save(update_fields=[
                    "match_data",
                    "result_job_ids",
                    "ai_processed",
                ])

            warnings = []
            if not match_data:
                if current_jobs:
                    warnings.append(
                        "O Ollama não retornou similaridades para as vagas."
                    )
            elif len(match_data) < len(current_jobs):
                warnings.append(
                    "Nem todas as vagas receberam uma similaridade; as vagas sem nota "
                    "foram ocultadas."
                )
            elif not any(
                item["score"] >= MIN_RESUME_MATCH_SCORE
                for item in match_data.values()
            ):
                warnings.append(
                    "Nenhuma vaga atingiu 50% de similaridade. "
                    f"Exibindo as {len(history.result_job_ids)} melhores pontuações."
                )
            history.error_message = "\n".join(warnings)
        else:
            unprocessed = list(
                Job.objects.filter(ai_processed_at__isnull=True).order_by("-created_at")[
                    : settings.MAX_JOBS_PER_AI_BATCH
                ]
            )
            ai_processed, _ = self._process_ai(unprocessed)
            history.jobs_found = len(result.jobs)

        history.jobs_created = created_count
        history.jobs_updated = updated_count
        history.duplicates_removed = duplicate_count
        history.ai_processed = ai_processed
        if not history.resume_text:
            history.result_job_ids = result_job_ids
            history.jobs_found = len(result.jobs)
        else:
            history.jobs_found = len(result.jobs)
        history.status = SearchHistory.COMPLETED_WITH_WARNINGS if (
            result.warnings or result.errors or history.error_message
        ) else SearchHistory.COMPLETED
        if result.errors:
            history.error_message = "\n".join(
                filter(None, [history.error_message, *result.errors])
            )
        history.finished_at = timezone.now()
        history.save()
        return history, result

    @staticmethod
    def _chunks(items, size):
        size = max(1, size)
        iterator = iter(items)
        while chunk := list(islice(iterator, size)):
            yield chunk

    @staticmethod
    def _matching_result_ids(jobs, match_data):
        ranked_jobs = sorted(
            jobs,
            key=lambda job: match_data.get(str(job.pk), {}).get("score", -1),
            reverse=True,
        )
        matching_jobs = [
            job
            for job in ranked_jobs
            if match_data.get(str(job.pk), {}).get("score", -1)
            >= MIN_RESUME_MATCH_SCORE
        ]
        if matching_jobs or not match_data:
            return [job.pk for job in matching_jobs]
        return [
            job.pk
            for job in ranked_jobs[:MAX_FALLBACK_MATCHES]
            if str(job.pk) in match_data
        ]

    @staticmethod
    def _job_embedding_text(job):
        return (
            f"Cargo: {job.title}\n"
            f"Área: {job.professional_area}\n"
            f"Descrição: {job.description[:3000]}\n"
            f"Localização: {job.location or job.city}"
        )

    @staticmethod
    def _similarity_score(first, second):
        if len(first) != len(second) or not first:
            raise ValueError("Os embeddings do currículo e da vaga são incompatíveis.")
        dot_product = math.fsum(left * right for left, right in zip(first, second))
        first_norm = math.sqrt(math.fsum(value * value for value in first))
        second_norm = math.sqrt(math.fsum(value * value for value in second))
        if not first_norm or not second_norm:
            return 0
        similarity = dot_product / (first_norm * second_norm)
        return round(max(0.0, min(1.0, similarity)) * 100)

    def _process_ai(self, jobs, resume_text=""):
        if not jobs:
            return 0, {}
        payload = self.ai_service.process_batch(jobs, resume_text)
        if not payload:
            return 0, {}

        if isinstance(payload, list):
            items = payload
        elif isinstance(payload, dict):
            items = payload.get("jobs", payload.get("matches", []))
        else:
            return 0, {}
        if not isinstance(items, list):
            return 0, {}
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
        return processed, {}
