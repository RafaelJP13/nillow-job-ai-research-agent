import hashlib
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


def normalize_text(value):
    if not value:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip().casefold()


def normalize_url(url):
    if not url:
        return ""
    parts = urlsplit(url)
    query = {
        key: value
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if key.casefold() not in {"utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term"}
    }
    path = re.sub(r"/+$", "", parts.path)
    return urlunsplit(("https", "www.infojobs.com.br", path, urlencode(query), "")).lower()


def alternative_job_key(title, company, location):
    value = "|".join((normalize_text(title), normalize_text(company), normalize_text(location)))
    return hashlib.sha256(value.encode("utf-8")).hexdigest()
