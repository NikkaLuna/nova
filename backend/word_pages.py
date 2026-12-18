"""Page checks. Microsoft Word is the only renderer Nova trusts for a page count."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, Field


SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "Measure-WordDocument.ps1"


class RendererUnavailable(RuntimeError):
    pass


class Measurement(BaseModel):
    pages: int
    paragraph_pages: list[int]
    fill: float | None
    renderer: str
    paragraph_end_pages: list[int] = Field(default_factory=list)
    bottom_whitespace_pt: float | None = None
    first_page_whitespace_pt: float | None = None
    remaining_body_pt: float | None = None


class Renderer(Protocol):
    name: str

    def available(self) -> bool: ...

    def measure(self, data: bytes) -> Measurement: ...


def word_installed() -> bool:
    if sys.platform != "win32":
        return False
    import winreg
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"Word.Application\CurVer"))
        return True
    except OSError:
        return False


class WordRenderer:
    name = "Microsoft Word"

    def available(self) -> bool:
        return os.getenv("NOVA_WORD_CHECK", "1") != "0" and SCRIPT.is_file() and word_installed()

    def measure(self, data: bytes) -> Measurement:
        if not self.available():
            raise RendererUnavailable("Microsoft Word is not available for page checks on this computer.")
        folder = Path(tempfile.mkdtemp(prefix="nova-pages-"))
        try:
            path = folder / "check.docx"
            path.write_bytes(data)
            try:
                result = subprocess.run(
                    ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                     "-File", str(SCRIPT), "-Path", str(path)],
                    capture_output=True, text=True, timeout=180, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except (OSError, subprocess.TimeoutExpired) as error:
                raise RendererUnavailable("Microsoft Word did not finish the page check.") from error
            if result.returncode != 0:
                raise RendererUnavailable("Microsoft Word could not open the document for a page check.")
            try:
                raw = json.loads(result.stdout.strip().splitlines()[-1])
            except (ValueError, IndexError) as error:
                raise RendererUnavailable("Microsoft Word returned an unreadable page check.") from error
            usable = raw["page_height"] - raw["top_margin"] - raw["bottom_margin"]
            def whitespace_at(key):
                text_bottom = raw.get(key)
                return (round(raw["page_height"] - text_bottom, 1) if text_bottom is not None
                        and raw["top_margin"] <= text_bottom <= raw["page_height"] else None)

            whitespace = whitespace_at("last_text_bottom")
            remaining = whitespace - raw["bottom_margin"] if whitespace is not None else None
            fill = 1 - remaining / usable if remaining is not None and usable > 0 else None
            return Measurement(pages=raw["pages"], paragraph_pages=raw["paragraph_pages"],
                               paragraph_end_pages=raw.get("paragraph_end_pages", []),
                               fill=None if fill is None else round(max(0.0, min(1.0, fill)), 3), renderer=self.name,
                               bottom_whitespace_pt=whitespace,
                               first_page_whitespace_pt=whitespace_at("first_text_bottom"),
                               remaining_body_pt=round(remaining, 1) if remaining is not None else None)
        finally:
            shutil.rmtree(folder, ignore_errors=True)
