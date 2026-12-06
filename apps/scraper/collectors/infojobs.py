import re
import time
from datetime import datetime, timedelta
from urllib.parse import urlencode

import requests
from bs4 import BeautifulSoup

from apps.jobs.services import normalize_text, normalize_url

from .base import BaseCollector, CollectorResult

CITY_URLS = {
    "Praia Grande": "https://www.infojobs.com.br/vagas-de-emprego-praia+grande-em-praia-grande,-sp.aspx",
    "Santos": "https://www.infojobs.com.br/vagas-de-emprego-santos-em-santos,-sp.aspx",
    "São Vicente": "https://www.infojobs.com.br/vagas-de-emprego-sao+vicente-em-sao-vicente,-sp.aspx",
    "Cubatão": "https://www.infojobs.com.br/vagas-de-emprego-cubatao-em-cubatao,-sp.aspx",
}

DATE_FILTERS = {
    "24h": "1",
    "3dias": "2",
    "1semana": "3",
}

IT_TERMS = (
    "desenvolvedor", "software", "analista de sistemas", "suporte técnico", "suporte",
    "infraestrutura", "redes", "dados", "database", "banco de dados", "segurança da informação",
    "devops", "tecnologia da informação", "programador", "engenheiro de dados",
)


class InfoJobsCollector(BaseCollector):
    def __init__(self, timeout=20, delay=0.4, session=None):
        self.timeout = timeout
        self.delay = delay
        self.session = session or requests.Session()
        self.session.headers.update({
            "User-Agent": "NillowJobs/1.0 (job monitoring application)",
            "Accept": "application/json, text/html;q=0.9",
        })

    def collect(self, cities, date_filter=None, max_pages=10, on_job=None, should_continue=None):
        result = CollectorResult()
        seen_ids = set()

        for city in cities:
            if should_continue and not should_continue():
                return result
            base_url = CITY_URLS.get(city)
            if not base_url:
                result.warnings.append(f"Cidade não configurada: {city}")
                continue

            page_url = self._date_url(base_url, date_filter)
            try:
                response = self.session.get(page_url, timeout=self.timeout)
                response.raise_for_status()
                response.encoding = "utf-8"
            except requests.RequestException as exc:
                result.errors.append(f"{city}: falha ao consultar o InfoJobs ({exc})")
                continue

            if "text/html" not in response.headers.get("Content-Type", ""):
                result.errors.append(f"{city}: resposta inesperada do InfoJobs")
                continue

            for page in range(1, max_pages + 1):
                if should_continue and not should_continue():
                    return result
                html = response.text if page == 1 else self._fetch_fragment(page_url, page)
                if html is None:
                    break

                cards = self._parse_cards(html, city)
                if not cards:
                    break
                cards = self._filter_cards_by_date(cards, date_filter)

                for card in cards:
                    if should_continue and not should_continue():
                        return result
                    if card["source_job_id"] in seen_ids:
                        continue
                    if city == "Cubatão" and not self._is_it_job(card):
                        continue
                    seen_ids.add(card["source_job_id"])
                    result.jobs.append(card)
                    if on_job:
                        on_job(card)

                if len(cards) < 20:
                    break
                time.sleep(self.delay)

        return result

    def _date_url(self, base_url, date_filter):
        value = DATE_FILTERS.get(date_filter)
        if not value:
            return base_url
        separator = "&" if "?" in base_url else "?"
        return f"{base_url}{separator}{urlencode({'Antiguedad': value})}"

    def _fetch_fragment(self, page_url, page):
        separator = "&" if "?" in page_url else "?"
        paginated_url = f"{page_url}{separator}{urlencode({'page': page})}"
        api_url = "https://www.infojobs.com.br/mf-publicarea/VacancyList/GetVacancyListFragment"
        try:
            response = self.session.get(
                api_url,
                params={"url": paginated_url},
                timeout=self.timeout,
            )
            response.raise_for_status()
            response.encoding = "utf-8"
            payload = response.json()
            return payload.get("listFragmentHTML")
        except (requests.RequestException, ValueError):
            return None

    def _parse_cards(self, html, city):
        soup = BeautifulSoup(html, "html.parser")
        cards = []

        for card in soup.select(".js_rowCard"):
            vacancy_id = card.get("id", "")
            match = re.search(r"vacancy(\d+)", vacancy_id)
            if not match:
                match = re.search(r"__(\d+)\.aspx", str(card))
            if not match:
                continue

            source_job_id = match.group(1)
            link = card.select_one(".js_vacancyTitle a, a[href*='__']")
            if not link:
                continue
            relative_url = link.get("href") or card.get("data-href")
            if not relative_url:
                continue
            source_url = requests.compat.urljoin("https://www.infojobs.com.br", relative_url)

            title = card.select_one(".js_vacancyTitle")
            title_text = title.get_text(" ", strip=True) if title else link.get_text(" ", strip=True)
            company = card.select_one(".js_vacancyCompanyName, [class*='CompanyName']")
            if not company:
                company = next(
                    (
                        item
                        for item in card.select("a[href]")
                        if "/vaga-" not in item.get("href", "")
                        and "/vagas-" not in item.get("href", "")
                    ),
                    None,
                )
            company_text = company.get_text(" ", strip=True) if company else "Empresa não informada"
            company_text = re.sub(r"\s+", " ", company_text).strip() or "Empresa não informada"

            date_node = card.select_one(".js_date")
            published_at = date_node.get("data-value") if date_node else None
            text = card.get_text(" ", strip=True)
            modality = None
            lowered = normalize_text(text)
            if "home office" in lowered or "remoto" in lowered:
                modality = "remoto"
            elif "híbrido" in lowered or "hibrido" in lowered:
                modality = "hibrido"
            elif "presencial" in lowered:
                modality = "presencial"

            salary_match = re.search(
                r"R\$\s*[\d.,]+\s*(?:a\s*R\$\s*[\d.,]+)?",
                text,
                re.IGNORECASE,
            )
            salary_text = salary_match.group(0).strip() if salary_match else None

            cards.append({
                "source": "infojobs",
                "source_job_id": source_job_id,
                "source_url": source_url,
                "normalized_url": normalize_url(source_url),
                "title": title_text,
                "normalized_title": normalize_text(title_text),
                "company": company_text,
                "city": city,
                "location": f"{city} - SP",
                "work_modality": modality,
                "salary_text": salary_text,
                "published_at": published_at,
                "description": text[:3000],
                "raw_data": {
                    "city": city,
                    "html": str(card)[:10000],
                },
            })

        return cards

    def _is_it_job(self, card):
        searchable = normalize_text(
            f"{card.get('title', '')} {card.get('description', '')}"
        )
        return any(term in searchable for term in IT_TERMS)

    def _filter_cards_by_date(self, cards, date_filter):
        if not date_filter:
            return cards

        hours = {
            "24h": 24,
            "3dias": 72,
            "1semana": 168,
        }.get(date_filter)
        if not hours:
            return cards

        cutoff = datetime.now() - timedelta(hours=hours)
        filtered = []
        for card in cards:
            published_at = card.get("published_at")
            if not published_at:
                continue
            try:
                published = datetime.strptime(published_at, "%Y/%m/%d %H:%M:%S")
            except (TypeError, ValueError):
                continue
            if published >= cutoff:
                filtered.append(card)
        return filtered
