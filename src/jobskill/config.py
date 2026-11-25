"""Settings, paths and YAML loading."""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


class ConfigError(RuntimeError):
    pass


def load_yaml(path: Path) -> object:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_disabled_ats(config_dir: Path) -> dict[str, str]:
    """ATS names marked `enabled: false` in config/ats.yaml -> reason."""
    path = config_dir / "ats.yaml"
    if not path.exists():
        return {}
    data = load_yaml(path) or {}
    return {
        name: str(cfg.get("reason") or "disabled")
        for name, cfg in data.items()
        if isinstance(cfg, dict) and cfg.get("enabled") is False
    }


@dataclass
class Settings:
    contact_email: str | None
    snapshot_date: str
    data_dir: Path
    config_dir: Path

    @property
    def user_agent(self) -> str:
        if not self.contact_email:
            raise ConfigError("CONTACT_EMAIL is not set. Copy .env.example to .env and fill it in.")
        return f"JobSkillEval/0.1 (portfolio research project; contact: {self.contact_email})"

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "raw" / self.snapshot_date

    @property
    def seeds_dir(self) -> Path:
        return self.data_dir / "seeds" / self.snapshot_date

    @property
    def db_path(self) -> Path:
        return self.data_dir / "jobskill.duckdb"

    @property
    def tokens_path(self) -> Path:
        return self.data_dir / "reference" / "ats_tokens.yaml"

    @property
    def discovered_path(self) -> Path:
        return self.data_dir / "reference" / "discovered_companies.yaml"

    @property
    def truth_path(self) -> Path:
        return self.data_dir / "reference" / "truth_file.json"


def get_settings() -> Settings:
    try:
        from dotenv import load_dotenv

        load_dotenv(ROOT / ".env")
    except ImportError:  # dotenv is a declared dependency; tolerate absence in bare test envs
        pass
    return Settings(
        contact_email=os.environ.get("CONTACT_EMAIL") or None,
        snapshot_date=os.environ.get("SNAPSHOT_DATE") or date.today().isoformat(),
        data_dir=Path(os.environ.get("JOBSKILL_DATA_DIR") or ROOT / "data"),
        config_dir=ROOT / "config",
    )
