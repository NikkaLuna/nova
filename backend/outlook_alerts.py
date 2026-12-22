"""Deterministic job candidates from inline HTML or plain-text alert messages."""
import re
from datetime import UTC, datetime, time
from html.parser import HTMLParser
from ipaddress import ip_address
from urllib.parse import parse_qsl, urlencode, urlunsplit

from . import freshness
from .discovery import Finding
from .job_urls import TRACKING, board_for, posting_identity
from .outlook_graph import OutlookError
from .posting_extraction import normalize_job
from .public_fetch import RetrievalError, https_parts


KNOWN = {"indeed.com": "Indeed", "linkedin.com": "LinkedIn", "dice.com": "Dice",
         "glassdoor.com": "Glassdoor", "monster.com": "Monster", "wellfound.com": "Wellfound",
         "angel.co": "Wellfound"}
DIRECT_PATH = re.compile(r"/(?:jobs?|job-detail|job-listing|jobdetail|careers?|positions?|openings?|vacanc(?:y|ies))[/\-]", re.I)
GENERIC = re.compile(r"^(?:apply(?: now)?|view(?: this)?(?: job| details| posting)?|see(?: full)?(?: job| details)|"
                     r"learn more|read more|job details|open(?: job| posting)|https?://\S+)$", re.I)
NONJOB = re.compile(r"unsubscribe|privacy policy|manage (?:settings|preferences)|activate|confirm (?:your|email)|"
                   r"verify (?:your|email)|create an account|view all jobs|see all jobs|advertisement", re.I)
LABELED = re.compile(r"^(title|job title|company|employer|location|salary|compensation|posted(?: on)?|date posted|"
                     r"original posting date|description|summary|job id|requisition|employment(?: type)?|workplace)\s*:\s*(.+)$", re.I)
LINK = re.compile(r"https://[^\s<>\]\"']+")
BLOCKS = {"p", "div", "tr", "td", "section", "article", "li", "ul", "ol", "blockquote", "table", "br", "hr",
          "h1", "h2", "h3", "h4", "h5", "pre"}


class AlertHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lines = []
        self.text = []
        self.href = ""
        self.skip = 0

    def line(self):
        text = " ".join("".join(self.text).split())
        if text or self.href:
            self.lines.append((text, self.href))
        self.text.clear()

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head"):
            self.skip += 1
        if self.skip:
            return
        if tag in BLOCKS and not self.href:
            self.line()
        if tag == "a":
            self.line()
            self.href = dict(attrs).get("href") or ""

    def handle_data(self, data):
        if not self.skip:
            self.text.append(data)

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head"):
            self.skip = max(0, self.skip - 1)
        if self.skip:
            return
        if tag == "a":
            self.line()
            self.href = ""
        elif tag in BLOCKS and not self.href:
            self.line()


def source_name(host):
    return next((name for domain, name in KNOWN.items() if host == domain or host.endswith("." + domain)), None)


def posting_link(raw):
    """Accept specific HTTPS job links; unwrap known wrappers without fetching them."""
    if not raw or len(raw) > 4500:
        return None
    raw = raw.rstrip(".,;)>")
    for _ in range(3):
        try:
            parts = https_parts(raw)
        except RetrievalError:
            return None
        host = parts.hostname
        if "." not in host or host.endswith((".local", ".internal", ".localhost", ".onion")):
            return None
        try:
            literal = ip_address(host)
        except ValueError:
            literal = None
        if literal is not None:
            return None
        pairs = parse_qsl(parts.query, keep_blank_values=True)
        known_wrapper = host.endswith(".safelinks.protection.outlook.com") or source_name(host)
        wrapped = next((value for key, value in pairs if key.casefold() in {"url", "target", "redirect", "redirecturl", "u"}
                        and value.startswith("https://")), None)
        if known_wrapper and wrapped:
            raw = wrapped
            continue
        board = board_for(raw)
        source = source_name(host)
        if source == "LinkedIn" and (match := re.fullmatch(r"/(?:comm/)?jobs/view/(?:[^/]+-)?(\d+)/?", parts.path)):
            return f"https://www.linkedin.com/jobs/view/{match[1]}", f"linkedin:{match[1]}", source
        if source == "Indeed":
            key = next((value.lower() for name, value in pairs if name.casefold() in {"jk", "vjk"}
                        and re.fullmatch(r"[a-fA-F0-9]{8,64}", value)), None)
            if key:
                return f"https://www.indeed.com/viewjob?jk={key}", f"indeed:{key}", source
        identity = posting_identity(raw)
        if not identity:
            return None
        strong = bool(board) or identity.startswith(("indeed:", "linkedin:"))
        known_id = source and any(key.casefold() in {"joblistingid", "jobid", "jid", "job_id"} for key, _ in pairs)
        if not strong and not known_id and parts.path.rstrip("/").rsplit("/", 1)[-1].casefold() in {
                "search", "apply", "view", "jobs", "careers", "openings"}:
            return None
        if not strong and not DIRECT_PATH.search(parts.path):
            if not known_id:
                return None
        if NONJOB.search(parts.path):
            return None
        keep = [(key, value) for key, value in pairs if not key.lower().startswith("utm_")
                and key.lower() not in TRACKING | {"token", "email", "auth", "redirect", "redirecturl"}]
        clean = urlunsplit(("https", host, parts.path, urlencode(keep), ""))
        return clean, identity, (source or (board.provider if board else "Employer career alert"))
    return None


def lines_for(message):
    body = message.get("body")
    if not isinstance(body, dict) or not isinstance(body.get("content"), str):
        raise OutlookError("An inbox message had no readable body. The mailbox checkpoint was kept for retry.")
    content = body["content"]
    if len(content) > 500_000:
        raise OutlookError("An inbox message exceeded the local parsing limit. The checkpoint was kept for retry.")
    if str(body.get("contentType", "")).casefold() == "html":
        parser = AlertHTML()
        parser.feed(content)
        parser.close()
        parser.line()
        return parser.lines
    return [(line.strip().lstrip("> ").strip(), "") for line in content.splitlines() if line.strip()]


def calendar_date(raw):
    if not raw:
        return None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        return freshness.day(raw)
    for pattern in ("%B %d, %Y", "%b %d, %Y", "%d %B %Y", "%d %b %Y"):
        try:
            return datetime.strptime(raw, pattern).date()
        except ValueError:
            continue
    return None


def publication(raw, now):
    if not raw:
        return freshness.Evidence(notes=["The alert did not supply a verified original posting date."])
    when = freshness.instant(raw)
    if when is not None and when <= now:
        return freshness.Evidence(when, when, ["Original posting timestamp explicitly stated in the alert."])
    day = calendar_date(raw)
    if day and day <= now.date():
        return freshness.Evidence(
            datetime.combine(day, time.min, freshness.EARLIEST_ZONE).astimezone(UTC),
            datetime.combine(day, time(23, 59, 59), freshness.LATEST_ZONE).astimezone(UTC),
            ["Original posting date explicitly stated in the alert; timezone unknown."],
        )
    return freshness.Evidence(notes=["The alert's posting date could not be verified."])


def parse_alert(message, now):
    lines = lines_for(message)
    anchors = []
    for i, (label, href) in enumerate(lines):
        if NONJOB.search(label):
            continue
        # Forwarders frequently flatten links to their own line.
        urls = [href] if href else LINK.findall(label)
        for raw in urls:
            link = posting_link(raw)
            if link:
                anchors.append((i, label if href else LINK.sub("", label).strip(" -:<>"), link))
    if not anchors:
        return []
    subject = str(message.get("subject") or "")[:250]
    if NONJOB.search(subject) and not re.search(r"\b(?:jobs?|roles?|posting|opening)\b", subject, re.I):
        return []

    findings = []
    first_anchors = []
    seen = set()
    for item in anchors:
        identity = item[2][1]
        if identity not in seen:
            first_anchors.append(item)
            seen.add(identity)
    for n, (i, label, (url, identity, source)) in enumerate(first_anchors):
        upper = first_anchors[n + 1][0] if n + 1 < len(first_anchors) else len(lines)
        lower = first_anchors[n - 1][0] + 1 if n else 0
        after = [text for text, href in lines[i + 1:min(upper, i + 11)] if text and not href and not LINK.search(text)]
        prior = [text for text, href in lines[max(lower, i - 5):i] if text and not href and not LINK.search(text)]
        fields = {}
        for entry in [*after, *(prior if not n or not label or GENERIC.fullmatch(label) else [])]:
            if match := LABELED.fullmatch(entry):
                fields.setdefault(match[1].casefold(), match[2])
        title = fields.get("job title") or fields.get("title") or label
        if not title or GENERIC.fullmatch(title):
            title = next((value for value in reversed(prior) if len(value) <= 130 and not LABELED.fullmatch(value)
                          and not GENERIC.fullmatch(value) and not NONJOB.search(value)
                          and re.search(r"\b(?:engineer|developer|analyst|designer|architect|manager|specialist|lead|director)\b",
                                        value, re.I)), "")
        if not title or len(title) > 160 or NONJOB.search(title):
            continue
        company = fields.get("company") or fields.get("employer") or ""
        if not company and (at := re.fullmatch(r"(.+) at (.{2,100})", title, re.I)):
            title, company = at.groups()
        location = fields.get("location") or next((entry for entry in after[:3]
                   if re.fullmatch(r"(?:Remote(?:\s*[-–·].*)?|[^,]{2,30},\s*[A-Z]{2})(?:\s*\(Remote\))?", entry)), "")
        if not company:
            company_location = next((entry for entry in after[:3] if re.fullmatch(
                r"[^·•]{2,90}\s*[·•]\s*(?:Remote(?:[ -].*)?|[^,]{2,30},\s*[A-Z]{2})", entry)), "")
            if company_location:
                named, place = (part.strip() for part in re.split(r"[·•]", company_location, maxsplit=1))
                company, location = named, location or place
        # On generic-link formats, only labeled fields are pulled from preceding lines.
        desc = fields.get("description") or fields.get("summary") or "\n".join(
            entry for entry in after if not LABELED.fullmatch(entry) and not NONJOB.search(entry)
            and not GENERIC.fullmatch(entry) and not re.match(r"^(?:from|sent|to|subject):", entry, re.I)
        )
        salary = fields.get("salary") or fields.get("compensation")
        if salary:
            desc = f"{desc}\nSalary: {salary}".strip()
        posted = fields.get("original posting date")
        if not posted and not re.search(r"\b(?:reposted|relisted|updated)\b", "\n".join(after), re.I):
            posted = fields.get("date posted") or fields.get("posted on") or fields.get("posted")
        evidence = publication(posted, now)
        date_only = calendar_date(posted)
        try:
            draft, warnings = normalize_job(url, {"title": title, "company": company, "description": desc[:3500],
                "location": location, "application_url": url, "requisition": fields.get("requisition") or fields.get("job id"),
                "posted": (date_only.isoformat() if date_only else posted) if evidence.earliest else None,
                "employment": fields.get("employment type") or fields.get("employment"),
                "workplace": fields.get("workplace")})
        except ValueError:
            continue
        # An email excerpt is not employer-site verification.
        draft = draft.model_copy(update={"verified_at": None})
        findings.append((identity, Finding(url, f"Outlook · {source}", "verified", draft,
                          ("Extracted from a job alert; confirm terms with the employer.", *warnings), evidence)))
        if len(findings) > 100:
            raise OutlookError("An alert exceeded the local listing limit. The mailbox checkpoint was kept for retry.")
    return findings
