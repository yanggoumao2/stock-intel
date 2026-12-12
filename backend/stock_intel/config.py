import re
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
    # Addresses a phone can use to reach this site, most preferred first, comma separated, e.g.
    # "https://47.1.2.3,https://my-pc.example-tailnet.ts.net:8600". Shown (to signed-in users only) on the
    # "connect phone" page. Never hard-code a machine's address in the code: set this per deployment.
    public_urls: str = ""
    # Header a local reverse proxy uses to pass the real client address (only trusted when the request
    # itself comes from 127.0.0.1). Caddy in deploy/frp sets CF-Connecting-IP; for a proxy that appends
    # X-Forwarded-For instead (e.g. Tailscale serve), set "x-forwarded-for" and its last entry is used.
    client_ip_header: str = "cf-connecting-ip"
    pair_minutes: int = 5  # lifetime of a one-time phone login code
    downloads_dir: Path | None = None  # installers + manifest.json; default: data_dir/downloads
    # outbound proxy for data fetchers (workstation reaches the internet through Windows)
    http_proxy: str = ""
    # SEC asks automated clients to identify themselves; set a real contact before production use
    sec_identity: str = "stock-intel research bot"
    # local LLM (Ollama native API) on the workstation
    llm_base_url: str = "http://127.0.0.1:11434"
    llm_model: str = "qwen3.6:35b-a3b-q4_K_M"  # MoE, ~3B active; 22.3 GB
    brief_min_interval_minutes: int = 60  # on-demand regeneration throttle per symbol

    @property
    def public_url_list(self) -> list[str]:
        out: list[str] = []
        for raw in self.public_urls.split(","):
            u = raw.strip().rstrip("/")
            if re.fullmatch(r"https?://[^\s/?#]+(/[^\s?#]*)?", u) and u not in out:
                out.append(u)
        return out

    @property
    def downloads_path(self) -> Path:
        return self.downloads_dir or self.data_dir / "downloads"

    @property
    def db_url(self) -> str:
        if self.database_url:
            return self.database_url
        self.data_dir.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{(self.data_dir / 'stock_intel.db').resolve()}"


@lru_cache
def get_settings() -> Settings:
    return Settings()
