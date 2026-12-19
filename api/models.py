"""Which model runs which interview type. A model is identified as '<provider>:<model name>'."""

import json
import os
import re
import urllib.request
from types import SimpleNamespace
from typing import Dict, List, Tuple

from api import db
from api.llm import LLMManager
from resources.prompts import prompts
from utils.config import reach_host
from utils.errors import APIError

# provider -> (label, LLM_TYPE, url, key env var, suggested models)
CLOUD = {
    "openai": ("OpenAI", "OPENAI_API", "https://api.openai.com/v1", "OPENAI_API_KEY", ["gpt-6.1-terra", "gpt-6-luna", "gpt-6.2-sol"]),
    "anthropic": ("Anthropic", "ANTHROPIC_API", "https://api.anthropic.com", "ANTHROPIC_API_KEY", ["claude-sonnet-5-5", "claude-haiku-5-5", "claude-opus-5-5"]),
    "gemini": ("Gemini", "OPENAI_API", "https://generativelanguage.googleapis.com/v1beta/openai/", "GEMINI_API_KEY", ["gemini-3.5-flash-lite", "gemini-3.8-flash"]),
    "openrouter": ("OpenRouter", "OPENAI_API", "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", ["deepseek/deepseek-v4.1-flash"]),
    "groq": ("Groq", "OPENAI_API", "https://api.groq.com/openai/v1", "GROQ_API_KEY", ["llama-3.3-70b-versatile"]),
    "deepseek": ("DeepSeek", "OPENAI_API", "https://api.deepseek.com", "DEEPSEEK_API_KEY", ["deepseek-flash", "deepseek-v4-pro"]),
}
LOCAL = {
    "ollama": ("Ollama", "http://localhost:11434/v1"),
    "lmstudio": ("LM Studio", "http://localhost:1234/v1"),
}
ENV_DEFAULT = "env:default"
SAME = "same"


def local_url(provider: str) -> str:
    env_url = os.getenv("LLM_URL", "")
    port = {"ollama": ":11434", "lmstudio": ":1234"}[provider]
    return reach_host(env_url if port in env_url else LOCAL[provider][1])  # in a container, the host's own server


def installed(provider: str) -> List[str]:
    url = local_url(provider).rstrip("/") + "/models"
    try:
        with urllib.request.urlopen(url, timeout=1.5) as r:
            return sorted(m["id"] for m in json.load(r)["data"] if "embed" not in m["id"])
    except (OSError, ValueError, KeyError):
        return []


def label(spec: str) -> str:
    provider, _, name = spec.partition(":")
    if spec == SAME:
        return "Same model as the interviewer"
    if spec == ENV_DEFAULT:
        return f"Default from .env · {os.getenv('LLM_NAME', 'not set')}"
    if provider in LOCAL:
        if name.endswith(("-cloud", ":cloud")):
            return f"Cloud · {name} (via {LOCAL[provider][0]})"
        return f"Local · {name} ({LOCAL[provider][0]})"
    if provider in CLOUD:
        return f"Cloud · {name} ({CLOUD[provider][0]})"
    return spec


def to_spec(value: str) -> str:
    """Inverse of label(). gr.Dropdown(allow_custom_value=True) sends back the displayed label on blur, not the value."""
    value = re.sub(r"^[^\w]+", "", value)  # labels saved by older versions started with an emoji
    if value.startswith("Default from .env"):
        return ENV_DEFAULT
    if value == label(SAME):
        return SAME
    m = re.fullmatch(r"(?:Local|Cloud) · (.+) \((?:via )?([^()]+)\)", value)
    if m:
        for provider, info in {**LOCAL, **CLOUD}.items():
            if info[0] == m[2]:
                return f"{provider}:{m[1]}"
    return value.strip()


def choices() -> List[Tuple[str, str]]:
    specs = [f"{p}:{m}" for p in LOCAL for m in installed(p)]
    for p, (_, _, _, key, names) in CLOUD.items():
        if os.getenv(key):
            specs += [f"{p}:{m}" for m in names]
    return [(label(s), s) for s in specs + [ENV_DEFAULT]]


def default_for(type_: str) -> str:
    specs = [s for _, s in choices()]
    if type_ in ("coding", "lld_sim"):
        return next((s for s in specs if s.startswith("ollama:")), ENV_DEFAULT)
    if type_ in ("lld", "system_design"):
        return next((s for s in specs if s.partition(":")[0] in CLOUD), ENV_DEFAULT)
    return ENV_DEFAULT


def assigned(type_: str) -> str:
    return to_spec(db.get_setting(f"model.{type_}", "")) or default_for(type_)


def grader_for(interview_model: str) -> str:
    """The model that writes the debrief and score. Defaults to a cloud model when a key is set: small local models grade too generously."""
    spec = to_spec(db.get_setting("model.grading", ""))
    if not spec:
        spec = next((s for _, s in choices() if s.partition(":")[0] in CLOUD), SAME)
    return interview_model if spec == SAME else spec


class Router:
    def __init__(self, default: LLMManager):
        self.default = default
        self._cache: Dict[str, LLMManager] = {}

    def get(self, spec: str) -> LLMManager:
        spec = to_spec(spec)
        if spec == ENV_DEFAULT:
            return self.default
        if spec not in self._cache:
            provider, _, name = spec.partition(":")
            if not name or provider not in {**CLOUD, **LOCAL}:
                raise APIError(f"'{spec}' is not a valid model. Use provider:model, e.g. ollama:qwen2.5:7b-instruct")
            if provider in LOCAL:
                type_, url, key = "OPENAI_API", local_url(provider), provider
            else:
                _, type_, url, key_var, _ = CLOUD[provider]
                key = os.getenv(key_var)
                if not key:
                    raise APIError(f"{key_var} is empty in .env. Add it, or pick another model in the Models tab.")
            config = SimpleNamespace(llm=SimpleNamespace(type=type_, url=url, name=name, key=key))
            self._cache[spec] = LLMManager(config, prompts)
        llm = self._cache[spec]
        if not llm.status:
            del self._cache[spec]  # so the next try re-checks, e.g. after starting Ollama
            raise APIError(f"Can't reach {label(spec)}. Check it's running / the key is valid, or pick another model in the Models tab.")
        return llm
