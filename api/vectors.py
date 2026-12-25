"""Search by meaning. Texts are turned into vectors by an embedding model (anything that speaks the OpenAI /embeddings API: Ollama, OpenAI, a server of your own),
kept as BLOBs in the `vectors` table, and compared with plain numpy. No vector database: the same SQL then works on SQLite, PostgreSQL and MySQL.

There is no model inside this app: a local one needs onnxruntime, which has no wheel for Python 3.11. So when no embedding model is set up, embed() says
None and every caller falls back to word search. Nothing here may slow a page down or break it: a failed or slow embedding is None, never an error.

EMBED_URL, EMBED_NAME and EMBED_KEY choose the model. Not set: Ollama's nomic-embed-text when LLM_URL is on this machine, else OpenAI's
text-embedding-3-small when OPENAI_API_KEY is set, else none. On a shared site (SELF_HOST=false) only EMBED_URL counts. Vectors are kept per model name, so changing the model starts a new set instead of mixing two."""
import hashlib
import logging
import os
from typing import Dict, List, Optional, Tuple

import numpy as np
from openai import OpenAI

from api import db, keys

BATCH = 64
WAIT = float(os.getenv("EMBED_TIMEOUT", "8"))  # seconds for one call: a search box must not wait longer than this
_models: Dict[str, "OpenAI"] = {}
_matrix: Dict[tuple, tuple] = {}  # shortcut: one process, rebuilt when the count of stored vectors changes. A vector replaced in place is seen after a restart
_down_until = 0.0


def setup() -> Optional[Tuple[str, str, str]]:
    """(url, key, model) of the embedding model, or None when there is none."""
    url, name, key = os.getenv("EMBED_URL", ""), os.getenv("EMBED_NAME", ""), os.getenv("EMBED_KEY", "")
    if url and name:
        return url, key or "none", name
    if not keys.self_host():  # a shared site never spends the server's own keys; only an EMBED_URL the operator chose above counts
        return None
    llm_url = os.getenv("LLM_URL", "")
    if any(h in llm_url for h in ("localhost", "127.0.0.1", "host.docker.internal")):
        return llm_url, "none", name or "nomic-embed-text"
    if os.getenv("OPENAI_API_KEY"):
        return "https://api.openai.com/v1", os.environ["OPENAI_API_KEY"], name or "text-embedding-3-small"
    return None


def _call(texts: List[str], wait: float = WAIT) -> Optional[np.ndarray]:
    global _down_until
    import time
    s = setup()
    if not s or time.monotonic() < _down_until:
        return None
    url, key, model = s
    client = _models.setdefault(url + key, OpenAI(base_url=url, api_key=key, timeout=WAIT, max_retries=0))
    try:
        rows = client.with_options(timeout=wait).embeddings.create(model=model, input=texts).data
    except Exception as e:
        _down_until = time.monotonic() + 30  # do not make every search wait for a model that is not there
        logging.warning("embedding unavailable (%s): %s", type(e).__name__, str(e)[:120])
        return None
    out = np.array([r.embedding for r in rows], dtype=np.float32)
    return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-9)


def embed(texts: List[str], wait: float = WAIT) -> Optional[np.ndarray]:
    """One unit-length row per text, or None when there is no embedding model or it did not answer within `wait` seconds."""
    out = []
    for i in range(0, len(texts), BATCH):
        part = _call([t[:6000] or " " for t in texts[i:i + BATCH]], wait)
        if part is None:
            return None
        out.append(part)
    return np.vstack(out) if out else np.zeros((0, 0), dtype=np.float32)


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def store(kind: str, items: Dict[str, str]) -> int:
    """Embed the items that are new or changed for this model, and keep them. Returns how many were done; 0 also when there is no model."""
    s = setup()
    if not s or not items:
        return 0
    have = {r["ref"]: r["hash"] for r in db.query("SELECT ref, hash FROM vectors WHERE kind = ? AND model = ?", kind, s[2], shared=True)}
    todo = [(ref, text) for ref, text in items.items() if have.get(ref) != _hash(text)]
    for i in range(0, len(todo), BATCH):
        part = todo[i:i + BATCH]
        vecs = embed([t for _, t in part])
        if vecs is None:
            return i
        for (ref, text), v in zip(part, vecs):
            db.upsert("vectors", "kind, ref, model", shared=True, kind=kind, ref=ref, model=s[2], hash=_hash(text), vec=v.tobytes())
    return len(todo)


def _load(kind: str, model: str) -> Tuple[List[str], np.ndarray]:
    n = db.query("SELECT COUNT(*) AS n FROM vectors WHERE kind = ? AND model = ?", kind, model, shared=True)[0]["n"]
    key = (kind, model)
    if key not in _matrix or _matrix[key][0] != n:
        rows = db.query("SELECT ref, vec FROM vectors WHERE kind = ? AND model = ? ORDER BY ref", kind, model, shared=True)
        refs = [r["ref"] for r in rows]
        _matrix[key] = (n, refs, np.array([np.frombuffer(bytes(r["vec"]), dtype=np.float32) for r in rows]) if rows else np.zeros((0, 0), dtype=np.float32))
    return _matrix[key][1], _matrix[key][2]


def search(kind: str, query: str, k: int = 10, only: Optional[set] = None, wait: float = WAIT) -> Optional[List[Tuple[str, float]]]:
    """The k stored refs closest in meaning to the query, best first, as (ref, score from -1 to 1). `only` limits it to those refs.
    None when meaning cannot be searched (no model, nothing stored for it, or it did not answer): the caller then uses word search."""
    s = setup()
    if not s:
        return None
    refs, matrix = _load(kind, s[2])
    if not refs:
        return None
    q = embed([query], wait)
    if q is None or q.shape[1] != matrix.shape[1]:
        return None
    scores = matrix @ q[0]
    order = [i for i in np.argsort(-scores) if only is None or refs[i] in only][:k]
    return [(refs[i], float(scores[i])) for i in order]


def like(kind: str, ref: str, k: int = 6) -> Optional[List[Tuple[str, float]]]:
    """The k stored refs closest to a stored one (not itself): "problems like this one". None when it has no vector yet."""
    s = setup()
    if not s:
        return None
    refs, matrix = _load(kind, s[2])
    if ref not in refs:
        return None
    scores = matrix @ matrix[refs.index(ref)]
    return [(refs[i], float(scores[i])) for i in np.argsort(-scores) if refs[i] != ref][:k]
