"""Runtime configuration.

Everything that changes between runs (model, prices, limits) lives here and is
overridable from the environment or the CLI, so an experiment is reproducible
from a command line rather than from a code edit.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_dotenv(path: Path | None = None) -> None:
    """Minimal .env loader so the project needs no python-dotenv dependency."""

    path = path or ROOT / ".env"
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


@dataclass
class Settings:
    api_key: str = ""
    base_url: str = "https://api.deepseek.com"
    model: str = "deepseek-chat"
    temperature: float = 0.0
    max_tokens: int = 900
    timeout_s: int = 60
    retries: int = 3
    cache_dir: Path = field(default_factory=lambda: ROOT / ".cache" / "llm")
    # Prices per 1M tokens. Verify against the provider's pricing page before you
    # quote a number in a resume; stale prices make the cost table wrong.
    price_in_per_1m: float = 0.27
    price_out_per_1m: float = 1.10

    def cost_usd(self, prompt_tokens: int, completion_tokens: int) -> float:
        return (
            prompt_tokens / 1_000_000 * self.price_in_per_1m
            + completion_tokens / 1_000_000 * self.price_out_per_1m
        )

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv()
        return cls(
            api_key=os.environ.get("DEEPSEEK_API_KEY", ""),
            base_url=os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
            model=os.environ.get("OPPINTEL_MODEL", "deepseek-chat"),
            temperature=float(os.environ.get("OPPINTEL_TEMPERATURE", "0")),
            max_tokens=int(os.environ.get("OPPINTEL_MAX_TOKENS", "900")),
            price_in_per_1m=float(os.environ.get("OPPINTEL_PRICE_IN", "0.27")),
            price_out_per_1m=float(os.environ.get("OPPINTEL_PRICE_OUT", "1.10")),
        )
