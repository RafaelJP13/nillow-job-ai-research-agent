from unittest.mock import Mock, patch

import pytest
from django.test import override_settings
from django.utils import timezone

from apps.companies.models import Company
from apps.jobs.models import Job, SearchHistory
from apps.scraper.collectors.base import CollectorResult
from apps.scraper.services import OllamaEmbeddingService, SearchService


class FixtureCollector:
    def __init__(self, jobs):
        self.jobs = jobs

    def collect(self, cities, date_filter=None, max_pages=10, on_job=None, should_continue=None):
        for job in self.jobs:
            if on_job:
                on_job(job)
        return CollectorResult(jobs=self.jobs)


class FixtureEmbeddingService:
    def __init__(self):
        self.calls = []
        self.history_id = None

    def embed(self, texts):
        if self.calls and texts != ["Experiência em PHP e APIs"]:
            history = SearchHistory.objects.get(pk=self.history_id)
            if history.ai_processed:
                assert history.ai_processed == 20
        self.calls.append(texts)
        if texts == ["Experiência em PHP e APIs"]:
            return [[1.0, 0.0]]
        return [
            [1.0, 0.0] if "PHP" in text else [0.2, 0.98]
            for text in texts
        ]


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
def test_search_uses_local_embeddings_to_score_this_search():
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
    embedding_service = FixtureEmbeddingService()
    embedding_service.history_id = history.pk

    SearchService(
        FixtureCollector(collector_jobs),
        embedding_service=embedding_service,
    ).run(
        None,
        ["Santos"],
        history=history,
    )

    history.refresh_from_db()
    assert embedding_service.calls[0] == ["Experiência em PHP e APIs"]
    assert len(embedding_service.calls) == 2
    assert len(embedding_service.calls[1]) == 2
    assert history.result_job_ids == [previous_job.pk]
    assert history.jobs_found == 2
    assert history.match_data[str(previous_job.pk)]["score"] == 100
    assert history.match_data[str(unrelated_job.pk)]["score"] == 20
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
def test_embedding_search_persists_progress_after_each_small_batch():
    company = Company.objects.create(name="Empresa", normalized_name="empresa")
    collector_jobs = []
    for index in range(21):
        job = Job.objects.create(
            source_job_id=f"job-{index}",
            source_url=f"https://www.infojobs.com.br/vaga-{index}.aspx",
            normalized_url=f"https://www.infojobs.com.br/vaga-{index}.aspx",
            title=f"Desenvolvedor PHP {index}",
            normalized_title=f"desenvolvedor php {index}",
            company=company,
            city="Santos",
        )
        collector_jobs.append(_job_data(job.source_job_id, job.title))
    history = SearchHistory.objects.create(resume_text="Experiência em PHP e APIs")
    embedding_service = FixtureEmbeddingService()
    embedding_service.history_id = history.pk

    SearchService(
        FixtureCollector(collector_jobs),
        embedding_service=embedding_service,
    ).run(None, ["Santos"], history=history)

    history.refresh_from_db()
    assert [len(call) for call in embedding_service.calls] == [1, 20, 1]
    assert history.ai_processed == 21


def test_cosine_similarity_returns_percentage_on_zero_to_one_scale():
    assert SearchService._similarity_score([1.0, 0.0], [1.0, 0.0]) == 100
    assert SearchService._similarity_score([1.0, 0.0], [0.0, 1.0]) == 0


@override_settings(OLLAMA_URL="http://localhost:11434", OLLAMA_EMBEDDING_MODEL="bge-m3")
@patch("apps.scraper.services.requests.post")
def test_embedding_service_requests_vectors_from_ollama(mock_post):
    response = Mock()
    response.json.return_value = {"embeddings": [[1.0, 0.0], [0.0, 1.0]]}
    mock_post.return_value = response

    vectors = OllamaEmbeddingService().embed(["curriculo", "vaga"])

    assert vectors == [[1.0, 0.0], [0.0, 1.0]]
    mock_post.assert_called_once_with(
        "http://localhost:11434/api/embed",
        json={"model": "bge-m3", "input": ["curriculo", "vaga"]},
        timeout=120,
    )
