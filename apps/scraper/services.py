import json
import logging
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
MAX_QWEN_MATCH_CANDIDATES = 50
RESUME_MATCH_BATCH_SIZE = 5
RESUME_GENERIC_TERMS = {
    "com", "como", "dos", "das", "uma", "para", "por", "que", "sua", "seu",
    "mais", "menos", "entre", "sobre", "experiencia", "profissional",
    "desenvolvimento", "utilizando", "atuacao", "empresa", "empresas", "trabalho",
    "responsavel", "conhecimento", "formacao", "tecnicas", "tecnico", "tecnica",
}


class OllamaService:
    def process_batch(self, jobs, resume_text=""):
        if not jobs:
            return {}
        if resume_text.strip():
            prompt = (
                "Compare cada vaga com o curriculo e retorne somente JSON neste formato: "
                '{"matches":[{"index":0,"match_score":0}]}.\n'
                "Pontue de 0 a 100 considerando o cargo, experiencia e habilidades "
                "comprovadas. Vagas sem relacao profissional devem receber nota baixa. "
                "Copie exatamente o index da vaga. Retorne somente o JSON, sem explicacoes.\n"
                "Curriculo:\n"
                + resume_text.strip()[:10000]
                + "\nVagas:\n"
                + str([
                    {
                        "index": index,
                        "title": job.title,
                        "description": job.description[:400],
                        "location": job.location,
                    }
                    for index, job in enumerate(jobs)
                ])
            )
        else:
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
            request_data = {
                "model": settings.OLLAMA_MODEL,
                "prompt": prompt,
                "stream": False,
                "format": "json",
            }
            if resume_text.strip():
                request_data["options"] = {
                    "num_ctx": 4096,
                    "num_predict": 128,
                }
            response = requests.post(
                f"{settings.OLLAMA_URL}/api/generate",
                json=request_data,
                timeout=60,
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


class SearchService:
    def __init__(self, collector, ai_service=None):
        self.collector = collector
        self.ai_service = ai_service or OllamaService()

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
            candidates = self._rank_resume_candidates(current_jobs, history.resume_text)
            match_data = {}
            ai_processed = 0
            batch_error = ""
            batch_size = min(settings.MAX_JOBS_PER_AI_BATCH, RESUME_MATCH_BATCH_SIZE)
            for batch in self._chunks(candidates, batch_size):
                if not SearchHistory.objects.filter(
                    pk=history.pk,
                    status=SearchHistory.RUNNING,
                ).exists():
                    history.refresh_from_db()
                    return history, result
                processed, batch_matches = self._process_ai(batch, history.resume_text)
                if not batch_matches:
                    batch_error = (
                        "O Qwen não retornou uma pontuação válida. "
                        "A análise foi interrompida para evitar novas chamadas sem resultado."
                    )
                    break
                ai_processed += processed
                match_data.update(batch_matches)
                history.match_data = match_data
                history.result_job_ids = self._matching_result_ids(current_jobs, match_data)
                history.ai_processed = ai_processed
                history.save(update_fields=[
                    "match_data",
                    "result_job_ids",
                    "ai_processed",
                ])

            warnings = []
            if batch_error:
                warnings.append(batch_error)
            if len(candidates) < len(current_jobs):
                warnings.append(
                    f"Priorizadas {len(candidates)} de {len(current_jobs)} vagas "
                    "coletadas para análise do currículo."
                )
            if not match_data:
                if not batch_error:
                    warnings.append(
                        "O Qwen não retornou pontuações. Verifique se o Ollama está ativo "
                        "e tente novamente."
                    )
            elif len(match_data) < len(candidates):
                warnings.append(
                    "O Qwen não conseguiu avaliar todas as vagas; as vagas sem nota "
                    "foram ocultadas."
                )
            elif not any(
                item["score"] >= MIN_RESUME_MATCH_SCORE
                for item in match_data.values()
            ):
                warnings.append(
                    "Nenhuma vaga atingiu 50% de compatibilidade. "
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
    def _rank_resume_candidates(jobs, resume_text):
        def terms(value):
            return {
                term
                for term in re.findall(r"[\w+#.]{3,}", normalize_text(value))
                if term not in RESUME_GENERIC_TERMS
            }

        resume_terms = terms(resume_text)
        ranked_jobs = sorted(
            enumerate(jobs),
            key=lambda item: (
                len(terms(item[1].title) & resume_terms) * 4
                + len(terms(item[1].description[:800]) & resume_terms),
                -item[0],
            ),
            reverse=True,
        )
        return [
            job
            for _, job in ranked_jobs[:MAX_QWEN_MATCH_CANDIDATES]
        ]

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
        by_index = {}
        for item in items:
            if not isinstance(item, dict) or item.get("index") is None:
                continue
            try:
                by_index[int(item["index"])] = item
            except (TypeError, ValueError, OverflowError):
                continue
        processed = 0
        matches = {}
        for index, job in enumerate(jobs):
            data = by_index.get(index) if resume_text and by_index else None
            if data is None:
                data = by_id.get(job.source_job_id)
            if not data:
                continue
            if not resume_text:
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
            try:
                score = int(float(str(data.get("match_score", "")).strip().rstrip("%")))
            except (TypeError, ValueError, OverflowError):
                continue
            if 0 <= score <= 100:
                missing_requirements = data.get("missing_requirements")
                matches[str(job.pk)] = {
                    "score": score,
                    "summary": data.get("match_summary") or "",
                    "missing_requirements": (
                        missing_requirements if isinstance(missing_requirements, list) else []
                    ),
                }
                if resume_text:
                    processed += 1
        return processed, matches
