from datetime import UTC, datetime
from types import SimpleNamespace

from apps.jobs.api.serializers import JobSerializer


def test_job_serializer_flattens_company_and_excludes_scraper_payload():
    job = SimpleNamespace(
        id=1,
        source="infojobs",
        source_job_id="123",
        title="Python Developer",
        description="Build Python services.",
        source_url="https://www.infojobs.com.br/vaga__123.aspx",
        company=SimpleNamespace(name="Example"),
        city="Santos",
        location="Santos - SP",
        salary_text=None,
        work_modality="hibrido",
        requirements=["Python"],
        summary="Develop backend services.",
        professional_area="Tecnologia",
        published_at=datetime(2026, 12, 1, tzinfo=UTC),
        created_at=datetime(2026, 12, 1, tzinfo=UTC),
        updated_at=datetime(2026, 12, 1, tzinfo=UTC),
        raw_data={"html": "<article>internal scraper content</article>"},
    )

    data = JobSerializer(job).data

    assert data["company_name"] == "Example"
    assert data["title"] == "Python Developer"
    assert "raw_data" not in data
    assert "ai_data" not in data
