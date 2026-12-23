"""TheirStack jobs API (https://theirstack.com/en/docs/api-reference), the Phase 4B primary source.

Checked Dec 18, 2026: Bearer API key; POST /v1/jobs/search costs 1 credit per job returned and nothing for
an empty result; GET /v1/billing/credit-balance is free. The free plan gives 350 credits a month, at most 25
results per request and 10 requests a minute. Its Terms license free-plan data for "evaluating the
Services", so ongoing use after the Phase 4B.2 evaluation needs a paid plan or TheirStack's confirmation.
Nova never buys credits or changes the plan. Only role names, public skill terms, country and workplace type are sent.
"""
import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass

from .roles import RolePreferences, term_pattern

API = "https://api.theirstack.com"
KEY_VARIABLE = "THEIRSTACK_API_KEY"
TIMEOUT = 30
FREE_PAGE_LIMIT = 25
PAID_PAGE_LIMIT = 500


class TheirStackError(RuntimeError):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


@dataclass
class SearchPage:
    jobs: list[dict]
    charged: int
    remaining: int | None


def windows_user_key() -> str:
    if os.name != "nt":
        return ""
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as environment:
            value, _ = winreg.QueryValueEx(environment, KEY_VARIABLE)
    except OSError:
        return ""
    return value.strip() if isinstance(value, str) else ""


def api_key() -> str:
    # Both the dashboard and the scheduled runner can inherit an older environment.
    return windows_user_key() or os.getenv(KEY_VARIABLE, "").strip()


class HttpTransport:
    """Fixed host, HTTPS only, bounded time. Tests replace this with a fixture."""

    def request(self, method: str, path: str, key: str, body: dict | None = None) -> tuple[dict, dict]:
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(API + path, data=data, method=method, headers={
            "Authorization": f"Bearer {key}", "Content-Type": "application/json", "Accept": "application/json",
            "User-Agent": "NovaCareerAssistant/1.0"})
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
                payload = json.loads(response.read(20_000_000))
                return payload, {name.lower(): value for name, value in response.headers.items()}
        except urllib.error.HTTPError as error:
            raise TheirStackError(message_for(error.code), error.code) from error
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as error:
            raise TheirStackError("TheirStack could not be reached.") from error


def message_for(status: int) -> str:
    return {401: "TheirStack rejected the API key.", 402: "TheirStack credits are used up for this period.",
            422: "TheirStack rejected the search filters.", 429: "TheirStack rate limit reached. Nova will try later."
            }.get(status, f"TheirStack returned an error ({status}).")


class TheirStack:
    def __init__(self, transport=None, key: str | None = None):
        self.transport = transport or HttpTransport()
        self.key = key

    def available(self) -> bool:
        return bool(self.key or api_key())

    def _call(self, method, path, body=None):
        key = self.key or api_key()
        if not key:
            raise TheirStackError(f"Set {KEY_VARIABLE} to use TheirStack.")
        return self.transport.request(method, path, key, body)

    def balance(self) -> int:
        payload, _ = self._call("GET", "/v1/billing/credit-balance")
        left = payload.get("credits_left")
        if type(left) is not int:
            raise TheirStackError("TheirStack did not report a credit balance.")
        return left

    def search(self, body: dict) -> SearchPage:
        payload, headers = self._call("POST", "/v1/jobs/search", body)
        jobs = [job for job in payload.get("data") or [] if isinstance(job, dict)]
        if len(jobs) > body["limit"]:
            raise TheirStackError("TheirStack returned more jobs than requested.")

        def number(name):
            try:
                return int(headers.get(name))
            except (TypeError, ValueError):
                return None

        charged = number("x-credits-charged")
        return SearchPage(jobs, len(jobs) if charged is None else charged, number("x-credits-remaining"))


# A secondary role must also describe software or AI work in its text, not only data movement.
SOFTWARE_WORK = (r"(?i)\b(LLMs?|LangChain|OpenAI|generative AI|AI agents?|software (engineering|development)|"
                 r"backend|back-end|microservices|REST(ful)? APIs?)\b")


def search_body(preferences: RolePreferences, *, limit: int, discovered_after: str, exclude_ids: list[int],
                secondary: bool = False) -> dict:
    """Only public search criteria. Never the owner's identity, résumé or inventory.

    Different filters combine with AND, so each paid result has a target title, mentions a search term and
    has no avoided word in its title.
    """
    roles = preferences.secondary_roles if secondary else preferences.roles
    # Title filters match whole words in any order, so "Backend" needs its two-word spelling as well.
    titles = [spelling for role in roles for spelling in dict.fromkeys((role, re.sub(r"(?i)\bbackend\b", "Back End", role)))]
    body = {
        "job_title_or": titles,
        # Upstream country filter from the owner's work location. Nova still validates every result locally.
        "job_country_code_or": [preferences.place.code if hasattr(preferences, "place") else "US"],
        "workplace_types_or": ["remote"],
        "posted_at_max_age_days": 2,
        "discovered_at_gte": discovered_after,
        "limit": limit,
    }
    if preferences.search_terms:
        body["job_description_contains_or"] = preferences.search_terms
    if preferences.avoid_titles:
        body["job_title_pattern_not"] = [rf"(?:^|\W){term_pattern(term)}(?:\W|$)" for term in preferences.avoid_titles]
    if secondary:
        body["job_description_pattern_and"] = [SOFTWARE_WORK]
    if exclude_ids:
        body["job_id_not"] = exclude_ids
    return body


def job_data(job: dict) -> dict:
    """Map a TheirStack job to the extractor's normalized fields."""
    company = job.get("company_object") if isinstance(job.get("company_object"), dict) else {}

    def cents(value):
        return int(value * 100) if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0 else None

    low, high = cents(job.get("min_annual_salary_usd")), cents(job.get("max_annual_salary_usd"))
    locations = job.get("locations") if isinstance(job.get("locations"), list) else []
    location = "; ".join(str(item.get("display_name") or item.get("name") or "") for item in locations
                         if isinstance(item, dict)) or str(job.get("location") or "")
    return {
        "title": job.get("job_title"), "company": company.get("name") or job.get("company"),
        "description": job.get("description") or "", "location": location,
        "requisition": job.get("requisition_id"),
        "workplace": "remote" if job.get("remote") else "hybrid" if job.get("hybrid") else "",
        "posted": job.get("date_posted"), "pay": (low, high) if not (low and high and low > high) else (None, None),
        "employment": " ".join(job.get("employment_statuses") or []) if isinstance(job.get("employment_statuses"), list) else "",
    }
