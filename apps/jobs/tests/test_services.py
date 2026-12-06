from apps.jobs.services import alternative_job_key, normalize_text, normalize_url


def test_normalize_text():
    assert normalize_text("  Desenvolvedor   Python  ") == "desenvolvedor python"


def test_normalize_url_removes_tracking_parameters():
    url = "https://www.infojobs.com.br/vaga-teste__123.aspx?utm_source=google&page=1"
    assert normalize_url(url).endswith("/vaga-teste__123.aspx?page=1")


def test_alternative_job_key_is_stable():
    first = alternative_job_key("Analista", "Empresa", "Santos")
    second = alternative_job_key("Analista", "Empresa", "Santos")
    assert first == second
