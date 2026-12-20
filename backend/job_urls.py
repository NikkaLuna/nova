import re
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


TRACKING = {"gh_src", "lever-source", "source", "ref", "fbclid", "gclid", "trk", "trackingid", "refid", "li_fat_id"}


@dataclass(frozen=True)
class Board:
    provider: str
    board: str
    posting: str
    region: str = ""

    @property
    def endpoint(self) -> str:
        if self.provider == "Greenhouse":
            return f"https://boards-api.greenhouse.io/v1/boards/{self.board}/jobs/{self.posting}?content=true"
        if self.provider == "Lever":
            zone = ".eu" if self.region else ""
            return f"https://api{zone}.lever.co/v0/postings/{self.board}/{self.posting}?mode=json"
        return f"https://api.ashbyhq.com/posting-api/job-board/{self.board}?includeCompensation=true"


def board_for(url: str) -> Board | None:
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError:
        return None
    path = parts.path.rstrip("/")
    if host in {"job-boards.greenhouse.io", "boards.greenhouse.io", "boards-api.greenhouse.io"}:
        match = re.fullmatch(r"/(?:v1/boards/)?([\w-]+)/jobs/(\d+)", path, re.ASCII)
        if match:
            return Board("Greenhouse", *match.groups())
    match = re.fullmatch(r"/([\w.-]+)/([\da-fA-F-]{36})(?:/apply)?", path, re.ASCII)
    if not match:
        return None
    if host in {"jobs.lever.co", "jobs.eu.lever.co"}:
        return Board("Lever", *match.groups(), region="eu" if host == "jobs.eu.lever.co" else "")
    if host == "jobs.ashbyhq.com":
        return Board("Ashby", *match.groups())
    return None


def url_identity(url: str) -> str:
    board = board_for(url)
    if board:
        return f"{board.provider}:{board.region}:{board.board.casefold()}:{board.posting.casefold()}"
    parts = urlsplit(url)
    host = parts.hostname or ""
    path = parts.path.rstrip("/") or "/"
    query = parse_qsl(parts.query, keep_blank_values=True)
    if host == "linkedin.com" or host.endswith(".linkedin.com"):
        match = re.fullmatch(r"/jobs/view/(?:[^/]+-)?(\d+)", path)
        if match:
            return f"linkedin:{match[1]}"
    if host == "indeed.com" or host.endswith(".indeed.com"):
        for key, value in query:
            if key in {"jk", "vjk"} and re.fullmatch(r"[0-9a-fA-F]{8,64}", value):
                return f"indeed:{value.lower()}"
    params = [(key, value) for key, value in query
              if not key.lower().startswith("utm_") and key.lower() not in TRACKING]
    scheme = "https" if parts.scheme in {"http", "https"} and parts.port in {None, 80, 443} else parts.scheme
    authority = host if parts.port in {None, 80, 443} else parts.netloc.lower()
    return urlunsplit((scheme, authority, path, urlencode(sorted(params)), parts.fragment if parts.fragment.startswith(("/", "!/")) else ""))


def posting_identity(url: str) -> str | None:
    """Recognize a specific link. Generic search and career pages are never job keys."""
    try:
        identity = url_identity(url)
        parts = urlsplit(identity)
    except ValueError:
        return None
    if parts.scheme not in {"https", "http"}:
        return identity if board_for(url) or parts.scheme in {"linkedin", "indeed"} else None
    path = parts.path.rstrip("/").casefold()
    if not parts.query and not parts.fragment and (not path or path.rsplit("/", 1)[-1] in {
        "careers", "career", "jobs", "job", "search", "view", "apply", "openings", "opportunities", "index.html"
    }):
        return None
    return identity
