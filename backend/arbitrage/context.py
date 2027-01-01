"""Wiring of shared services (config, DB, HTTP, scanner)."""
from __future__ import annotations

from dataclasses import dataclass

from .config import AppConfig, load_config
from .http import HttpClient
from .logging_setup import setup_logging
from .scanner import Scanner
from .storage.db import make_engine
from .storage.repository import Repository


@dataclass
class AppContext:
    cfg: AppConfig
    repo: Repository
    http: HttpClient
    scanner: Scanner


def build_context(cfg: AppConfig | None = None) -> AppContext:
    cfg = cfg or load_config()
    setup_logging(cfg.log_level, cfg.log_file)
    repo = Repository(make_engine(cfg.database_url))
    s = cfg.sources
    http = HttpClient(cfg.cache_dir, s.user_agent, s.timeout_seconds, s.max_retries, s.backoff_base_seconds,
                      s.min_interval_seconds)
    return AppContext(cfg, repo, http, Scanner(cfg, repo, http))
