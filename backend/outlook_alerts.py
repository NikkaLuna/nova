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
# Alert headings, management links and card badges are never job titles, companies or descriptions.
HEADING = re.compile(r"this email was (?:intended|sent) for|you are receiving|^©|copyright|all rights reserved|job alert|your (?:latest )?job matches|jobs? (?:you may be interested|for you)|recommended (?:jobs|for you)|"
                     r"new jobs? (?:for|match)|jobs? match(?:ing)? your|has been created|(?:see|view) all jobs", re.I)
NAV_LABEL = re.compile(r"^(?:manage|edit|delete|pause|stop|turn off|update)\b|unsubscribe|^job alerts?$|^help$|learn why", re.I)
NAV_PATH = re.compile(r"/(?:alerts?|job-?alerts?|search(?:-results)?|saved-?searche?s?|settings|preferences|unsubscribe|"
                      r"notifications?|feed|help|login|signin|sign-in|signup|register|account|profile|in|mynetwork|"
                      r"messaging|premium)(?:/|$)", re.I)
BADGE = re.compile(r"^(?:actively recruiting|easy apply|promoted|be an early applicant|top applicant|new|viewed|"
                   r"\d+\+? (?:school )?alumni(?: work here)?|\d+\+? connections?(?: work here)?|\d+\+? applicants?|"
                   r"(?:reposted|posted) .*\bago|\d+ (?:minutes?|hours?|days?|weeks?|months?) ago|apply with .*|"
                   r"(?:fast growing|in your network|responsive employer).*|[·•|\s]+)$", re.I)
SALARY = re.compile(r"\$\s?\d[\d,.]*\s*[kK]?(?:\s*/\s*(?:yr|year|hr|hour))?"
                    r"(?:\s*[-–]\s*\$\s?\d[\d,.]*\s*[kK]?(?:\s*/\s*(?:yr|year|hr|hour))?)?")
SEPARATOR = re.compile(r"^[-=_*·•\s]{3,}$")
# Session, sign-in and personal tracking parameters are removed from every stored link.
PRIVATE = {"token", "email", "auth", "redirect", "redirecturl", "midtoken", "midsig", "otptoken", "trkemail", "lipi",
           "eid", "savedsearchauthtoken", "alertaction", "savedsearchid"}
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
        if source == "LinkedIn":
            match = re.fullmatch(r"/(?:comm/)?jobs/view/(?:[^/]+-)?(\d+)/?", parts.path)
            job = match[1] if match else next((value for key, value in pairs if key.casefold() == "currentjobid"
                                               and re.fullmatch(r"\d{5,20}", value)), None)
            # Only a specific job ID identifies a LinkedIn posting. Search, alert and profile links never do.
            return (f"https://www.linkedin.com/jobs/view/{job}", f"linkedin:{job}", source) if job else None
        if source == "Indeed":
            key = next((value.lower() for name, value in pairs if name.casefold() in {"jk", "vjk"}
                        and re.fullmatch(r"[a-fA-F0-9]{8,64}", value)), None)
            return (f"https://www.indeed.com/viewjob?jk={key}", f"indeed:{key}", source) if key else None
        identity = posting_identity(raw)
        if not identity:
            return None
        strong = bool(board)
        if not strong and NAV_PATH.search(parts.path):
            return None
        known_id = source and any(key.casefold() in {"joblistingid", "jobid", "jid", "job_id", "jl"} for key, _ in pairs)
        if not strong and not known_id and parts.path.rstrip("/").rsplit("/", 1)[-1].casefold() in {
                "search", "apply", "view", "jobs", "careers", "openings"}:
            return None
        if not strong and not DIRECT_PATH.search(parts.path):
            if not known_id:
                return None
        if NONJOB.search(parts.path):
            return None
        keep = [(key, value) for key, value in pairs if not key.lower().startswith("utm_")
                and key.lower() not in TRACKING | PRIVATE]
        clean = urlunsplit(("https", host, parts.path, urlencode(keep), ""))
        # Identify the cleaned link, so per-email session parameters never split one posting or get stored.
        identity = posting_identity(clean)
        if not identity:
            return None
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


def chrome(text):
    """Alert headings, navigation, badges and forwarding headers, which never describe a listing."""
    return bool(NONJOB.search(text) or HEADING.search(text) or NAV_LABEL.search(text) or BADGE.fullmatch(text)
                or GENERIC.fullmatch(text) or SEPARATOR.fullmatch(text)
                or re.match(r"^(?:from|sent|to|cc|subject|date):", text, re.I))


def parse_alert(message, now, stats=None):
    """Return (identity, Finding) pairs. `stats["links_ignored"]` counts distinct non-listing links in alerts."""
    lines = lines_for(message)
    anchors = []
    ignored = set()
    for i, (label, href) in enumerate(lines):
        # Forwarders frequently flatten links to their own line.
        urls = [href] if href else LINK.findall(label)
        text = label if href else LINK.sub("", label).strip(" -:<>")
        for raw in urls:
            link = None if NONJOB.search(label) or NAV_LABEL.search(text) else posting_link(raw)
            if link:
                anchors.append((i, text, link))
            elif raw.startswith("https://") or raw.startswith("http://"):
                ignored.add(raw)
    if not anchors:
        return []
    subject = str(message.get("subject") or "")[:250]
    if NONJOB.search(subject) and not re.search(r"\b(?:jobs?|roles?|posting|opening)\b", subject, re.I):
        return []

    # Alert cards often repeat one posting link on a logo, the title and a button. Group them by posting.
    groups = {}
    for item in anchors:
        groups.setdefault(item[2][1], []).append(item)
    ordered = sorted(groups.values(), key=lambda group: group[0][0])
    findings = []
    for n, group in enumerate(ordered):
        first = group[0][0]
        named = next((item for item in group if item[1] and not GENERIC.fullmatch(item[1]) and not chrome(item[1])), None)
        i, label = (named[0], named[1]) if named else (first, "")
        url, identity, source = group[0][2]
        upper = ordered[n + 1][0][0] if n + 1 < len(ordered) else len(lines)
        lower = ordered[n - 1][-1][0] + 1 if n else 0
        # A card ends at the next unrelated link, such as "See all jobs" before the footer.
        own = {index for index, *_ in group}
        after = []
        for index in range(i + 1, min(upper, i + 11)):
            text, href = lines[index]
            if (href or LINK.search(text)) and index not in own:
                break
            if text and not href:
                after.append(text)
        prior = [text for text, href in lines[max(lower, first - 5):first] if text and not href and not LINK.search(text)]
        fields = {}
        for entry in [*after, *(prior if not n or not label else [])]:
            if match := LABELED.fullmatch(entry):
                fields.setdefault(match[1].casefold(), match[2])
        title = fields.get("job title") or fields.get("title") or label
        above = not label and not (fields.get("job title") or fields.get("title"))
        if above:
            # Card text above a generic link: the title is the nearest role-like line, never a heading.
            title = next((value for value in reversed(prior) if len(value) <= 130 and not LABELED.fullmatch(value)
                          and not chrome(value)
                          and re.search(r"\b(?:engineer|developer|analyst|designer|architect|manager|specialist|lead|"
                                        r"director|scientist|programmer)\b", value, re.I)), "")
        if not title or len(title) > 160 or chrome(title):
            ignored.add(url)
            continue
        company = fields.get("company") or fields.get("employer") or ""
        location = fields.get("location") or ""
        salary = fields.get("salary") or fields.get("compensation")
        used = set()
        if not company and (at := re.fullmatch(r"(.+) at (.{2,100})", title, re.I)):
            title, company = at.groups()
        if above and not company:
            # Lines that follow the title in the same card hold the company, then the location.
            rest = [value for value in prior[prior.index(title) + 1:] if not LABELED.fullmatch(value) and not chrome(value)]
            company = rest[0] if rest else ""
            location = location or (rest[1] if len(rest) > 1 else "")
        # Lines after a generic link may belong to the next card, so only named links use them.
        card = [] if above else after
        if not company:
            for entry in card[:3]:
                match = re.fullmatch(r"([^·•]{2,100}?)\s*[·•]\s*(.{2,200})", entry)
                if match and not LABELED.fullmatch(entry) and not chrome(entry):
                    company = match[1].strip()
                    for part in (piece.strip() for piece in re.split(r"[·•]", match[2])):
                        if SALARY.fullmatch(part):
                            salary = salary or part
                        elif part and not location:
                            location = part
                    used.add(entry)
                    break
        if not location:
            location = next((entry for entry in card[:3] if entry not in used and re.fullmatch(
                r"(?:Remote(?:\s*[-–·].*)?|[^,]{2,30},\s*[A-Z]{2})(?:\s*\(Remote\))?", entry)), "")
            used.add(location)
        if not salary:
            salary = next((entry for entry in card[:4] if SALARY.fullmatch(entry)), None)
            used.add(salary)
        desc = fields.get("description") or fields.get("summary") or "\n".join(
            entry for entry in card if entry not in used and not LABELED.fullmatch(entry) and not chrome(entry))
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
    if stats is not None and findings:
        stats["links_ignored"] = stats.get("links_ignored", 0) + len(ignored)
    return findings
