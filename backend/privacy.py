"""Phase 6 privacy check: look for secrets and private files where they must never be.

Scans the files Git tracks, Nova's runner log, and every backup (manifests and database copies). Reports the file and
the kind of problem, never the secret itself. Read-only. Run: python -m backend.privacy
"""
import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

PATTERNS = {
    "OpenAI-style API key": re.compile(rb"sk-(?:proj-)?[A-Za-z0-9_-]{20,}"),
    "bearer token": re.compile(rb"Bearer\s+[A-Za-z0-9._~+/-]{24,}"),
    "private key": re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
}
SECRET_VARIABLES = ("OPENAI_API_KEY", "THEIRSTACK_API_KEY")
PRIVATE_SUFFIXES = (".sqlite", ".sqlite3", ".db", ".docx", ".dotx", ".pdf", ".log", ".env")
MAX_BYTES = 200 * 1024 * 1024


def secret_values() -> dict[str, bytes]:
    return {name: os.environ[name].encode() for name in SECRET_VARIABLES if len(os.environ.get(name, "")) >= 8}


def scan_file(path: Path, values: dict[str, bytes]) -> list[str]:
    try:
        if path.stat().st_size > MAX_BYTES:
            return []
        data = path.read_bytes()
    except OSError:
        return []
    found = [f"the value of {name}" for name, value in values.items() if value in data]
    found += [label for label, pattern in PATTERNS.items() if pattern.search(data)]
    return found


def tracked_files(repo: Path) -> list[Path]:
    try:
        output = subprocess.run(["git", "ls-files", "-z"], cwd=repo, capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return []
    return [repo / name for name in output.decode("utf-8", "replace").split("\0") if name]


def scan(repo: Path, data_dir: Path) -> dict:
    values = secret_values()
    findings = []
    repo_files = tracked_files(repo)
    for path in repo_files:
        relative = path.relative_to(repo).as_posix()
        if path.suffix.lower() in PRIVATE_SUFFIXES or "Master-Inventory" in path.name:
            findings.append({"where": f"repository: {relative}", "problem": "a private file type is tracked by Git"})
        # Test fixtures may contain fake keys on purpose; real values are still caught everywhere.
        problems = scan_file(path, values) if not relative.startswith("tests/") else \
            [problem for problem in scan_file(path, values) if problem.startswith("the value of")]
        findings += [{"where": f"repository: {relative}", "problem": problem} for problem in problems]
    data_files = [data_dir / "nova-runner.log", *sorted((data_dir / "backups").glob("nova-backup-*/*"))]
    for path in data_files:
        if path.is_file():
            findings += [{"where": str(path), "problem": problem} for problem in scan_file(path, values)]
    return {"repository_files": len(repo_files), "data_files": sum(path.is_file() for path in data_files),
            "checked_variables": sorted(values), "findings": findings}


def main(argv=None) -> int:
    from .store import default_db
    parser = argparse.ArgumentParser(prog="python -m backend.privacy", description="Nova privacy check (read-only)")
    parser.add_argument("--repo", default=str(Path(__file__).resolve().parents[1]))
    args = parser.parse_args(argv)
    result = scan(Path(args.repo), default_db().parent)
    print(f"Privacy check: {result['repository_files']} repository files and {result['data_files']} log and backup "
          f"files scanned. Keys compared: {', '.join(result['checked_variables']) or 'none set in this window'}.")
    for item in result["findings"]:
        print(f"PROBLEM {item['where']}: {item['problem']}")
    print("No secrets or private files found." if not result["findings"] else
          f"{len(result['findings'])} problem(s). Nothing was changed; remove or rotate what is listed.")
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
