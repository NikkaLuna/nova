"""Bounded public search. The caller supplies role families, never an inventory or profile."""
import os
from dataclasses import dataclass
from math import ceil

from .budget import Budget, BudgetExceeded
from .public_fetch import https_parts, RetrievalError


# Checked December 18, 2026 against developers.openai.com/api/docs/pricing and the gpt-5.4-mini model page:
# standard tier $0.75 input and $4.50 output per 1M tokens; web search $10 per 1k calls plus search content
# tokens at model rates; maximum input 272,000 tokens. Update PRICE_VERSION whenever these figures change.
MODEL = "gpt-5.4-mini-2026-03-17"
PRICE_VERSION = "openai-2026-12-18-gpt-5.4-mini-standard-websearch-10per1k"
MAX_INPUT = 272_000  # The model's input limit, which includes retrieved search content, at the uncached rate.
MAX_OUTPUT = 800
MAX_ACTIONS = 1  # max_tool_calls. Every web_search_call item is counted at the search price.


def search_cents(input_tokens, output_tokens, actions):
    return ceil((input_tokens * 75 + output_tokens * 450) / 1_000_000 + actions)


def rejected_without_charge(error) -> bool:
    """A 4xx answer other than a timeout means OpenAI refused the request, so nothing was billed."""
    status = getattr(error, "status_code", None)
    return isinstance(status, int) and 400 <= status < 500 and status != 408


MAX_CENTS = search_cents(MAX_INPUT, MAX_OUTPUT, MAX_ACTIONS)


@dataclass
class SearchResult:
    urls: list[str]
    usage: dict
    notice: str = ""


class WebSearch:
    def __init__(self, budget: Budget, client=None):
        self.budget = budget
        self.client = client

    def search(self, roles: tuple[str, ...], *, day_floor: int, month_floor: int, now) -> SearchResult:
        client = self.client
        if client is None:
            if not os.getenv("OPENAI_API_KEY"):
                return SearchResult([], {}, "Paid search paused. OPENAI_API_KEY is unavailable to this process.")
            try:
                from openai import OpenAI
            except ImportError:
                return SearchResult([], {}, "Paid search paused. Install the optional OpenAI SDK.")
            # A custom endpoint or retries would make this published price bound inapplicable.
            client = OpenAI(base_url="https://api.openai.com/v1", timeout=25, max_retries=0)
        try:
            attempt = self.budget.reserve(feature="discovery_search", price_version=PRICE_VERSION, cents=MAX_CENTS,
                                          evaluation=False, now=now, keep_day_cents=day_floor,
                                          keep_month_cents=month_floor)
        except BudgetExceeded:
            return SearchResult([], {}, "Paid search paused. Its worst-case cost exceeds the available allocation.")
        audit = {"attempt_id": attempt, "reserved_cents": MAX_CENTS}
        try:
            response = client.responses.create(
                model=MODEL, store=False, max_tool_calls=MAX_ACTIONS, max_output_tokens=MAX_OUTPUT,
                reasoning={"effort": "low"}, tools=[{"type": "web_search", "external_web_access": True}],
                tool_choice={"type": "web_search"}, include=["web_search_call.action.sources"],
                input=("Find current individual remote US job openings that can consider Texas applicants. "
                       f"Prioritize these role families in order: {', '.join(roles)}. "
                       "Prefer employer or public ATS links and openings posted in the last 48 hours. "
                       "Do not filter on published salary. Cite the specific posting pages you find."),
            ).model_dump()
        except Exception as error:
            if rejected_without_charge(error):
                self.budget.reconcile(attempt, 0)
                audit["accounted_cents"] = 0
                return SearchResult([], audit, "OpenAI declined the search request. Nothing was charged.")
            return SearchResult([], audit, "Paid search did not return usage. The shared reservation remains.")
        usage = response.get("usage") or {}
        calls = [item for item in response.get("output", []) if item.get("type") == "web_search_call"]
        counts = (usage.get("input_tokens"), usage.get("output_tokens"), len(calls))
        audit.update(zip(("input_tokens", "output_tokens", "actions"), counts))
        accounted = (all(type(value) is int and 0 <= value <= limit
                         for value, limit in zip(counts, (MAX_INPUT, MAX_OUTPUT, MAX_ACTIONS)))
                     and all(call.get("status") == "completed" for call in calls))
        if not accounted:
            return SearchResult([], audit, "Search exceeded a limit or returned incomplete usage. The reservation remains.")
        charged = search_cents(*counts)
        self.budget.reconcile(attempt, charged)
        audit["accounted_cents"] = charged
        # Raw model text is never a source. Only provider action metadata can submit leads.
        urls = []
        for call in calls:
            for source in (call.get("action") or {}).get("sources") or []:
                url = source.get("url")
                if not isinstance(url, str) or len(url) > 2083 or url in urls:
                    continue
                try:
                    https_parts(url)
                except RetrievalError:
                    continue
                urls.append(url)
        notice = "" if response.get("status") == "completed" and calls else "Paid search returned an incomplete response."
        return SearchResult(urls, audit, notice)
