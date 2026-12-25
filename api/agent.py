"""Agentic interviewer: before it answers, the interviewer model may call tools to check what the candidate actually did
(run their tests, read the judge's verdicts, look at the clock) and to keep private notes for the grader."""

import json
import logging
from typing import Callable, Dict, Generator, List, Optional, Tuple

from api.llm import NOTES_MARK, SIM_MARK, bounded, reminder_for
from utils.errors import APIError

MAX_ROUNDS = 4  # model calls per candidate message; the last one is not allowed to call tools, so a reply always comes out
OUTPUT_CLIP = 1500
# Tool calling is reliable on these; small local models (Ollama, LM Studio) keep the plain chat.
PROVIDERS = {"anthropic", "openai", "openrouter", "gemini", "deepseek"}

RULES = """

You are an agent with tools. Use them to check facts, never to help:
- get_submissions: the platform's own verdicts on what they submitted. Trust it over your own reading of their code, and use it before you say code is right or wrong.
- run_tests: runs their current code on the test cases they can see. Use it when they claim it works or ask whether it passes. Never reveal expected values or the fix; say only whether it passed and, if not, give one input it really fails on and ask them to trace it.
- run_input (when you have it): runs their current code on one input and returns what really comes out. Use it before you state, accept or reject any result for an input; never do that arithmetic in your head. When their code is accepted, that is the right answer, and you may say it to correct a wrong one.
- time_left: use it to pace the interview; move them on or wrap up when time is short.
- take_note: record a private note for the final grading after each meaningful signal: the approach they stated, a wrong claim, a bug, a missed edge case, a hint you gave and how big it was. Use this instead of writing a #NOTES# section.
Call a tool only when the answer changes what you say next. Your reply to the candidate keeps to the length and style rules above, and it never mentions tools or notes."""

Tools = Dict[str, Tuple[str, Dict[str, str], Callable[..., str]]]  # name -> (description, {param: description}, function)


def usable(llm, chat_history: List[Dict[str, str]]) -> bool:
    """Tool use needs a provider that does it well, and the timed LLD assistant is deliberately limited, so it never gets tools."""
    return getattr(llm, "provider", "") in PROVIDERS and bool(chat_history) and SIM_MARK not in chat_history[0]["content"]


def specs(tools: Tools) -> List[dict]:
    return [{"name": name, "description": desc,
             "input_schema": {"type": "object", "properties": {p: {"type": "string", "description": d} for p, d in params.items()}, "required": list(params), "additionalProperties": False}}
            for name, (desc, params, _) in tools.items()]


def call(tools: Tools, name: str, args, clip: int = OUTPUT_CLIP) -> str:
    if name not in tools:
        return f"Unknown tool {name}."
    try:
        out = str(tools[name][2](**(args if isinstance(args, dict) else {})))
    except Exception as e:  # a failing tool must not end the interview: the model hears about it and carries on
        logging.warning(f"Interviewer tool {name} failed: {e}")
        return f"The tool failed: {e}"
    return out if len(out) <= clip else out[: clip // 2] + "\n[...]\n" + out[-clip // 2:]


def _anthropic(llm, messages, tools: Tools, max_tokens: int, rounds: int = MAX_ROUNDS, clip: int = OUTPUT_CLIP) -> Generator[str, None, None]:
    """The reply as pieces of text, with an empty piece after each round of tool calls."""
    kw = llm.build_anthropic_kwargs(messages, max_tokens)
    kw["tools"] = specs(tools)
    said = False
    for i in range(rounds):
        if i == rounds - 1:
            kw["tool_choice"] = {"type": "none"}
        with llm.client.messages.stream(**kw) as s:
            sep = "\n\n" if said else ""
            for text in s.text_stream:
                yield sep + text
                sep, said = "", True
            final = s.get_final_message()
            llm.ended(final.stop_reason)
        uses = [b for b in final.content if b.type == "tool_use"]
        if final.stop_reason != "tool_use" or not uses:
            return
        kw["messages"] = kw["messages"] + [
            {"role": "assistant", "content": final.content},  # thinking blocks go back unchanged
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": b.id, "content": call(tools, b.name, b.input, clip)} for b in uses]},
        ]
        yield ""


def _openai(llm, messages, tools: Tools, max_tokens: int, rounds: int = MAX_ROUNDS, clip: int = OUTPUT_CLIP) -> Generator[str, None, None]:
    kw = llm.build_openai_kwargs(messages, max_tokens)
    kw["tools"] = [{"type": "function", "function": {"name": s["name"], "description": s["description"], "parameters": s["input_schema"]}} for s in specs(tools)]
    said = False
    for i in range(rounds):
        if i == rounds - 1:
            kw["tool_choice"] = "none"
        choice = llm.client.chat.completions.create(**kw).choices[0]
        msg = choice.message
        if msg.content and msg.content.strip():
            yield ("\n\n" if said else "") + msg.content.strip()
            said = True
        if choice.finish_reason:
            llm.ended(choice.finish_reason)
        if not msg.tool_calls:
            return
        kw["messages"] = kw["messages"] + [{"role": "assistant", "content": msg.content or "", "tool_calls": [
            c.model_dump(exclude_none=True) for c in msg.tool_calls]}]  # whole: Gemini puts a thought signature in there and refuses the call without it
        for c in msg.tool_calls:
            try:
                args = json.loads(c.function.arguments or "{}")
            except ValueError:
                args = {}
            kw["messages"].append({"role": "tool", "tool_call_id": c.id, "content": call(tools, c.function.name, args, clip)})
        yield ""


def chat(llm, chat_history: List[Dict[str, str]], tools: Tools, code: Optional[str] = None) -> Generator[str, None, None]:
    """The interviewer's reply to the latest candidate message, as text chunks. Private notes come last, after #NOTES#, like in the plain chat."""
    messages = llm.compact_history(chat_history, code)
    messages[0] = {"role": "system", "content": messages[0]["content"] + RULES}
    if messages[-1]["role"] == "user":
        messages[-1] = {"role": "user", "content": messages[-1]["content"] + reminder_for(messages[0]["content"])}
    notes: List[str] = []

    def take_note(text: str) -> str:
        notes.append(" ".join(str(text).split()))
        return "Noted."

    tools = {**tools, "take_note": ("Record a private note for the final grading. The candidate never sees it.", {"text": "The note, one or two sentences."}, take_note)}
    run = _anthropic if llm.provider == "anthropic" else _openai
    spoke = False
    try:
        for chunk in bounded(lambda: run(llm, messages, tools, llm.max_tokens_chat)):
            spoke = spoke or bool(chunk.strip())
            if chunk:
                yield chunk
    except Exception as e:
        # a model that is slow or busy will be just as slow for the plain-chat retry, so that only follows other kinds of failure
        if spoke or (isinstance(e, APIError) and ("in time" in str(e) or "busy" in str(e))):
            raise
        logging.warning(f"Agent turn failed ({e}); answering without tools")
        yield from llm.chat(chat_history, code)
        return
    if not spoke:
        yield "Go on, I'm listening."
    if notes:
        yield f"\n{NOTES_MARK} " + " | ".join(notes)
