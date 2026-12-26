"""The introduction before a graded interview, on a real server: its page over HTTP, as a browser tab uses it, and a small model that answers."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from gradio_client import Client

from tests.e2e.harness import Server, browser, sign_in

WELCOME = "Hi, I'm Pip, and I'll be your interviewer today. Before we start, tell me a little about yourself."


class Answers(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers["content-length"]))
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.end_headers()
        for choice in ({"delta": {"content": "Payments, nice. What was fun lately?"}, "finish_reason": None}, {"delta": {}, "finish_reason": "stop"}):
            self.wfile.write(f"data: {json.dumps({'choices': [{'index': 0, **choice}]})}\n\n".encode())
        self.wfile.write(b"data: [DONE]\n\n")


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    model = ThreadingHTTPServer(("127.0.0.1", 0), Answers)
    threading.Thread(target=model.serve_forever, daemon=True).start()
    s = Server(tmp_path_factory.mktemp("intro"), "e")
    s.env_file = s.data / "model.env"
    s.env_file.write_text(f"LLM_TYPE=OPENAI_API\nLLM_URL=http://127.0.0.1:{model.server_port}/v1\nLLM_NAME=stand-in\nLLM_KEY=none\nSELF_HOST=true\n")
    s.add_user("e@example.test")
    try:
        yield s.start().wait()
    finally:
        s.stop()
        model.shutdown()


class Tab:
    """One browser tab: what its boxes hold, and a button pressed with everything that follows from it."""

    def __init__(self, server, email="e@example.test"):
        with browser() as c:
            sign_in(c, server, email)
            cookies = "; ".join(f"{x.name}={x.value}" for x in c.cookies.jar)
        self.client = Client(server.url, headers={"cookie": cookies}, verbose=False, download_files=False, _skip_components=False)
        self.events = self.client.config["dependencies"]
        self.parts = {p["id"]: p for p in self.client.config["components"]}
        self.names = {p["props"].get("elem_id") or p["props"].get("label"): i for i, p in self.parts.items()}

    def __getitem__(self, name):
        return self.parts[self.names[name]]["props"].get("value")

    def press(self, button, **boxes):
        for name, value in boxes.items():
            self.parts[self.names[name]]["props"]["value"] = value
        todo = [e for e in self.events if [self.names[button], "click"] in [list(t) for t in e["targets"]]]
        while todo:
            event = todo.pop(0)
            if not event["backend_fn"]:
                continue
            out = self.client.predict(*[self.parts[i]["props"].get("value") for i in event["inputs"]], fn_index=event["id"])
            for i, new in zip(event["outputs"], out if len(event["outputs"]) > 1 else [out]):
                if not (isinstance(new, dict) and new.get("__type__") == "update"):
                    self.parts[i]["props"]["value"] = new
                elif "value" in new:
                    self.parts[i]["props"]["value"] = new["value"]
            todo += [e for e in self.events if e.get("trigger_after") == event["id"] and not e.get("trigger_only_on_failure")]


def test_the_clock_starts_after_the_introduction_and_a_reload_returns_to_it(server):
    page = Tab(server)
    page.press("start_btn", interview_type_select="ade", conduct="off", ade_role="Backend Developer")
    assert page["intro_state"] == "open" and page["deadline"] == "" and WELCOME in page["intro_box"]
    page.press("send_btn", msg="I build payments.")
    assert "What was fun lately?" in str(page["chat"]) and page["deadline"] == ""

    again = Tab(server)  # the page is loaded anew
    again.press("practice_bridge_go", practice_bridge=json.dumps({"resume": page["attempt_ref"], "t": "1"}))
    assert again["intro_state"] == "open" and again["deadline"] == "" and "What was fun lately?" in str(again["chat"])
    again.press("intro_go")
    assert again["intro_state"] == "" and 0 < float(again["deadline"]) - time.time() <= 12 * 60 + 5
    assert "I build payments" not in str(again["chat"])  # the interview has its own chat

    last = Tab(server)
    last.press("practice_bridge_go", practice_bridge=json.dumps({"resume": page["attempt_ref"], "t": "2"}))
    assert last["intro_state"] == "" and last["intro_box"] == "" and last["deadline"] == again["deadline"]
