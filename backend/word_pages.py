"""Page checks. Microsoft Word is the only renderer Nova trusts for a page count."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel


SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "Measure-WordDocument.ps1"


class RendererUnavailable(RuntimeError):
    pass


class Measurement(BaseModel):
    pages: int
    paragraph_pages: list[int]
    fill: float | None
    renderer: str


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
            fill = (raw["last_top"] - raw["top_margin"]) / usable if usable > 0 else None
            pages = raw["paragraph_pages"]
            return Measurement(pages=raw["pages"], paragraph_pages=pages if isinstance(pages, list) else [pages],
                               fill=None if fill is None else round(max(0.0, min(1.0, fill)), 3), renderer=self.name)
        finally:
            shutil.rmtree(folder, ignore_errors=True)
