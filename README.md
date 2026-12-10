# Nillow Jobs

A web application that collects job listings from InfoJobs in cities across the Baixada Santista region of Brazil and helps people find opportunities that match their resumes. The project uses Django for the application and Ollama to enrich job data and calculate semantic similarity with a resume.

## Features

- Searches InfoJobs listings in Santos, São Vicente, Praia Grande, and Cubatão.
- Filters listings published in the last 24 hours, 3 days, or week.
- Keeps only listings identified as IT-related for Cubatão.
- Saves and updates jobs and companies without duplicating a source job ID.
- Uses the Qwen model running locally through Ollama to extract information and generate job summaries.
- Optionally compares resume text with job listings using BGE-M3 embeddings and ranks results by similarity.
- Allows authenticated users to mark listings as sent or removed.
- Provides a Django template-based interface with asynchronous interactions.
- Provides a read-only, token-authenticated REST API for Power BI.

## Technologies

- Python 3.12+
- Django
- Django REST Framework and django-filter
- InfoJobs, accessed by the collector implemented in `apps/scraper/collectors/infojobs.py`
- Ollama with Qwen 2.5 for job processing and BGE-M3 for embeddings
- PostgreSQL 16 as the default application database, configured through `DATABASE_URL`

**Not currently implemented:** The code does not use Tavily. Playwright integration is also not implemented; the current collector uses `requests` and BeautifulSoup.

## Prerequisites

- Python 3.12 or later
- [Ollama](https://ollama.com/) installed and running
- The models used by the application available in Ollama:

```bash
ollama pull qwen2.5:1.5b
ollama pull bge-m3
```

Qwen is used to enrich job data. BGE-M3 is required for resume-based searches.

## Installation and running

Clone the repository and enter its directory:

```bash
git clone https://github.com/RafaelJP13/nillow-ai-research-agent.git
cd nillow-ai-research-agent
```

Create and activate a virtual environment:

```bash
python -m venv .venv
```

Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
```

Linux/macOS:

```bash
source .venv/bin/activate
```

Install dependencies and configure the local environment:

```bash
pip install -r requirements.txt
```

Copy `.env.example` to `.env`, then start the application and PostgreSQL with Docker Compose:

```powershell
Copy-Item .env.example .env
docker compose up --build -d
docker compose exec web python manage.py migrate
```

The application is available at `http://127.0.0.1:8000/`. To run Django on the host instead of in Docker, start only PostgreSQL with `docker compose up -d db`, activate the virtual environment, then run `python manage.py migrate` and `python manage.py runserver`. The host `DATABASE_URL` connects to PostgreSQL on `127.0.0.1:5432`; `DATABASE_URL_DOCKER` is the Compose service connection and can be overridden for a managed database.

The Compose credentials are for local development only. Use strong credentials and HTTPS in production.

The main settings are listed in `.env.example`, including the Ollama URL, model names, database, and the maximum number of jobs processed in each batch.

## REST API for Power BI

The API is read-only and uses Django REST Framework token authentication. It provides a stable, paginated job feed; scraped HTML and internal AI payloads are not exposed.

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/api/v1/jobs/` | List jobs |
| `GET` | `/api/v1/jobs/{id}/` | Retrieve one job |

Create a dedicated Django user and token inside the web container:

```bash
docker compose exec web python manage.py shell
```

```python
from django.contrib.auth import get_user_model
from rest_framework.authtoken.models import Token

user = get_user_model().objects.create_user(username="powerbi_reader")
token, _ = Token.objects.get_or_create(user=user)
print(token.key)
```

Send the token in the `Authorization` header:

```http
Authorization: Token <your-token>
```

Available list parameters:

| Parameter | Example | Meaning |
| --- | --- | --- |
| `city` | `city=Santos` | Case-insensitive city filter |
| `source` | `source=infojobs` | Case-insensitive source filter |
| `work_modality` | `work_modality=remoto` | Case-insensitive modality filter |
| `published_after` | `published_after=2026-01-01T00:00:00Z` | Inclusive publication start |
| `published_before` | `published_before=2026-12-31T23:59:59Z` | Inclusive publication end |
| `search` | `search=Python` | Search title, company, city, summary, and professional area |
| `limit` / `offset` | `limit=100&offset=0` | Pagination; defaults to 100 and caps at 500 |

List responses contain `count`, `next`, `previous`, and `results`. Results are ordered by publication date and ID for stable pagination. Each job includes source ID, title, description, source URL, company, location, salary, modality, requirements, summary, professional area, and publication/creation/update timestamps.

Example Power Query (M) to fetch all pages:

```powerquery
let
    BaseUrl = "https://your-host/",
    ApiToken = "REPLACE_WITH_TOKEN",
    PageSize = 100,
    GetPage = (Offset as number) as record =>
        Json.Document(
            Web.Contents(
                BaseUrl,
                [
                    RelativePath = "api/v1/jobs/",
                    Query = [
                        limit = Number.ToText(PageSize),
                        offset = Number.ToText(Offset)
                    ],
                    Headers = [Authorization = "Token " & ApiToken]
                ]
            )
        ),
    Pages = List.Generate(
        () => [Offset = 0, Page = GetPage(0)],
        each List.Count([Page][results]) > 0,
        each [
            Offset = [Offset] + PageSize,
            Page = GetPage([Offset] + PageSize)
        ],
        each [Page][results]
    ),
    Rows = List.Combine(Pages),
    Jobs = Table.FromRecords(Rows)
in
    Jobs
```

For Power BI Service, use HTTPS and configure the Web data source credentials as Anonymous when supplying the token header. Store the token as a protected parameter; do not commit it to Power Query or source control. The API only supports read operations, so its token cannot create, update, or delete jobs.

## Application workflow

1. The user selects cities and a publication period, and optionally provides resume text.
2. The collector requests and parses job listing pages from InfoJobs.
3. The application saves the results and deduplicates listings from the source.
4. Ollama processes job information; if a resume was provided, BGE-M3 generates embeddings and the application ranks jobs by similarity.
5. Results appear in the interface, where authenticated users can also organize listings as sent or removed.

## Tests

The test suite follows a testing pyramid:

- `apps/jobs/tests/unit/`: fast serializer contract tests without a database.
- `apps/jobs/tests/integration/`: API, PostgreSQL model constraints, filtering, pagination, authentication, and deduplication.
- `apps/jobs/tests/e2e/`: an HTTP-level Power BI API consumer contract test.

Run an individual layer or the full suite with:

```bash
pytest apps/jobs/tests/unit
pytest apps/jobs/tests/integration
pytest apps/jobs/tests/e2e
pytest
```

When using Docker Compose, run the tests against PostgreSQL with `docker compose exec web pytest`.

## License

See [LICENSE](LICENSE).
