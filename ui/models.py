"""Models tab: which model runs each interview type, and how often old problems come back."""

import html

import gradio as gr

from api import db, keys, models, users
from api.models import Router
from resources.data import interview_types
from utils.errors import APIError


def test_model(router: Router, spec: str) -> tuple[bool, str]:
    """(worked, message). Never raises: whatever goes wrong, the person who pressed Test gets told."""
    if not spec:
        return False, "Pick a model first."
    if models.to_spec(spec) == models.SAME:
        return True, "Grading will use each interview's own model."
    try:
        router.get(spec)
        return True, f"{models.label(models.to_spec(spec))} is reachable."
    except APIError as e:
        return False, f"Not reachable: {e}"
    except Exception as e:  # a slow or odd answer from the model server is still an answer
        return False, f"Not reachable: {type(e).__name__}: {str(e)[:200]}"


def say(text: str, kind: str = "") -> str:
    return f'<p class="{kind}">{html.escape(text)}</p>' if text else ""


def keys_html(uid) -> str:
    saved = keys.saved(uid) if uid else []
    if not saved:
        return '<p class="muted">No key saved. Everything except the AI features works without one.</p>'
    return "".join(f'<p><b>{models.CLOUD[k["provider"]][0]}</b> ····{html.escape(k["tail"])} '
                   f'{"saved" if k["ok"] else "can no longer be read: add it again"}</p>' for k in saved if k["provider"] in models.CLOUD)


def save_key(router: Router, provider: str, key: str):
    """(message, ok). The key is tried once with the provider; a key that fails is not kept."""
    uid = users.current.get()
    if not uid:
        return "Sign in first.", False
    if provider not in models.CLOUD:
        return "Pick a provider.", False
    before = keys.get(uid, provider)
    try:
        keys.save(uid, provider, key)
    except APIError as e:
        return str(e), False
    ok, message = test_model(router, f"{provider}:{models.CLOUD[provider][4][0]}")
    if ok:
        return f"Saved. {message}", True
    keys.save(uid, provider, before) if before else keys.remove(uid, provider)
    return f"Not saved. {message}", False


def get_models_ui(router: Router) -> None:
    own_keys = not keys.self_host()
    with gr.Tab("Models") as tab:
        where = ("Cloud models appear once you have saved your own API key below." if own_keys
                 else "Local models come from Ollama or LM Studio; cloud models appear once their API key is in <code>.env</code>.")
        gr.HTML(f'<div class="page"><div class="page-head"><h1>Models</h1><p>Changes save immediately and apply to the next interview. {where}</p></div></div>')
        with gr.Column(elem_id="models_page"):
            status = gr.HTML(elem_id="models_status")
            dropdowns = []
            if own_keys:
                with gr.Group(elem_classes=["settings-card"]):
                    gr.Markdown("#### Your API keys\nAI feedback, the interviewer and generated problems run on your own key, billed to you by the provider. "
                                "It is stored encrypted and never shown again. Set a spend limit at the provider, and remove the key here whenever you like.")
                    key_list = gr.HTML(elem_id="key_list")
                    with gr.Row(equal_height=True, elem_classes=["model-row"]):
                        provider = gr.Dropdown([(v[0], k) for k, v in models.CLOUD.items()], value="openai", show_label=False, container=False, min_width=160)
                        key_box = gr.Textbox(type="password", placeholder="Paste your API key", show_label=False, container=False, scale=2, min_width=220)
                        save_btn = gr.Button("Save key", size="sm", variant="primary", scale=0, min_width=100)
                        remove_btn = gr.Button("Remove", size="sm", scale=0, min_width=90)

            def row(label: str, type_: str) -> None:
                with gr.Row(equal_height=True, elem_classes=["model-row"]):
                    gr.Markdown(label)
                    dd = gr.Dropdown(show_label=False, container=False, choices=[], value=None, allow_custom_value=True, scale=2, min_width=260)
                    test = gr.Button("Test", size="sm", scale=0, min_width=80)

                def save(spec):
                    if not spec:
                        return ""
                    spec = models.to_spec(spec)
                    db.set_setting(f"model.{type_}", spec)
                    return say(f"Saved: {models.label(spec)}", "ok")

                dd.input(save, inputs=[dd], outputs=[status])

                def check(spec):
                    ok, message = test_model(router, spec)
                    (gr.Info if ok else gr.Warning)(message, duration=6)  # a toast, so it is seen wherever the page is scrolled to
                    return say(message, "ok" if ok else "bad")

                test.click(check, inputs=[dd], outputs=[status])
                dropdowns.append(dd)

            with gr.Group(elem_classes=["settings-card"]):
                gr.Markdown("#### Interviewer\nWrites the problem and runs the interview.")
                for label, type_ in interview_types:
                    row(label, type_)
                agentic = gr.Checkbox(label="Agentic interviewer: it can run your tests, read your submission verdicts, check the clock and keep its own notes before it replies. "
                                      "Works with Anthropic, OpenAI, Gemini, DeepSeek and OpenRouter models; local models keep the plain chat.")
                agentic.input(lambda v: db.set_setting("agent.enabled", "1" if v else "0"), inputs=[agentic])
            with gr.Group(elem_classes=["settings-card"]):
                gr.Markdown("#### Timed LLD assistant\nReplaces the interviewer in a timed LLD simulation. It only explains the problem and shows small language examples, so a small local model is enough.")
                row("LLD simulation", "lld_sim")
            with gr.Group(elem_classes=["settings-card"]):
                gr.Markdown("#### Grader\nWrites the debrief and the score. A strong cloud model grades more honestly than a small local one.")
                row("All interview types", "grading")
            with gr.Group(elem_classes=["settings-card"]):
                gr.Markdown("#### Revision\nHow often a random interview brings back a problem you have already done. Low scores come back first.")
                chance = gr.Slider(0, 100, step=5, label="Chance (%)")
                chance.release(lambda v: db.set_setting("revision_chance", int(v)), inputs=[chance])

        def load():
            choices = models.choices()
            known = {s for _, s in choices}
            out = []
            for type_ in [t for _, t in interview_types] + ["lld_sim"]:
                current = models.assigned(type_)
                extra = [] if current in known else [(models.label(current), current)]
                out.append(gr.update(choices=choices + extra, value=current))
            grading = models.to_spec(db.get_setting("model.grading", "")) or models.grader_for(models.SAME)
            options = [(models.label(models.SAME), models.SAME)] + choices
            if grading not in {s for _, s in options}:
                options.append((models.label(grading), grading))
            out.append(gr.update(choices=options, value=grading))
            return out + [float(db.get_setting("revision_chance", "20")), db.get_setting("agent.enabled", "1") == "1"]

        shown = tab.select(load, outputs=dropdowns + [chance, agentic])
        if own_keys:
            def add(name, key):
                message, ok = save_key(router, name, key)
                (gr.Info if ok else gr.Warning)(message, duration=8)
                return "", keys_html(users.current.get())  # the key never stays in the page

            def drop(name):
                if users.current.get():
                    keys.remove(users.current.get(), name)
                return keys_html(users.current.get())

            shown.then(lambda: keys_html(users.current.get()), outputs=[key_list])
            save_btn.click(add, inputs=[provider, key_box], outputs=[key_box, key_list]).then(load, outputs=dropdowns + [chance, agentic])
            remove_btn.click(drop, inputs=[provider], outputs=[key_list]).then(load, outputs=dropdowns + [chance, agentic])
