# Nillow Jobs

A web application that collects job listings from InfoJobs in cities across the Baixada Santista region of Brazil and helps people find opportunities that match their resumes. The project uses Django for the application and Ollama to enrich job data and calculate semantic similarity with a resume.

## Features

- Searches InfoJobs listings in Santos, São Vicente, Praia Grande, and Cubatão.
- Filters listings published in the last 24 hours, 3 days, or week.
- Keeps only listings identified as IT-related for Cubatão.
- Saves and updates jobs and companies, avoiding duplicates by source job ID.
- Uses the Qwen model running locally through Ollama to extract information and generate job summaries.
- Optionally compares resume text with job listings using BGE-M3 embeddings and ranks results by similarity.
- Allows authenticated users to mark listings as sent or removed.
- Provides a Django template-based interface with asynchronous interactions.

## Technologies

- Python 3.12+
- Django
- InfoJobs, accessed by the collector implemented in `apps/scraper/collectors/infojobs.py`
- Ollama with Qwen 2.5 for job processing and BGE-M3 for embeddings
- SQLite by default; the database can be configured through the `DATABASE_URL` variable
- PostgreSQL is available in the Docker Compose configuration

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

Install dependencies, configure the local environment, and prepare the database:

```bash
pip install -r requirements.txt
```

Windows PowerShell:

```powershell
Copy-Item .env.example .env
python manage.py migrate
python manage.py runserver
```

Linux/macOS:

```bash
cp .env.example .env
python manage.py migrate
python manage.py runserver
```

The application will be available at `http://127.0.0.1:8000/`. The main settings are listed in `.env.example`, including the Ollama URL, model names, database, and the maximum number of jobs processed in each batch.

## Application workflow

1. The user selects cities and a publication period, and optionally provides resume text.
2. The collector requests and parses job listing pages from InfoJobs.
3. The application saves the results and deduplicates listings from the source.
4. Ollama processes job information; if a resume was provided, BGE-M3 generates embeddings and the application ranks jobs by similarity.
5. Results appear in the interface, where authenticated users can also organize listings as sent or removed.

## Tests

Run the test suite with:

```bash
pytest
```

## License

See [LICENSE](LICENSE).
