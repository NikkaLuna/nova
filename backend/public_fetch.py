import http.client
import ipaddress
import socket
import ssl
from dataclasses import dataclass
from time import monotonic
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser


USER_AGENT = "NovaCareerAssistant/1.0"
BODY_LIMIT = 5_000_000
TLS = ssl.create_default_context()


class RetrievalError(ValueError):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


@dataclass
class PublicResponse:
    url: str
    text: str


def https_parts(url):
    try:
        parts = urlsplit(url)
        valid = (parts.scheme == "https" and parts.hostname and parts.port in (None, 443)
                 and not parts.username and not parts.password and "\\" not in url
                 and not any(ord(char) < 33 for char in url))
    except ValueError:
        valid = False
    if not valid:
        raise RetrievalError("Use a public HTTPS job posting URL.")
    return parts


def public_address(host: str) -> str:
    try:
        results = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError as error:
        raise RetrievalError("The posting host could not be reached.") from error
    addresses = {result[4][0] for result in results}
    if not addresses or any(not ipaddress.ip_address(value).is_global
                            or ipaddress.ip_address(value).is_multicast for value in addresses):
        raise RetrievalError("Nova only retrieves postings from public network addresses.")
    return results[0][4][0]


class PinnedConnection(http.client.HTTPSConnection):
    def __init__(self, host: str, address: str, timeout: float):
        super().__init__(host, port=443, timeout=timeout, context=TLS)
        self.address = address

    def connect(self):
        # Use the checked address for the whole connection and validate TLS against the original host.
        sock = socket.create_connection((self.address, 443), self.timeout)
        try:
            self.sock = TLS.wrap_socket(sock, server_hostname=self.host)
        except BaseException:
            sock.close()
            raise


class PublicFetch:
    def get(self, url: str) -> PublicResponse:
        origin = https_parts(url).hostname
        deadline = monotonic() + 12
        for _ in range(4):
            parts = https_parts(url)
            if parts.hostname != origin:
                raise RetrievalError("The posting redirects to another site. Paste the final public URL instead.")
            address = public_address(parts.hostname)
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise RetrievalError("The posting took too long to respond.")
            conn = PinnedConnection(parts.hostname, address, min(remaining, 5))
            target = parts.path or "/"
            if parts.query:
                target += "?" + parts.query
            try:
                conn.request("GET", target, headers={"User-Agent": USER_AGENT,
                                                      "Accept": "application/json, text/html, text/plain",
                                                      "Accept-Encoding": "identity"})
                response = conn.getresponse()
                if response.status in (301, 302, 303, 307, 308):
                    location = response.getheader("Location")
                    if not location:
                        raise RetrievalError("The posting redirected without a destination.")
                    url = urljoin(url, location)
                    continue
                if response.status != 200:
                    raise RetrievalError("The site did not return a public posting.", response.status)
                mime = response.headers.get_content_type()
                if (mime not in {"text/html", "text/plain", "application/json", "application/ld+json"}
                    and not mime.endswith("+json")) or response.getheader("Content-Encoding", "identity") != "identity":
                    raise RetrievalError("The site returned an unsupported response format.")
                body = bytearray()
                while chunk := response.read1(65_536):
                    body.extend(chunk)
                    if len(body) > BODY_LIMIT or monotonic() > deadline:
                        raise RetrievalError("The posting response exceeded Nova’s retrieval limit.")
                return PublicResponse(url, body.decode(response.headers.get_content_charset() or "utf-8", errors="replace"))
            except (OSError, UnicodeError, LookupError, http.client.HTTPException) as error:
                raise RetrievalError("The public posting could not be retrieved.") from error
            finally:
                conn.close()
        raise RetrievalError("The posting redirected too many times.")

    def page(self, url: str) -> PublicResponse:
        parts = https_parts(url)
        try:
            robots = self.get(f"https://{parts.hostname}/robots.txt")
        except RetrievalError as error:
            if error.status != 404:
                raise RetrievalError("Nova could not confirm permission to retrieve this page.", error.status) from error
        else:
            if robots.text.lstrip().startswith("<"):
                raise RetrievalError("The site did not provide readable retrieval rules.")
            rules = RobotFileParser()
            rules.parse(robots.text.splitlines())
            if not rules.can_fetch(USER_AGENT, url):
                raise RetrievalError("The site disallows automated retrieval of this page.")
        return self.get(url)
