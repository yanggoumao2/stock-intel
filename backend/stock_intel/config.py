from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All settings come from env vars prefixed STOCK_INTEL_ (or a .env file)."""

    model_config = SettingsConfigDict(env_prefix="STOCK_INTEL_", env_file=".env", extra="ignore")

    data_dir: Path = Path("data")
    database_url: str = ""  # default: sqlite file inside data_dir
    session_days: int = 14
    cookie_secure: bool = False  # set true behind HTTPS (frp + TLS)
    invite_days: int = 7
    # outbound proxy for data fetchers (workstation reaches the internet through Windows)
    http_proxy: str = ""
    # SEC asks automated clients to identify themselves; set a real contact before production use
    sec_identity: str = "stock-intel research bot"
    # local LLM (Ollama native API) on the workstation
    llm_base_url: str = "http://127.0.0.1:11434"
    llm_model: str = "qwen3.6:35b-a3b-q4_K_M"  # MoE, ~3B active; 22.3 GB
    brief_min_interval_minutes: int = 60  # on-demand regeneration throttle per symbol

    @property
    def db_url(self) -> str:
        if self.database_url:
            return self.database_url
        self.data_dir.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{(self.data_dir / 'stock_intel.db').resolve()}"


@lru_cache
def get_settings() -> Settings:
    return Settings()
