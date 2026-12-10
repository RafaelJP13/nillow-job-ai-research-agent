import pytest

from apps.jobs.models import Job
from apps.scraper.collectors.base import CollectorResult
from apps.scraper.services import SearchService


class RepeatedJobCollector:
    def __init__(self, jobs):
        self.jobs = jobs

    def collect(
        self, cities, date_filter=None, max_pages=10, on_job=None, should_continue=None
    ):
        for job in self.jobs:
            if on_job:
                on_job(job)
        return CollectorResult(jobs=self.jobs)


class NoopAIService:
    def process_batch(self, jobs, resume_text=""):
        return {}


@pytest.mark.django_db
def test_repeated_source_job_updates_existing_record_instead_of_creating_another():
    first = {
        "source": "infojobs",
        "source_job_id": "same-id",
        "source_url": "https://www.infojobs.com.br/vaga__same-id.aspx",
        "normalized_url": "https://www.infojobs.com.br/vaga__same-id.aspx",
        "title": "First title",
        "normalized_title": "first title",
        "company": "Example",
        "city": "Santos",
    }
    second = {**first, "title": "Updated title", "normalized_title": "updated title"}
    service = SearchService(
        RepeatedJobCollector([first, second]),
        ai_service=NoopAIService(),
    )

    history, _ = service.run(None, ["Santos"])

    assert Job.objects.filter(source="infojobs", source_job_id="same-id").count() == 1
    job = Job.objects.get(source="infojobs", source_job_id="same-id")
    assert job.title == "Updated title"
    assert history.jobs_created == 1
    assert history.jobs_updated == 1
    assert history.duplicates_removed == 1
