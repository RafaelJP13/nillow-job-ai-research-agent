import pytest
from django.test import override_settings
from django.utils import timezone

from apps.companies.models import Company
from apps.jobs.models import Job, SearchHistory
from apps.scraper.collectors.base import CollectorResult
from apps.scraper.services import SearchService


class FixtureCollector:
    def __init__(self, jobs):
        self.jobs = jobs

    def collect(self, cities, date_filter=None, max_pages=10, on_job=None, should_continue=None):
        for job in self.jobs:
            if on_job:
                on_job(job)
        return CollectorResult(jobs=self.jobs)


class FixtureAIService:
    def __init__(self):
        self.seen_job_ids = []
        self.history_id = None

    def process_batch(self, jobs, resume_text=""):
        assert resume_text == "Experiência em PHP e APIs"
        if self.seen_job_ids:
            history = SearchHistory.objects.get(pk=self.history_id)
            assert history.match_data
        self.seen_job_ids.extend(job.source_job_id for job in jobs)
        scores = {"already-processed": 91, "unrelated": 18}
        return {
            "matches": [
                {
                    "index": index,
                    "match_score": scores[job.source_job_id],
                    "match_summary": "Compatível com a experiência.",
                }
                for index, job in enumerate(jobs)
            ],
        }


class EmptyAIService:
    def __init__(self):
        self.calls = 0

    def process_batch(self, jobs, resume_text=""):
        self.calls += 1
        return {}


def _job_data(source_job_id, title):
    return {
        "source": "infojobs",
        "source_job_id": source_job_id,
        "source_url": f"https://www.infojobs.com.br/vaga-{source_job_id}.aspx",
        "normalized_url": f"https://www.infojobs.com.br/vaga-{source_job_id}.aspx",
        "title": title,
        "normalized_title": title.casefold(),
        "description": "Vaga de desenvolvimento de software.",
        "company": "Empresa",
        "city": "Santos",
        "location": "Santos - SP",
    }


@pytest.mark.django_db
@override_settings(MAX_JOBS_PER_AI_BATCH=1)
def test_search_scores_only_this_search_and_hides_low_matches():
    company = Company.objects.create(name="Empresa", normalized_name="empresa")
    previous_job = Job.objects.create(
        source_job_id="already-processed",
        source_url="https://www.infojobs.com.br/vaga-already-processed.aspx",
        normalized_url="https://www.infojobs.com.br/vaga-already-processed.aspx",
        title="Desenvolvedor PHP",
        normalized_title="desenvolvedor php",
        company=company,
        city="Santos",
        ai_processed_at=timezone.now(),
    )
    unrelated_job = Job.objects.create(
        source_job_id="unrelated",
        source_url="https://www.infojobs.com.br/vaga-unrelated.aspx",
        normalized_url="https://www.infojobs.com.br/vaga-unrelated.aspx",
        title="Operador de loja",
        normalized_title="operador de loja",
        company=company,
        city="Santos",
        ai_processed_at=timezone.now(),
    )
    collector_jobs = [
        _job_data(previous_job.source_job_id, previous_job.title),
        _job_data(unrelated_job.source_job_id, unrelated_job.title),
    ]
    history = SearchHistory.objects.create(
        resume_text="Experiência em PHP e APIs",
    )
    ai_service = FixtureAIService()
    ai_service.history_id = history.pk

    SearchService(FixtureCollector(collector_jobs), ai_service).run(
        None,
        ["Santos"],
        history=history,
    )

    history.refresh_from_db()
    assert ai_service.seen_job_ids == ["already-processed", "unrelated"]
    assert history.result_job_ids == [previous_job.pk]
    assert history.jobs_found == 2
    assert history.match_data[str(previous_job.pk)]["score"] == 91
    assert history.match_data[str(unrelated_job.pk)]["score"] == 18
    previous_job.refresh_from_db()
    assert "match_score" not in previous_job.ai_data
    assert SearchService._matching_result_ids(
        [previous_job, unrelated_job],
        {
            str(previous_job.pk): {"score": 42},
            str(unrelated_job.pk): {"score": 35},
        },
    ) == [previous_job.pk, unrelated_job.pk]


@pytest.mark.django_db
@override_settings(MAX_JOBS_PER_AI_BATCH=1)
def test_search_stops_after_first_unscored_ai_batch():
    collector_jobs = [
        _job_data("vacancy-one", "Desenvolvedor PHP"),
        _job_data("vacancy-two", "Desenvolvedor Node.js"),
    ]
    history = SearchHistory.objects.create(
        resume_text="Experiência em PHP e APIs",
    )
    ai_service = EmptyAIService()

    SearchService(FixtureCollector(collector_jobs), ai_service).run(
        None,
        ["Santos"],
        history=history,
    )

    history.refresh_from_db()
    assert ai_service.calls == 1
    assert history.status == SearchHistory.COMPLETED_WITH_WARNINGS
    assert history.result_job_ids == []
    assert "O Qwen não retornou uma pontuação válida" in history.error_message
