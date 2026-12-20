import html
import json
import re
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from typing import Any

from .evidence import CONCERNS, find_topics
from .job_urls import Board, board_for, url_identity
from .public_fetch import PublicFetch, RetrievalError, https_parts
from .screening import YEARS, JobInput, PostingDetails, required_years


BLOCKS = {"p", "br", "ul", "ol", "li", "div", "section", "article", "main", "h1", "h2", "h3", "h4"}
HIDDEN = {"script", "style", "noscript", "nav", "footer", "header", "form", "svg", "iframe", "template"}
REGIONS = {"main", "article"}
PAY_CONTEXT = re.compile(r"\b(salary|base pay|base compensation|annual pay|annual compensation)\b", re.I)
NON_ANNUAL = re.compile(r"\b(hour(?:ly)?|weekly|monthly|per day|per hour|CAD|EUR|GBP|AUD)\b", re.I)
ANNUAL = re.compile(r"\b(annual(?:ly)?|yearly|per year|a year|per annum)\b", re.I)
PAY_AMOUNT = r"\$\s*([\d,]+(?:\.\d+)?\s*[kK]?)"
PAY_RANGE = re.compile(PAY_AMOUNT + r"\s*(?:[-–—]|to)\s*(?:\$\s*)?([\d,]+(?:\.\d+)?\s*[kK]?)", re.I)
EXPIRED = re.compile(r"\b(?:job (?:is )?no longer available|position (?:has been|is) filled|posting (?:has )?expired|applications (?:are )?closed)\b", re.I)
BLOCKED_PAGE = re.compile(r"^(?:access denied|sign in|log in|verify (?:that )?you|just a moment|captcha)\b", re.I)
QUALIFIERS = {
    "education": re.compile(r"\b(bachelor|master|doctorate|degree|diploma)\b", re.I),
    "travel": re.compile(r"\b(travel|onsite onboarding|in.person onboarding)\b", re.I),
    "on_call": re.compile(r"\bon[- ]call\b", re.I),
    "clearance": re.compile(r"\b(clearance|security vetting)\b", re.I),
}


class Document(HTMLParser):
    def __init__(self, value: str):
        super().__init__(convert_charrefs=True)
        self.whole = []
        self.main = []
        self.headings = []
        self.meta = {}
        self.structured = []
        self.hidden: list[str] = []
        self.region = 0
        self.heading = 0
        self.script = None
        self.feed(value)
        self.close()

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        if tag == "script" and data.get("type") == "application/ld+json":
            self.script = []
        if tag in HIDDEN:
            self.hidden.append(tag)
        if self.hidden:
            return
        if tag in REGIONS:
            self.region += 1
        if tag == "h1":
            self.heading += 1
        if tag == "meta":
            key = data.get("property") or data.get("name")
            if key and data.get("content"):
                self.meta[key] = data["content"]
        if tag in BLOCKS:
            self.handle_data("\n")

    def handle_endtag(self, tag):
        if tag == "script" and self.script is not None:
            try:
                self.structured.append(json.loads("".join(self.script)))
            except ValueError:
                pass
            self.script = None
        if tag in self.hidden:
            while self.hidden.pop() != tag:
                pass
            return
        if self.hidden:
            return
        if tag in BLOCKS:
            self.handle_data("\n")
        if tag == "h1" and self.heading:
            self.heading -= 1
        if tag in REGIONS and self.region:
            self.region -= 1

    def handle_data(self, data):
        if self.script is not None:
            self.script.append(data)
        if not self.hidden:
            self.whole.append(data)
            if self.region:
                self.main.append(data)
            if self.heading:
                self.headings.append(data)


def text_lines(parts) -> str:
    return "\n".join(line for raw in "".join(parts).splitlines() if (line := " ".join(raw.split())))


def plain(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    if re.search(r"&lt;/?[a-z]", value, re.I) and "<" not in value:
        value = html.unescape(value)
    return text_lines(Document(value).whole if re.search(r"<[a-z!/]", value, re.I) else [html.unescape(value)])


def object_or_empty(value) -> dict:
    return value if isinstance(value, dict) else {}


def sequence(value) -> list:
    return value if isinstance(value, list) else [value] if value is not None else []


def date_value(value) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def expired(deadline) -> bool:
    if not isinstance(deadline, str):
        return False
    try:
        instant = datetime.fromisoformat(deadline)
        if instant.tzinfo:
            return instant < datetime.now(UTC)
    except ValueError:
        pass
    end = date_value(deadline)
    return end is not None and end < datetime.now(UTC).date()


def money(value) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        text = str(value).replace(",", "").replace(" ", "").lower()
        amount = Decimal(text.removesuffix("k")) * (100_000 if text.endswith("k") else 100)
        return int(amount) if amount.is_finite() and 0 < amount <= 1_000_000_000 else None
    except (InvalidOperation, ValueError):
        return None


def structured_pay(raw: dict) -> tuple[int | None, int | None]:
    value = object_or_empty(raw.get("value")) or raw
    currency = str(raw.get("currency") or raw.get("currencyCode") or "").upper()
    unit = str(value.get("unitText") or raw.get("interval") or "").upper().replace("-", "_")
    if currency != "USD" or unit not in {"YEAR", "YEARLY", "ANNUAL", "ANNUALLY", "PER_YEAR"}:
        return None, None
    fixed = money(value.get("value"))
    low = money(value.get("minValue", value.get("min"))) or fixed
    high = money(value.get("maxValue", value.get("max"))) or fixed
    return (None, None) if low is not None and high is not None and low > high else (low, high)


def text_pay(description: str) -> tuple[tuple[int | None, int | None], bool]:
    ranges = set()
    for line in description.splitlines():
        if PAY_CONTEXT.search(line) and ANNUAL.search(line) and not NON_ANNUAL.search(line):
            pairs = PAY_RANGE.findall(line)
            for low, high in pairs:
                values = money(low), money(high)
                if None not in values and 2_000_000 <= values[0] <= values[1]:
                    ranges.add(values)
            amounts = re.findall(PAY_AMOUNT, line)
            if not pairs and len(amounts) == 1 and (amount := money(amounts[0])) and amount >= 2_000_000:
                if re.search(r"\b(?:up to|maximum)\b", line, re.I):
                    ranges.add((None, amount))
                elif re.search(r"\b(?:starting at|minimum|from)\b", line, re.I):
                    ranges.add((amount, None))
                else:
                    ranges.add((amount, amount))
    return (next(iter(ranges)) if len(ranges) == 1 else (None, None)), len(ranges) > 1


def board_data(board: Board, raw: dict) -> dict:
    if board.provider == "Greenhouse":
        if str(raw.get("id")) != board.posting:
            raise RetrievalError("The board did not return the requested posting.")
        return {"title": raw.get("title"), "company": raw.get("company_name"), "description": plain(raw.get("content")),
                "location": object_or_empty(raw.get("location")).get("name"), "posted": raw.get("first_published"),
                "deadline": raw.get("application_deadline"), "requisition": raw.get("requisition_id")}
    if board.provider == "Lever":
        if str(raw.get("id")).lower() != board.posting.lower():
            raise RetrievalError("The board did not return the requested posting.")
        parts = [raw.get("descriptionPlain") or raw.get("description")]
        for item in sequence(raw.get("lists")):
            item = object_or_empty(item)
            parts.extend([item.get("text"), item.get("content")])
        parts.extend([raw.get("additionalPlain") or raw.get("additional"), raw.get("salaryDescriptionPlain")])
        categories = object_or_empty(raw.get("categories"))
        return {"title": raw.get("text"), "company": raw.get("companyName"), "description": "\n".join(filter(None, map(plain, parts))),
                "location": categories.get("location"), "employment": categories.get("commitment"),
                "workplace": raw.get("workplaceType"), "pay": structured_pay(object_or_empty(raw.get("salaryRange")))}
    for item in sequence(raw.get("jobs")):
        job = object_or_empty(item)
        if not isinstance(job.get("jobUrl"), str) or board_for(job["jobUrl"]) != board:
            continue
        pay_values = set()
        for tier in sequence(object_or_empty(job.get("compensation")).get("compensationTiers")):
            if object_or_empty(tier).get("additionalInformation"):
                continue
            for component in sequence(object_or_empty(tier).get("components")):
                if str(object_or_empty(component).get("compensationType")).lower() == "salary":
                    pair = structured_pay(component)
                    if any(pair):
                        pay_values.add(pair)
        return {"title": job.get("title"), "company": job.get("companyName"),
                "description": plain(job.get("descriptionPlain") or job.get("descriptionHtml")),
                "location": job.get("location"), "employment": job.get("employmentType"),
                "workplace": job.get("workplaceType") or ("remote" if job.get("isRemote") is True else ""),
                "posted": job.get("publishedAt"), "pay": next(iter(pay_values)) if len(pay_values) == 1 else (None, None),
                "conflicting_pay": len(pay_values) > 1}
    raise RetrievalError("The posting is no longer listed on this board.", 404)


def structured_postings(value):
    for item in sequence(value):
        if isinstance(item, dict):
            if any(str(item_type).rstrip("/").split("/")[-1] == "JobPosting"
                   for item_type in sequence(item.get("@type"))):
                yield item
            yield from structured_postings(item.get("@graph"))


def same_posting(value, url: str) -> bool:
    try:
        return isinstance(value, str) and url_identity(value) == url_identity(url)
    except ValueError:
        return False


def page_data(page, url: str, hosted: bool) -> dict:
    content = Document(page)
    candidates = [job for value in content.structured for job in structured_postings(value)]
    matching = [job for job in candidates if same_posting(job.get("url"), url)]
    if len(candidates) > 1 and len(matching) != 1:
        raise RetrievalError("This page contains several postings. Use an individual job URL.")
    job = matching[0] if matching else candidates[0] if candidates else {}
    title = plain(job.get("title")) or text_lines(content.headings)
    if BLOCKED_PAGE.search(title):
        raise RetrievalError("This posting is behind an access restriction. Paste the description instead.")
    if EXPIRED.search(title) or expired(job.get("validThrough")):
        raise RetrievalError("This posting appears to have expired.", 410)
    fallback = text_lines(content.main)
    if not job and (not title or not fallback):
        raise RetrievalError("No readable job description was found. Paste the posting text instead.")
    if EXPIRED.search(fallback[:350]) and not job:
        raise RetrievalError("This posting appears to have expired.", 410)
    regions = [str(region.get("name") or "") for item in sequence(job.get("applicantLocationRequirements"))
               if (region := object_or_empty(item))]
    addresses = []
    for item in sequence(job.get("jobLocation")):
        address = object_or_empty(object_or_empty(item).get("address"))
        addresses.extend(str(address.get(key) or "") for key in ("addressLocality", "addressRegion", "addressCountry"))
    return {"title": title, "company": object_or_empty(job.get("hiringOrganization")).get("name")
            or (content.meta.get("og:site_name") if not hosted and job else ""),
            "description": plain(job.get("description")) or fallback,
            "workplace": "remote" if job.get("jobLocationType") == "TELECOMMUTE" else "",
            "location": ", ".join(filter(None, addresses)),
            "regions": regions, "employment": " ".join(str(value) for value in sequence(job.get("employmentType"))),
            "industry": job.get("industry"), "posted": job.get("datePosted"),
            "pay": structured_pay(object_or_empty(job.get("baseSalary"))),
            "canonical": job.get("url"), "requisition": object_or_empty(job.get("identifier")).get("value"),
            "provider": "JobPosting JSON-LD" if job else "Public HTML"}


def details_from(description: str) -> PostingDetails:
    required, preferred = set(), set()
    minimums, preferred_minimums = [], []
    facts = {key: [] for key in QUALIFIERS}
    concerns = []
    section = ""
    for line in description.splitlines():
        marker = line.lower().strip().rstrip(":")
        if marker in {"what you’ll need", "what you'll need", "qualifications", "requirements",
                      "minimum qualifications", "required qualifications", "preferred qualifications",
                      "preferred skills", "nice to have", "bonus points", "what you’ll do", "what you'll do",
                      "responsibilities", "pay & perks", "benefits"}:
            section = ("preferred" if re.search(r"preferred|nice|bonus", marker) else "required"
                       if re.search(r"qualifications|requirements|need", marker) else "")
            continue
        is_preferred = bool(re.search(r"\b(preferred|a plus|nice to have|desirable)\b", line, re.I))
        is_required = bool(re.search(r"\b(required|must|minimum|requires?)\b", line, re.I))
        if is_preferred or section == "preferred" and not is_required:
            preferred.update(find_topics(line, set()))
            preferred_minimums.extend(int(item[1]) for item in YEARS.finditer(line))
        elif is_required or section == "required":
            required.update(find_topics(line, set()))
            explicit = required_years(line)
            years = explicit or ([int(item[1]) for item in YEARS.finditer(line)] if section == "required" else [])
            if years:
                minimums.append(min(years) if re.search(r"\bor\b", line, re.I) else max(years))
        for key, pattern in QUALIFIERS.items():
            if pattern.search(line) and len(line) <= 1000:
                facts[key].append(line)
        for label, pattern in CONCERNS.items():
            if re.search(pattern, line, re.I) and len(line) <= 500:
                concerns.append(f"{label} · {line}")
    return PostingDetails(required_years=min(100, max(minimums)) if minimums else None,
                          preferred_years=min(100, max(preferred_minimums)) if preferred_minimums else None,
                          required_skills=sorted(required), preferred_skills=sorted(preferred - required),
                          concerns=list(dict.fromkeys(concerns))[:30],
                          **{key: "\n".join(dict.fromkeys(lines))[:3000] for key, lines in facts.items()})


def normalize_job(url: str, data: dict) -> tuple[JobInput, list[str]]:
    description = str(data.get("description") or "")
    warnings = []
    if len(description) > 30_000:
        description = description[:30_000]
        warnings.append("This long posting was truncated. Review the original for any omitted requirements.")
    if not description:
        warnings.append("No job description was available. Paste the posting text before relying on the match.")
    location = plain(data.get("location"))
    signals = f"{data.get('workplace') or ''}\n{location}\n{description}"
    work_hint = (data.get("workplace") or "") + " " + location
    if (re.search(r"\bhybrid\b", work_hint, re.I) or
        re.search(r"\b(?:hybrid\s+(?:role|work|position|schedule)|\d+ days (?:a|per) week in (?:the )?office)\b", description, re.I)):
        workplace = "hybrid"
    elif re.search(r"\b(?:fully remote|remote.first|remote only|100% remote|remote (?:role|position|opportunity))\b", signals, re.I) or re.search(r"\bremote\b", work_hint, re.I):
        workplace = "remote"
    elif re.search(r"\b(?:on.site|onsite|in.office)\b", (data.get("workplace") or "") + " " + location, re.I):
        workplace = "onsite"
    else:
        workplace = "unknown"
    regions = data.get("regions") or []
    texas = "unknown"
    if re.search(r"\b(?:except|excluding)\b[^.\n]{0,120}\bTexas\b|\bTexas\b[^.\n]{0,30}\b(?:ineligible|excluded)\b", description, re.I):
        texas = "excluded"
    elif (any(region.lower() in {"texas", "tx"} for region in regions)
          or re.search(r"\b(?:anywhere in (?:the )?(?:US|U\.S\.|United States)|all 50 states)\b", description, re.I)
          or re.search(r"\b(?:eligible|remote)\b[^.\n]{0,60}\bTexas\b", location + "\n" + description, re.I)):
        texas = "allowed"
    employment_raw = str(data.get("employment") or "").lower()
    if re.search(r"\bcontract.to.hire\b", employment_raw + "\n" + description, re.I):
        employment = "contract_to_hire"
    elif re.search(r"\b(?:contract|contractor|temporary)\b", employment_raw) or re.search(r"\b(?:this is a|as an independent) (?:\d+.month )?contract\b", description, re.I):
        employment = "contract"
    elif re.search(r"\b(?:permanent|regular full.time|full.time employee)\b", employment_raw + "\n" + description, re.I):
        employment = "permanent"
    else:
        employment = "unknown"
    industry = plain(data.get("industry"))[:160]
    if not industry and re.search(r"\b(?:healthcare|health plans|clinical intelligence)\b", description, re.I):
        # Require a company description to distinguish the employer's industry from desired experience.
        about = re.split(r"(?im)^about (?!the |this |you)[^\n]+:?\s*$", description, maxsplit=1)
        if len(about) > 1 and re.search(r"\b(healthcare|clinical intelligence|health plans)\b", about[1][:650], re.I):
            industry = "Healthcare"
    sector = ("finance" if re.search(r"banking|financial services|fintech", industry, re.I) else
              "government" if re.search(r"government|public administration", industry, re.I) else
              "other" if industry else "unknown")
    maturity = "unknown"
    if re.search(r"\b(?:we are|we’re|we're) (?:an? )?(?:early.stage|seed.stage) startup\b", description, re.I):
        maturity = "startup"
    elif re.search(r"\b(?:we are|we’re|we're) an established (?:company|business|employer)\b", description, re.I):
        maturity = "established"
    bounds, conflicting = text_pay(description)
    structured = data.get("pay") or (None, None)
    if conflicting or data.get("conflicting_pay") or (any(bounds) and any(structured) and any(
        a is not None and b is not None and a != b for a, b in zip(bounds, structured)
    )):
        salary = (None, None)
        warnings.append("The posting contains conflicting salary ranges. Confirm the annual USD range.")
    else:
        salary = tuple(a if a is not None else b for a, b in zip(structured, bounds))
    details = details_from(description)
    hours = re.search(r"\b(?:full.time|part.time|fixed.term)\s+(?:role|position|employment)\b", description, re.I)
    details.employment_terms = plain(data.get("employment"))[:300] or (hours[0] if hours else "")
    application = data.get("application_url")
    if application:
        try:
            https_parts(application)
        except (RetrievalError, TypeError):
            application = None
    requisition = data.get("requisition")
    return JobInput(url=url, application_url=application, posting_location=(location or "; ".join(regions))[:500],
                    requisition_id=str(requisition)[:160] if type(requisition) in {str, int} else "",
                    title=plain(data.get("title"))[:160], company=plain(data.get("company"))[:160],
                    description=description, workplace=workplace, texas=texas, employment=employment,
                    industry=industry, sector=sector, employer_maturity=maturity,
                    salary_min=salary[0], salary_max=salary[1], posted_at=date_value(data.get("posted")),
                    verified_at=datetime.now(UTC) if description else None, details=details), warnings


class PostingExtractor:
    def __init__(self, transport=None):
        self.transport = transport or PublicFetch()

    def retrieve(self, url: str, *, discovery=False):
        https_parts(url)
        board = board_for(url)
        if board:
            try:
                response = self.transport.get(board.endpoint)
                raw = json.loads(response.text)
            except RetrievalError as error:
                if error.status in (404, 410):
                    raise RetrievalError("The job is expired or no longer listed on this board.", error.status) from error
                raise
            except ValueError as error:
                raise RetrievalError("The job board did not return valid posting data.") from error
            data = board_data(board, object_or_empty(raw))
            if expired(data.get("deadline")):
                raise RetrievalError("The posting’s application deadline has passed.", 410)
            if not data.get("company") or not data.get("description"):
                try:
                    fallback = page_data(self.transport.page(url).text, url, hosted=True)
                except RetrievalError:
                    pass
                else:
                    for key in ("company", "description", "industry", "posted"):
                        data[key] = data.get(key) or fallback.get(key)
            provider = f"{board.provider} public API"
        else:
            try:
                page = self.transport.page(url)
                url = page.url
                data = page_data(page.text, url, hosted=False)
            except RetrievalError as error:
                if error.status in (404, 410):
                    raise RetrievalError("The posting is unavailable or expired.", error.status) from error
                raise
            provider = data["provider"]
            if discovery and provider != "JobPosting JSON-LD":
                raise RetrievalError("This source needs manual review. Nova could not verify an individual posting.")
            canonical = data.get("canonical")
            if isinstance(canonical, str) and board_for(canonical):
                try:
                    https_parts(canonical)
                    original, warnings, original_provider = self.retrieve(canonical)
                except RetrievalError:
                    if discovery:
                        raise
                else:
                    if (original.title.casefold() == plain(data.get("title")).casefold()
                        and original.company and original.company.casefold() == plain(data.get("company")).casefold()):
                        indexed, indexed_warnings = normalize_job(url, data)
                        if indexed.salary_min is not None and original.salary_min is not None and (
                            indexed.salary_min, indexed.salary_max
                        ) != (original.salary_min, original.salary_max):
                            warnings.append("The index and employer report different salary ranges. The employer range is shown.")
                        if not discovery:
                            original = original.model_copy(update={"url": indexed.url, "application_url": original.url})
                        return original, [*warnings, *indexed_warnings], original_provider
        return *normalize_job(url, data), provider
