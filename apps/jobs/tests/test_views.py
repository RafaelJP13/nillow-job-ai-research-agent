from unittest.mock import patch

import pytest
from django.urls import reverse

from apps.companies.models import Company
from apps.jobs.models import Job, SearchHistory


@pytest.mark.django_db
def test_home_page(client):
    response = client.get(reverse("jobs:home"))
    assert response.status_code == 200
    assert b"Nillow Jobs" in response.content


@pytest.mark.django_db
def test_login_page_has_accessible_fields_and_shows_authentication_errors(client):
    response = client.get(reverse("login"))
    assert response.status_code == 200
    assert b"autocomplete=\"username\"" in response.content
    assert b"autocomplete=\"current-password\"" in response.content

    failed_login = client.post(
        reverse("login"),
        {"username": "invalid-user", "password": "invalid-password"},
    )
    assert failed_login.status_code == 200
    assert b"login-error" in failed_login.content


@pytest.mark.django_db
def test_home_does_not_list_jobs_before_search(client):
    response = client.get(reverse("jobs:home"))
    assert response.context["job_page"].paginator.count == 0


@pytest.mark.django_db
def test_search_results_disappear_after_refresh(client):
    session = client.session
    session["last_search_job_ids"] = []
    session.save()

    first_response = client.get(reverse("jobs:home"))
    assert first_response.context["job_page"].paginator.count == 0

    second_response = client.get(reverse("jobs:home"))
    assert second_response.context["job_page"].paginator.count == 0


@pytest.mark.django_db
def test_search_returns_accepted_before_collection(client):
    with patch("apps.jobs.views.Thread") as thread:
        response = client.post(
            reverse("jobs:search"),
            {"cities": "Santos", "date_filter": "24h"},
        )
    thread.assert_called_once()
    assert response.status_code == 202
    assert response.json()["accepted"] is True
    assert response.json()["history_id"] > 0
    history = SearchHistory.objects.get(pk=response.json()["history_id"])
    assert history.ai_usage == {}


@pytest.mark.django_db
def test_refresh_cancels_active_search_and_clears_its_vacancies(client):
    history = SearchHistory.objects.create(
        status=SearchHistory.RUNNING,
        result_job_ids=[123],
    )
    session = client.session
    session["current_search_history_id"] = history.pk
    session["last_search_job_ids"] = [123]
    session.save()

    response = client.get(reverse("jobs:home"))
    history.refresh_from_db()

    assert response.context["job_page"].paginator.count == 0
    assert history.status == SearchHistory.CANCELLED
    assert history.result_job_ids == []


@pytest.mark.django_db
def test_search_results_endpoint_paginates_jobs(client):
    company = Company.objects.create(name="Empresa", normalized_name="empresa")
    jobs = [
        Job.objects.create(
            source_job_id=str(index),
            source_url=f"https://www.infojobs.com.br/vaga-{index}.aspx",
            normalized_url=f"https://www.infojobs.com.br/vaga-{index}.aspx",
            title=f"Vaga {index}",
            normalized_title=f"vaga {index}",
            company=company,
            city="Santos",
        )
        for index in range(13)
    ]
    history = SearchHistory.objects.create(
        status=SearchHistory.COMPLETED,
        jobs_found=len(jobs),
        result_job_ids=[job.pk for job in jobs],
    )
    session = client.session
    session["current_search_history_id"] = history.pk
    session.save()

    response = client.get(
        reverse("jobs:search_status", args=[history.pk]),
        {"page": 2},
    )

    assert response.status_code == 200
    assert "Página 2 de 2" in response.json()["html"]
    assert response.json()["html"].count("<article") == 1


@pytest.mark.django_db
def test_search_status_displays_resume_match_data_in_ranked_order(client):
    company = Company.objects.create(name="Empresa", normalized_name="empresa")
    strong_match = Job.objects.create(
        source_job_id="strong-match",
        source_url="https://www.infojobs.com.br/vaga-strong.aspx",
        normalized_url="https://www.infojobs.com.br/vaga-strong.aspx",
        title="Desenvolvedor PHP",
        normalized_title="desenvolvedor php",
        company=company,
        city="Santos",
    )
    weaker_match = Job.objects.create(
        source_job_id="weaker-match",
        source_url="https://www.infojobs.com.br/vaga-weaker.aspx",
        normalized_url="https://www.infojobs.com.br/vaga-weaker.aspx",
        title="Analista de suporte",
        normalized_title="analista de suporte",
        company=company,
        city="Santos",
    )
    history = SearchHistory.objects.create(
        status=SearchHistory.COMPLETED,
        jobs_found=2,
        result_job_ids=[strong_match.pk, weaker_match.pk],
        match_data={
            str(strong_match.pk): {
                "score": 91,
                "summary": "Experiência em PHP corresponde aos requisitos.",
                "missing_requirements": ["Docker"],
            },
            str(weaker_match.pk): {
                "score": 62,
                "summary": "Experiência parcialmente compatível.",
                "missing_requirements": [],
            },
        },
    )
    session = client.session
    session["current_search_history_id"] = history.pk
    session.save()

    response = client.get(reverse("jobs:search_status", args=[history.pk]))
    html = response.json()["html"]

    assert response.json()["matches_found"] == 2
    assert html.index("Desenvolvedor PHP") < html.index("Analista de suporte")
    assert "91% similaridade" in html
    assert "Experiência em PHP corresponde aos requisitos." in html
    assert "Docker" in html
