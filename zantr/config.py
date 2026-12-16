"""Settings. Everything comes from environment variables or a .env file next to pyproject.toml."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

AI_PROVIDERS = ("off", "anthropic", "claude-cli", "fixture")


_FROM_FILE: set[str] = set()                        # variables this process took from .env
REAL_ONLY = ("ZANTR_AI_PROVIDER", "ZANTR_PORT")     # what .env says about these is meant for the real archive


def _load_dotenv(path: Path) -> None:
    """Minimal .env reader. Real environment variables win over the file."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip().removeprefix("export ").strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key not in os.environ:
            os.environ[key] = value
            _FROM_FILE.add(key)


@dataclass(frozen=True)
class Settings:
    workspace: str                     # 'archive' for the real one; any other name is an isolated test workspace
    archive_dir: Path
    data_dir: Path
    ai_provider: str
    ai_model: str
    ai_effort: str
    ai_workers: int
    ai_reading: str                    # compact: many letters per request; thorough: one letter at a time, in three passes
    ai_reading_effort: str
    ocr_language: str
    ocr_workers: int
    host: str
    port: int
    password: str | None = field(repr=False)
    web_dist: Path = ROOT / "web" / "dist"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "zantr.db"

    @property
    def asset_dir(self) -> Path:
        return self.data_dir / "assets"

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache"

    @property
    def is_synthetic(self) -> bool:
        """True for every workspace that is not the real archive. The site shows a permanent banner for these."""
        return self.workspace != "archive"


def load(workspace: str | None = None) -> Settings:
    _load_dotenv(ROOT / ".env")
    env = os.environ
    name = workspace or env.get("ZANTR_WORKSPACE", "archive")
    if name == "archive":
        archive = Path(env.get("ZANTR_ARCHIVE_DIR", ROOT / "archive")).expanduser()
        data = Path(env.get("ZANTR_DATA_DIR", ROOT / "data")).expanduser()
    else:
        # Test workspaces never share a folder or a database with the real archive.
        # They also never use the AI account set up for it: only a variable given with the command itself counts here.
        for key in REAL_ONLY:
            if key in _FROM_FILE:
                env.pop(key, None)
                _FROM_FILE.discard(key)
        archive = ROOT / f"data-{name}" / "archive"
        data = ROOT / f"data-{name}"
    provider = env.get("ZANTR_AI_PROVIDER", "off" if name == "archive" else "fixture").strip().lower()
    if provider not in AI_PROVIDERS:
        raise ValueError(f"ZANTR_AI_PROVIDER must be one of {', '.join(AI_PROVIDERS)}; got {provider!r}")
    if provider == "fixture" and name == "archive":
        raise ValueError("The 'fixture' AI provider returns synthetic answers and is blocked for the real archive.")
    reading = env.get("ZANTR_AI_READING", "thorough" if provider == "fixture" else "compact").strip().lower()
    if reading not in ("compact", "thorough"):
        raise ValueError(f"ZANTR_AI_READING must be compact or thorough; got {reading!r}")
    cpu = os.cpu_count() or 4
    return Settings(
        workspace=name,
        archive_dir=archive.resolve(),
        data_dir=data.resolve(),
        ai_provider=provider,
        ai_model=env.get("ZANTR_AI_MODEL", "claude-opus-5-5"),
        ai_effort=env.get("ZANTR_AI_EFFORT", "medium"),
        ai_workers=max(1, int(env.get("ZANTR_AI_WORKERS", "4"))),
        ai_reading=reading,
        ai_reading_effort=env.get("ZANTR_AI_READING_EFFORT", "low"),
        ocr_language=env.get("ZANTR_OCR_LANGUAGE", "eng"),
        ocr_workers=max(1, int(env.get("ZANTR_OCR_WORKERS", str(max(1, cpu - 2))))),
        host=env.get("ZANTR_HOST", "127.0.0.1"),
        port=int(env.get("ZANTR_PORT", "8420" if name == "archive" else "8421")),
        password=env.get("ZANTR_PASSWORD") or None,
    )
