import os
import shutil
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit, urlunsplit

from dotenv import load_dotenv

HOST_NAMES = ("localhost", "127.0.0.1", "::1")


def reach_host(url: Optional[str]) -> Optional[str]:
    """Inside a container "localhost" is the container itself, so a model server running on the same machine (Ollama, LM Studio) is out of reach
    at the address its .env line gives. There, point such a URL at the host instead; anywhere else the URL is left alone."""
    if not url or not os.path.exists("/.dockerenv"):
        return url
    parts = urlsplit(url)
    if parts.hostname not in HOST_NAMES:
        return url
    sign_in = "".join(parts.netloc.rpartition("@")[:2])
    return urlunsplit(parts._replace(netloc=f"{sign_in}host.docker.internal" + (f":{parts.port}" if parts.port else "")))


class ServiceConfig:
    def __init__(self, url_var: str, type_var: str, name_var: str):
        """
        Initialize the ServiceConfig with environment variables.

        :param url_var: Environment variable for the service URL.
        :param type_var: Environment variable for the service type.
        :param name_var: Environment variable for the service name.
        """
        self.url: Optional[str] = os.getenv(url_var)
        self.type: Optional[str] = os.getenv(type_var)
        self.name: Optional[str] = os.getenv(name_var)
        prefix = url_var.split("_")[0]  # LLM / STT / TTS
        self.key: Optional[str] = os.getenv(f"{prefix}_KEY") or os.getenv(f"{self.type}_KEY")


class Config:
    def __init__(self):
        """
        Load environment variables and initialize service configurations.
        """
        root = Path(__file__).resolve().parent.parent
        if not (root / ".env").exists() and (root / ".env.example").exists():  # first run: start from the example settings
            shutil.copy(root / ".env.example", root / ".env")
        load_dotenv(os.getenv("ENV_FILE") or None, override=True)  # ENV_FILE: another settings file (the end-to-end tests use one)
        for var in ("LLM_URL", "STT_URL", "TTS_URL", "DATABASE_URL"):
            if os.getenv(var):
                os.environ[var] = reach_host(os.environ[var])
        self.llm: ServiceConfig = ServiceConfig("LLM_URL", "LLM_TYPE", "LLM_NAME")
        self.stt: ServiceConfig = ServiceConfig("STT_URL", "STT_TYPE", "STT_NAME")
        self.tts: ServiceConfig = ServiceConfig("TTS_URL", "TTS_TYPE", "TTS_NAME")
