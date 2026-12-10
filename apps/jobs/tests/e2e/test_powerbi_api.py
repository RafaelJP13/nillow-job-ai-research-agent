import pytest
import requests
from django.contrib.auth import get_user_model
from rest_framework.authtoken.models import Token

from apps.companies.models import Company
from apps.jobs.models import Job


@pytest.mark.django_db(transaction=True)
def test_powerbi_consumer_can_read_jobs_over_http(live_server):
    user = get_user_model().objects.create_user(username="powerbi-e2e")
    token = Token.objects.create(user=user)
    company = Company.objects.create(name="Example", normalized_name="example")
    Job.objects.create(
        source_job_id="e2e-1",
        source_url="https://www.infojobs.com.br/vaga__e2e-1.aspx",
        normalized_url="https://www.infojobs.com.br/vaga__e2e-1.aspx",
        title="Data Analyst",
        normalized_title="data analyst",
        company=company,
        city="Santos",
    )

    response = requests.get(
        f"{live_server.url}/api/v1/jobs/",
        headers={"Authorization": f"Token {token.key}"},
        timeout=10,
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["count"] == 1
    assert payload["results"][0]["title"] == "Data Analyst"
    assert payload["results"][0]["company_name"] == "Example"
