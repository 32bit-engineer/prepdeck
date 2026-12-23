"""Which model runs which interview type. A model is identified as '<provider>:<model name>'."""

import hashlib
import json
import os
import re
import urllib.request
from types import SimpleNamespace
from typing import Dict, List, Tuple

from api import db, keys, users
from api.llm import LLMManager, PromptManager
from resources.prompts import prompts
from utils.config import reach_host
from utils.errors import APIError

# provider -> (label, LLM_TYPE, url, key env var, suggested models)
CLOUD = {
    "openai": ("OpenAI", "OPENAI_API", "https://api.openai.com/v1", "OPENAI_API_KEY", ["gpt-6.1-terra", "gpt-6-luna", "gpt-6.2-sol"]),
    "anthropic": ("Anthropic", "ANTHROPIC_API", "https://api.anthropic.com", "ANTHROPIC_API_KEY", ["claude-sonnet-5-5", "claude-haiku-5-5", "claude-opus-5-5"]),
    "gemini": ("Gemini", "OPENAI_API", "https://generativelanguage.googleapis.com/v1beta/openai/", "GEMINI_API_KEY", ["gemini-3.5-flash-lite", "gemini-3.8-flash"]),
    "xai": ("Grok", "OPENAI_API", "https://api.grok.com/v1", "XAI_API_KEY", ["grok-4.7", "grok-4.3"]),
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
NEED_KEY = "Add your own LLM API key on the Models page to use AI features."


def my_providers() -> List[str]:
    """Outside self-hosting: the providers the signed-in user has saved a usable key for."""
    uid = users.current.get()
    return [k["provider"] for k in keys.saved(uid) if k["ok"] and k["provider"] in CLOUD] if uid else []


def has_ai() -> bool:
    return not users.is_guest() and (keys.self_host() or bool(my_providers()))


def usable(spec: str) -> bool:
    return keys.self_host() or spec.partition(":")[0] in my_providers()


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
        if not keys.self_host():
            return "Default (your first saved key)" if has_ai() else "Default (no AI key)"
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
    if value.startswith(("Default from .env", "Default (")):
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
    if not keys.self_host():  # only what the user's own keys can run: never the server's keys, never a model on the server
        return [(label(s), s) for s in (f"{p}:{m}" for p in my_providers() for m in CLOUD[p][4])]
    specs = [f"{p}:{m}" for p in LOCAL for m in installed(p)]
    for p, (_, _, _, key, names) in CLOUD.items():
        if os.getenv(key):
            specs += [f"{p}:{m}" for m in names]
    return [(label(s), s) for s in specs + [ENV_DEFAULT]]


def check(spec: str, grading: bool = False) -> None:
    """Raise when this can never run, so that it is not stored."""
    provider, _, name = spec.partition(":")
    if spec == ENV_DEFAULT or grading and spec == SAME:
        return
    if not name.strip() or provider not in {**CLOUD, **LOCAL}:
        raise APIError(f"'{spec}' is not a valid model. Pick one from the list, or write provider:model, for example ollama:qwen2.5:7b-instruct.")
    if not usable(spec):
        raise APIError(f"Add your {CLOUD[provider][0]} key first." if provider in CLOUD else f"{label(spec)} is not available on this site.")


def refused(llm, spec: str) -> str:
    """Why a model does not answer, in the user's words. The provider's own text goes to the log only."""
    provider = spec.partition(":")[0]
    name = {**CLOUD, **LOCAL}.get(provider, ("The model",))[0]
    if getattr(llm, "test_status", None) in (401, 403):
        return f"{name} did not accept the API key."
    if getattr(llm, "test_status", None) == 404:
        return f"{name} does not have this model."
    return f"{name} does not answer. " + ("Check that it is running." if provider in LOCAL else "Try again in a moment, or pick another model.")


def default_for(type_: str) -> str:
    specs = [s for _, s in choices()]
    if not keys.self_host():  # the user's own first model; the sentinel while they have none
        return specs[0] if specs else ENV_DEFAULT
    if type_ in ("coding", "lld_sim"):
        return next((s for s in specs if s.startswith("ollama:")), ENV_DEFAULT)
    if type_ in ("lld", "system_design"):
        return next((s for s in specs if s.partition(":")[0] in CLOUD), ENV_DEFAULT)
    return ENV_DEFAULT


def assigned(type_: str) -> str:
    spec = to_spec(db.get_setting(f"model.{type_}", ""))
    return spec if spec and usable(spec) else default_for(type_)


def grader_for(interview_model: str) -> str:
    """The model that writes the debrief and score. Defaults to a cloud model when a key is set: small local models grade too generously."""
    spec = to_spec(db.get_setting("model.grading", ""))
    if not spec or (spec != SAME and not usable(spec)):
        spec = next((s for _, s in choices() if s.partition(":")[0] in CLOUD), SAME)
    return interview_model if spec == SAME else spec


class Offline(LLMManager):
    """Stands in when the user has no key, for the parts that work without one: prompts are still built, a model call says why not."""

    def __init__(self):
        self.prompt_manager, self.provider, self.max_tokens_chat = PromptManager(prompts), "none", 0

    def get_text(self, messages, stream=None, max_tokens=None):
        raise APIError(NEED_KEY)


class Router:
    def __init__(self, default: LLMManager):
        self.default = default
        self._cache: Dict[str, LLMManager] = {}

    def maybe(self, spec: str) -> LLMManager:
        """get(), except that a user without a key gets the offline stand-in instead of an error."""
        return self.get(spec) if has_ai() else Offline()

    def get(self, spec: str, retest: bool = False) -> LLMManager:
        """The model behind this spec. retest: ask it something now, even if it answered before."""
        spec = to_spec(spec)
        if users.is_guest():  # never the server's models for someone who is not signed in
            raise APIError("Sign in to use AI features.")
        own = not keys.self_host()
        if spec == ENV_DEFAULT:
            if not own:
                if retest and not self._answers(self.default):
                    raise APIError(refused(self.default, spec))
                return self.default
            if not my_providers():
                raise APIError(NEED_KEY)
            spec = choices()[0][1]
        provider, _, name = spec.partition(":")
        if not name or provider not in {**CLOUD, **LOCAL}:
            raise APIError(f"'{spec}' is not a valid model. Pick another one on the Models page.")
        cached = spec
        if own:
            uid = users.current.get()
            if provider not in CLOUD:
                raise APIError(f"{label(spec)} is not available on this site. {NEED_KEY}")
            key = keys.get(uid, provider) if uid else ""
            if not key:
                raise APIError(NEED_KEY)
            cached = f"{spec}#{hashlib.sha256(key.encode()).hexdigest()}"  # one client per key, so users never share one
        if cached not in self._cache:
            if provider in LOCAL:
                type_, url, key = "OPENAI_API", local_url(provider), provider
            else:
                _, type_, url, key_var, _ = CLOUD[provider]
                key = key if own else os.getenv(key_var)
                if not key:
                    raise APIError(f"{key_var} is empty in .env. Add it, or pick another model in the Models tab.")
            if len(self._cache) >= 200:
                self._cache.clear()
            config = SimpleNamespace(llm=SimpleNamespace(type=type_, url=url, name=name, key=key))
            self._cache[cached] = LLMManager(config, prompts)
            retest = False  # a new client has just been tried
        llm = self._cache[cached]
        if not (self._answers(llm) if retest else llm.status):
            self._cache.pop(cached, None)  # so the next try re-checks, e.g. after starting Ollama
            raise APIError(refused(llm, spec))
        return llm

    @staticmethod
    def _answers(llm) -> bool:
        llm.status = llm.test_llm()
        return llm.status
