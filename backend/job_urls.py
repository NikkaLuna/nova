import re
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


TRACKING = {"gh_src", "lever-source", "source", "ref", "fbclid", "gclid"}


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
    params = [(key, value) for key, value in parse_qsl(parts.query, keep_blank_values=True)
              if not key.lower().startswith("utm_") and key.lower() not in TRACKING]
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path.rstrip("/") or "/",
                       urlencode(sorted(params)), ""))
