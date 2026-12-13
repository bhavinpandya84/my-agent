"""Job sources. All three are free: Arbeitnow (no key), Adzuna (free key), Remotive (no key).

Every fetch_* function takes an injectable `get` so tests never touch the network.
"""
import html
import re
import time

import requests

from .models import Job

HEADERS = {"User-Agent": "job-radar/1.0 (personal job search agent)"}
TIMEOUT = 30

ADZUNA_REGION = {"us": "US", "au": "AU", "gb": "GB"}


def clean(text):
    text = re.sub(r"<[^>]+>", " ", text or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def get_json(url, params=None, retries=2):
    for attempt in range(retries + 1):
        try:
            resp = requests.get(url, params=params, headers=HEADERS, timeout=TIMEOUT)
            resp.raise_for_status()
            return resp.json()
        except (requests.RequestException, ValueError):
            if attempt == retries:
                raise
            time.sleep(2 * (attempt + 1))


# ---------- Arbeitnow (Europe + remote, no key) ----------

def parse_arbeitnow(payload):
    jobs = []
    for item in payload.get("data", []):
        jobs.append(
            Job(
                source="arbeitnow",
                title=item.get("title", ""),
                company=item.get("company_name", ""),
                location=item.get("location", ""),
                url=item.get("url", ""),
                description=clean(item.get("description", "")),
                remote=bool(item.get("remote")),
                country="EU",
                job_type=", ".join(item.get("job_types") or []),
                posted=str(item.get("created_at", "")),
                tags=list(item.get("tags") or []),
            )
        )
    return jobs


def fetch_arbeitnow(pages=3, get=get_json):
    jobs = []
    for page in range(1, pages + 1):
        payload = get("https://www.arbeitnow.com/api/job-board-api", {"page": page})
        jobs.extend(parse_arbeitnow(payload))
    return jobs


# ---------- Adzuna (free key; USA, Australia, UK, Europe) ----------

def parse_adzuna(payload, country):
    code = ADZUNA_REGION.get(country.lower(), country.upper())
    jobs = []
    for item in payload.get("results", []):
        jobs.append(
            Job(
                source="adzuna",
                title=item.get("title", ""),
                company=(item.get("company") or {}).get("display_name", ""),
                location=(item.get("location") or {}).get("display_name", ""),
                url=item.get("redirect_url", ""),
                description=clean(item.get("description", "")),
                country=code,
                job_type=" ".join(
                    x for x in (item.get("contract_type"), item.get("contract_time")) if x
                ),
                posted=item.get("created", ""),
            )
        )
    return jobs


def fetch_adzuna(app_id, app_key, countries, queries, pages=1, max_days_old=3,
                 per_page=50, get=get_json):
    jobs = []
    for country in countries:
        for query in queries:
            for page in range(1, pages + 1):
                params = {
                    "app_id": app_id,
                    "app_key": app_key,
                    "what": query,
                    "results_per_page": per_page,
                    "max_days_old": max_days_old,
                    "sort_by": "date",
                    "content-type": "application/json",
                }
                try:
                    payload = get(
                        f"https://api.adzuna.com/v1/api/jobs/{country}/search/{page}", params
                    )
                except Exception as exc:  # one bad country/query must not stop the run
                    print(f"[adzuna] {country} '{query}' failed: {exc}")
                    continue
                jobs.extend(parse_adzuna(payload, country))
    return jobs


# ---------- Remotive (small remote feed, no key; keep to 1-2 calls a day) ----------

def parse_remotive(payload):
    jobs = []
    for item in payload.get("jobs", []):
        jobs.append(
            Job(
                source="remotive",
                title=item.get("title", ""),
                company=item.get("company_name", ""),
                location=item.get("candidate_required_location", ""),
                url=item.get("url", ""),
                description=clean(item.get("description", "")),
                remote=True,
                country="REMOTE",
                job_type=item.get("job_type", ""),
                posted=item.get("publication_date", ""),
            )
        )
    return jobs


def fetch_remotive(searches, get=get_json):
    jobs = []
    for term in searches:
        try:
            payload = get("https://remotive.com/api/remote-jobs", {"search": term})
        except Exception as exc:
            print(f"[remotive] '{term}' failed: {exc}")
            continue
        jobs.extend(parse_remotive(payload))
    return jobs
