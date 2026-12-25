"""Live voice for providers that are reached over a WebSocket: browser <-> this server <-> provider.

The page speaks one small language, whatever the provider: audio both ways as raw 16-bit mono at 24 kHz, and JSON for the rest.
  from the page   {"note": text, "speak": bool}  tell the model something, and whether it should answer aloud
                  {"result": text, "id": id}     the answer to a review the model asked for
                  {"sleep": true}                nobody is talking: leave the provider, who bills silence too, until sound or a note to speak arrives
  to the page     {"t": "ready" | "stop" | "review" | "hear" | "end", ...}

The page joins with a ticket made by api/voice.py: one use, one minute, tied to the user who asked for it. That is also what protects this
route, because the sign-in gate only covers http requests."""

import asyncio
import base64
import json
import logging
import secrets
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote, urlsplit, urlunsplit

import websockets
from starlette.routing import WebSocketRoute
from starlette.websockets import WebSocket, WebSocketDisconnect

from api import users, voice

RATE = 24000
LONGEST = 2 * 60 * 60  # seconds; no interview is longer, and a forgotten tab must not run up a bill
BACKGROUND = "[Background from the app. The candidate did not say this. Do not answer it.] "
APP = "[From the app, not the candidate] "
_tickets: Dict[str, dict] = {}
_on_call: Dict[Any, WebSocket] = {}  # user -> their call: a second one ends the first


def ticket(provider: str, url: str, key: str, model: str, rules: str, said: List[Tuple[str, str]], greet: str) -> str:
    now = time.time()
    for old in [t for t, v in _tickets.items() if now - v["at"] > 60]:
        del _tickets[old]
    if said:
        rules += "\n\nTHE CONVERSATION SO FAR\n" + "\n".join(f"{'Candidate' if role == 'user' else 'You'}: {text}" for role, text in said)
    id_ = secrets.token_urlsafe(24)
    _tickets[id_] = {"at": now, "uid": users.current.get(), "provider": provider, "url": url, "key": key, "model": model, "rules": rules, "greet": greet}
    return id_


def _ws(url: str) -> str:
    parts = urlsplit(url)
    return urlunsplit(({"http": "ws", "https": "wss"}.get(parts.scheme, parts.scheme), parts.netloc, parts.path.rstrip("/"), "", ""))


class Realtime:
    """The OpenAI Realtime protocol: Grok, and self-hosted servers that copy it."""

    def __init__(self, t: dict):
        self.t = t
        self.url = f"{_ws(t['url'])}/realtime?model={quote(t['model'], safe='')}"
        self.headers = {"Authorization": f"Bearer {t['key']}"}

    def setup(self) -> List[dict]:
        pcm = {"type": "audio/pcm", "rate": RATE}
        # Candidates pause to think. OpenAI can judge by the words whether they are done; the others only know silence.
        turns = {"type": "semantic_vad", "eagerness": "low"} if self.t["provider"] == "openai" else {"type": "server_vad", "silence_duration_ms": voice.PATIENCE}
        tool = {"type": "function", "name": "review_work", "description": voice.REVIEW_TOOL, "parameters": {"type": "object", "properties": {}}}
        if self.t["provider"] == "xai":
            session = {"voice": voice.VOICES["xai"], "turn_detection": turns, "audio": {"input": {"format": pcm}, "output": {"format": pcm}}}
        else:
            session = {"type": "realtime", "output_modalities": ["audio"], "audio": {
                "input": {"format": pcm, "turn_detection": turns, "transcription": {"model": "whisper-1"}}, "output": {"format": pcm}}}
        return [{"type": "session.update", "session": {**session, "instructions": self.t["rules"], "tools": [tool]}}, *(self.note(self.t["greet"], True) if self.t["greet"] else [])]

    def sound(self, pcm: bytes) -> dict:
        return {"type": "input_audio_buffer.append", "audio": base64.b64encode(pcm).decode()}

    def note(self, text: str, speak: bool) -> List[dict]:
        item = {"type": "message", "role": "user", "content": [{"type": "input_text", "text": (APP if speak else BACKGROUND) + text}]}
        return [{"type": "conversation.item.create", "item": item}] + ([{"type": "response.create"}] if speak else [])

    def result(self, id_: str, text: str) -> List[dict]:
        return [{"type": "conversation.item.create", "item": {"type": "function_call_output", "call_id": id_, "output": text}}, {"type": "response.create"}]

    def read(self, m: dict) -> list:
        kind = m.get("type", "")
        if kind in ("response.output_audio.delta", "response.audio.delta"):
            return [base64.b64decode(m["delta"])]
        if kind in ("response.output_audio_transcript.delta", "response.audio_transcript.delta"):
            return [{"t": "hear", "role": "assistant", "text": m["delta"]}]
        if kind == "conversation.item.input_audio_transcription.completed":
            return [{"t": "hear", "role": "user", "text": m.get("transcript", "")}]
        if kind == "input_audio_buffer.speech_started":
            return [{"t": "stop"}]
        if kind == "response.function_call_arguments.done":
            return [{"t": "review", "id": m["call_id"]}]
        if kind == "session.updated":
            return [{"t": "ready"}]
        if kind == "error":
            logging.warning("live voice (%s): %s", self.t["provider"], (m.get("error") or {}).get("code"))
        return []


class Gemini:
    """Google's Live API (BidiGenerateContent)."""

    def __init__(self, t: dict):
        self.t = t
        root = _ws(t["url"]).removesuffix("/v1beta")
        self.url = f"{root}/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent?key={quote(t['key'], safe='')}"
        self.headers = {}

    def setup(self) -> List[dict]:
        rules = len(self.t["rules"]) // 4  # about how many tokens they take
        return [{"setup": {
            "model": f"models/{self.t['model']}",
            "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice.VOICES["gemini"]}}}},
            "systemInstruction": {"parts": [{"text": self.t["rules"]}]},
            "tools": [{"functionDeclarations": [{"name": "review_work", "description": voice.REVIEW_TOOL}]}],
            "realtimeInputConfig": {"automaticActivityDetection": {"endOfSpeechSensitivity": "END_SENSITIVITY_LOW", "silenceDurationMs": voice.PATIENCE}},
            "inputAudioTranscription": {}, "outputAudioTranscription": {},
            # Every turn is billed for all the audio still remembered (25 tokens a second), so without a limit a long call costs several times more.
            # The rules always stay; of the talk, the last 5 minutes or more.
            "contextWindowCompression": {"triggerTokens": rules + 16000, "slidingWindow": {"targetTokens": rules + 8000}}}}]

    def sound(self, pcm: bytes) -> dict:
        return {"realtimeInput": {"audio": {"data": base64.b64encode(pcm).decode(), "mimeType": f"audio/pcm;rate={RATE}"}}}

    def note(self, text: str, speak: bool) -> List[dict]:
        if speak:
            return [{"realtimeInput": {"text": APP + text}}]
        return [{"clientContent": {"turns": [{"role": "user", "parts": [{"text": BACKGROUND + text}]}], "turnComplete": False}}]

    def result(self, id_: str, text: str) -> List[dict]:
        return [{"toolResponse": {"functionResponses": [{"id": id_, "name": "review_work", "response": {"result": text}}]}}]

    def read(self, m: dict) -> list:
        if "setupComplete" in m:
            return [*(self.note(self.t["greet"], True) if self.t["greet"] else []), {"t": "ready"}]
        out, said = [], m.get("serverContent") or {}
        if said.get("interrupted"):
            out.append({"t": "stop"})
        for role, field in (("user", "inputTranscription"), ("assistant", "outputTranscription")):
            if (said.get(field) or {}).get("text"):
                out.append({"t": "hear", "role": role, "text": said[field]["text"]})
        out += [base64.b64decode(p["inlineData"]["data"]) for p in (said.get("modelTurn") or {}).get("parts") or [] if p.get("inlineData")]
        out += [{"t": "review", "id": c["id"]} for c in (m.get("toolCall") or {}).get("functionCalls") or []]
        if "goAway" in m:
            out.append({"t": "end", "text": "The live session reached its time limit. Start voice again to carry on."})
        return out


async def _pass(got: dict, model, talk) -> bool:
    """Hand one message from the page to the model. True: the page asks to pause."""
    if got.get("bytes"):
        await model.send(json.dumps(talk.sound(got["bytes"][:RATE * 4])))
        return False
    try:
        m = json.loads(got.get("text") or "")
        if m.get("sleep"):
            return True
        sends = talk.result(str(m["id"]), str(m["result"])[:4000]) if "result" in m else talk.note(str(m["note"])[:6000], bool(m.get("speak")))
    except (ValueError, KeyError, TypeError, AttributeError):
        return False
    for s in sends:
        await model.send(json.dumps(s))
    return False


async def _up(page: WebSocket, model, talk, ready: asyncio.Event, held: List[dict]) -> bool:
    """True when the page asked to pause, False when it has gone."""
    await ready.wait()
    for got in held:
        await _pass(got, model, talk)
    while True:
        got = await page.receive()
        if got["type"] == "websocket.disconnect":
            return False
        if await _pass(got, model, talk):
            return True


async def _down(page: WebSocket, model, talk, ready: asyncio.Event, heard: List[list]) -> None:
    async for raw in model:
        for out in talk.read(json.loads(raw)):
            if isinstance(out, bytes):
                await page.send_bytes(out)
            elif "t" in out:
                if out["t"] == "ready":
                    ready.set()
                elif out["t"] == "hear" and heard and heard[-1][0] == out["role"]:
                    heard[-1][1] += out["text"]
                elif out["t"] == "hear":
                    heard.append([out["role"], out["text"]])
                await page.send_json(out)
            else:
                await model.send(json.dumps(out))


async def _asleep(page: WebSocket) -> Optional[List[dict]]:
    """Wait, without a provider, for something that needs one -> the messages to give it first, or None when the page has gone."""
    notes: List[dict] = []
    while True:
        got = await page.receive()
        if got["type"] == "websocket.disconnect":
            return None
        if got.get("bytes"):
            return [*notes, got]
        try:
            m = json.loads(got.get("text") or "")
            if "note" in m:
                notes = [*notes[-5:], got]
                if m.get("speak"):
                    return notes
        except (ValueError, TypeError, AttributeError):
            continue


def _again(rules: str, heard: List[list]) -> str:
    """The rules for a model that takes over after a pause, with what was said on this call."""
    said = "\n".join(f"{'Candidate' if role == 'user' else 'You'}: {text.strip()[:1500]}" for role, text in heard[-40:])
    return f"{rules}\n\nEARLIER ON THIS CALL\n{said}\n\nThe candidate worked quietly for a while. Do not greet them again: answer what they say now and carry on from there."


async def live(page: WebSocket) -> None:
    t = _tickets.pop(page.query_params.get("ticket", ""), None)
    if not t or time.time() - t["at"] > 60:
        return await page.close(4401)
    await page.accept()
    before = _on_call.get(t["uid"])
    _on_call[t["uid"]] = page
    why = "The live session ended."
    try:
        if before:
            await before.close(4409)
        rules, heard, held, until = t["rules"], [], [], time.time() + LONGEST
        while held is not None:
            talk, ready, slept = (Gemini if t["provider"] == "gemini" else Realtime)(t), asyncio.Event(), False
            async with websockets.connect(talk.url, additional_headers=talk.headers, max_size=2 ** 23, open_timeout=15) as model:
                for s in talk.setup():
                    await model.send(json.dumps(s))
                jobs = [asyncio.create_task(_up(page, model, talk, ready, held)), asyncio.create_task(_down(page, model, talk, ready, heard))]
                try:
                    await asyncio.wait(jobs, timeout=max(0, until - time.time()), return_when=asyncio.FIRST_COMPLETED)
                finally:
                    for j in jobs:
                        j.cancel()
                    results = await asyncio.gather(*jobs, return_exceptions=True)
                if model.close_code in (1007, 1008):  # how Gemini turns down a key, a model or a setup it does not like
                    why = voice.refusal(t["provider"], 400)
                for e in results:
                    if isinstance(e, Exception) and not isinstance(e, (websockets.ConnectionClosed, WebSocketDisconnect, RuntimeError)):
                        logging.warning("live voice (%s) stopped: %s", t["provider"], type(e).__name__)
                slept = results[0] is True
            if not slept:
                break
            held = await asyncio.wait_for(_asleep(page), max(0, until - time.time()))
            t = {**t, "rules": _again(rules, heard), "greet": ""}
    except websockets.InvalidStatus as e:
        why = voice.refusal(t["provider"], e.response.status_code, t["key"], t["model"])
    except (OSError, asyncio.TimeoutError, websockets.WebSocketException, RuntimeError) as e:  # never the text: the address can hold the key
        logging.warning("live voice (%s) failed: %s", t["provider"], type(e).__name__)
        why = f"{voice.name(t['provider'])} could not be reached. Check your connection and try again."
    finally:
        if _on_call.get(t["uid"]) is page:
            del _on_call[t["uid"]]
        try:
            await page.send_json({"t": "end", "text": why})
            await page.close()
        except (RuntimeError, WebSocketDisconnect):
            pass  # the page has gone


routes = [WebSocketRoute("/voice/live", live)]
