"""Models tab: which model runs each interview type, and how often old problems come back."""

import html

import gradio as gr

from api import db, models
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


def get_models_ui(router: Router) -> None:
    with gr.Tab("Models") as tab:
        gr.HTML('<div class="page"><div class="page-head"><h1>Models</h1><p>Changes save immediately and apply to the next interview. '
                'Local models come from Ollama or LM Studio; cloud models appear once their API key is in <code>.env</code>.</p></div></div>')
        with gr.Column(elem_id="models_page"):
            status = gr.HTML(elem_id="models_status")
            dropdowns = []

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

        tab.select(load, outputs=dropdowns + [chance, agentic])
