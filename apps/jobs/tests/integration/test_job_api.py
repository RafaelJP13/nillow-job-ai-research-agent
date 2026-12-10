from datetime import UTC, datetime

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from apps.companies.models import Company
from apps.jobs.models import Job


@pytest.fixture
def api_client(db):
    user = get_user_model().objects.create_user(username="powerbi-reader")
    token = Token.objects.create(user=user)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")
    return client


def create_job(source_job_id, title, city, published_at=None):
    company, _ = Company.objects.get_or_create(
        normalized_name="example",
        defaults={"name": "Example"},
    )
    return Job.objects.create(
        source_job_id=source_job_id,
        source_url=f"https://www.infojobs.com.br/vaga__{source_job_id}.aspx",
        normalized_url=f"https://www.infojobs.com.br/vaga__{source_job_id}.aspx",
        title=title,
        normalized_title=title.casefold(),
        company=company,
        city=city,
        published_at=published_at,
    )


@pytest.mark.django_db
def test_jobs_api_requires_a_token():
    response = APIClient().get(reverse("api:job-list"))

    assert response.status_code == 401


@pytest.mark.django_db
def test_jobs_api_filters_searches_and_paginates(api_client):
    create_job("1", "Python Developer", "Santos", timezone.now())
    create_job("2", "Senior Python Engineer", "Santos", timezone.now())
    create_job("3", "Python Developer", "Praia Grande", timezone.now())

    response = api_client.get(
        reverse("api:job-list"),
        {"city": "Santos", "search": "Python", "limit": 1, "offset": 0},
    )

    assert response.status_code == 200
    assert response.data["count"] == 2
    assert len(response.data["results"]) == 1
    assert response.data["next"] is not None
    assert response.data["results"][0]["city"] == "Santos"

    next_page = api_client.get(
        reverse("api:job-list"),
        {"city": "Santos", "search": "Python", "limit": 1, "offset": 1},
    )
    assert next_page.status_code == 200
    assert len(next_page.data["results"]) == 1
    assert next_page.data["results"][0]["id"] != response.data["results"][0]["id"]


@pytest.mark.django_db
def test_jobs_api_accepts_publication_date_filters(api_client):
    create_job(
        "old",
        "Old role",
        "Santos",
        datetime(2025, 1, 1, tzinfo=UTC),
    )
    recent = create_job("recent", "Recent role", "Santos", timezone.now())

    response = api_client.get(
        reverse("api:job-list"),
        {"published_after": "2026-01-01T00:00:00Z"},
    )

    assert response.status_code == 200
    assert [item["id"] for item in response.data["results"]] == [recent.pk]


@pytest.mark.django_db
def test_jobs_api_is_read_only(api_client):
    response = api_client.post(reverse("api:job-list"), {"title": "not allowed"})

    assert response.status_code == 405
