"""Check the repo for secrets, then zip it for the Canvas submission.

The zip is built with `git archive` from the last commit, so it holds exactly the tracked files: code, SQL,
notebooks, slides, report and app. Data and `.env` are never tracked, so they are never in it.

    python scripts/make_submission_zip.py               # check, then write dist/who_sponsors_h1b_<commit>.zip
    python scripts/make_submission_zip.py --check-only  # only the secrets check (CI runs this)

The check fails (exit 1) on:
  - tracked key or credential files (.env, *.p8, *.pem, secrets/, service-account JSON, ...)
  - private keys, cloud or GitHub tokens, or connection strings with a password, in any tracked text file
    (slides and Office files are unzipped and their XML is searched too)
  - any value of a secret-looking variable in your local .env (account, password, token, host) appearing
    in a tracked file; values are never printed
  - tracked files over 10 MB (data does not belong in the repo or the zip)
"""
from __future__ import annotations

import argparse
import fnmatch
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAX_BYTES = 10 * 1024 * 1024

FORBIDDEN_PATHS = [
    ".env", "*/.env", "*.p8", "*.pem", "*.key", "*.pfx", "*.p12", "secrets/*", "*/secrets/*",
    "*service_account*.json", "*service-account*.json", "credentials*.json", ".claude/settings.local.json",
]
PATTERNS = {
    "private key": r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |ENCRYPTED )?PRIVATE KEY-----",
    "service-account JSON": r'"type"\s*:\s*"service_account"',
    "AWS access key": r"\bAKIA[0-9A-Z]{16}\b",
    "Google API key": r"\bAIza[0-9A-Za-z_\-]{35}\b",
    "GitHub token": r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{40,})\b",
    "Slack token": r"\bxox[abprs]-[A-Za-z0-9-]{10,}",
    "Anthropic or OpenAI key": r"\bsk-(?:ant-)?[A-Za-z0-9_\-]{32,}",
    "connection string with a password": r"\b(?:mysql|mysql\+pymysql|postgres(?:ql)?|snowflake|mongodb(?:\+srv)?)://[^\s:/@]+:[^\s@]+@",
}
# Variables in .env whose values must never appear in the repo. USER is only a warning: service user names are
# documented in the setup SQL on purpose.
SECRET_VARS = re.compile(r"ACCOUNT|PASSWORD|SECRET|TOKEN|HOST|DSN|CONNECTION", re.I)
WARN_VARS = re.compile(r"USER", re.I)
OFFICE = (".pptx", ".docx", ".xlsx")


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout


def tracked_files() -> list[str]:
    return [p for p in git("ls-files", "-z").split("\0") if p]


def texts(path: Path):
    """Yield (label, text) for a file; Office files yield each XML part."""
    if path.suffix.lower() in OFFICE:
        with zipfile.ZipFile(path) as z:
            for name in z.namelist():
                if name.endswith((".xml", ".rels")):
                    yield f"{path.name}:{name}", z.read(name).decode("utf-8", "ignore")
        return
    data = path.read_bytes()
    if b"\0" in data[:8192]:
        return  # binary (images, PDF)
    yield str(path.relative_to(ROOT)), data.decode("utf-8", "ignore")


def local_env_values() -> tuple[dict[str, str], dict[str, str]]:
    env = ROOT / ".env"
    secrets, warns = {}, {}
    if not env.exists():
        return secrets, warns
    for line in env.read_text().splitlines():
        if "=" not in line or line.lstrip().startswith("#"):
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.split("#", 1)[0].strip().strip("'\"")
        if len(value) < 6 or key.endswith(("_FILE", "_PATH")):
            continue
        if SECRET_VARS.search(key):
            secrets[key] = value
        elif WARN_VARS.search(key):
            warns[key] = value
    return secrets, warns


def check() -> bool:
    files = tracked_files()
    errors, warnings = [], []
    for f in files:
        if any(fnmatch.fnmatch(f, pat) for pat in FORBIDDEN_PATHS):
            errors.append(f"tracked credential file: {f}")
        size = (ROOT / f).stat().st_size if (ROOT / f).exists() else 0
        if size > MAX_BYTES:
            errors.append(f"tracked file over 10 MB ({size / 1e6:.1f} MB): {f}")

    secrets, warns = local_env_values()
    compiled = {name: re.compile(rx) for name, rx in PATTERNS.items()}
    for f in files:
        path = ROOT / f
        if not path.is_file():
            continue
        for label, text in texts(path):
            for name, rx in compiled.items():
                if rx.search(text):
                    errors.append(f"{name} in {label}")
            for key, value in secrets.items():
                if value in text:
                    errors.append(f"the value of {key} from .env appears in {label}")
            for key, value in warns.items():
                if value in text:
                    warnings.append(f"the value of {key} from .env appears in {label} (fine if it is a documented service user)")

    for w in warnings:
        print(f"WARN  {w}")
    for e in errors:
        print(f"FAIL  {e}")
    env_note = f"{len(secrets)} secret values from .env" if (ROOT / ".env").exists() else "no local .env"
    print(f"Secrets check: {len(files)} tracked files, {len(PATTERNS)} patterns, {env_note}: "
          f"{'FAILED' if errors else 'passed'} ({len(errors)} problems, {len(warnings)} warnings)")
    return not errors


def make_zip() -> Path:
    dirty = git("status", "--porcelain", "--untracked-files=no").strip()
    if dirty:
        print("WARN  uncommitted changes are NOT in the zip (it is built from the last commit):")
        print("      " + dirty.replace("\n", "\n      "))
    commit = git("rev-parse", "--short", "HEAD").strip()
    out = ROOT / "dist" / f"who_sponsors_h1b_{commit}.zip"
    out.parent.mkdir(exist_ok=True)
    git("archive", "--format=zip", "--prefix=who-sponsors-h1b/", "-o", str(out), "HEAD")
    with zipfile.ZipFile(out) as z:
        names = [n for n in z.namelist() if not n.endswith("/")]
    print(f"Wrote {out.relative_to(ROOT)}: {len(names)} files, {out.stat().st_size / 1e6:.1f} MB, commit {commit}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check-only", action="store_true", help="run the secrets check and exit")
    args = ap.parse_args()
    if not check():
        return 1
    if not args.check_only:
        make_zip()
    return 0


if __name__ == "__main__":
    sys.exit(main())
