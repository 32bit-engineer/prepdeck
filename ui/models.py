"""Models tab: which model runs each interview type, and how often old problems come back."""

import html
import json
import re
from functools import partial

import gradio as gr

from api import ade, db, keys, models, netguard, users
from api.models import Router
from resources.data import interview_types
from ui.progress import NAMES
from utils.errors import APIError
from utils.ui import FAILED, box


def here(err: APIError) -> str:
    """The message, without sending someone to the page they are on."""
    return str(err).replace(models.NEED_KEY, "Save your own API key under Connections first.")


def test_model(router: Router, spec: str) -> tuple[bool, str]:
    """(worked, message). Never raises: whatever goes wrong, the person who pressed Test gets told."""
    if not spec:
        return False, "Pick a model first."
    if models.to_spec(spec) == models.SAME:
        return True, "This will use each interview's own model."
    try:
        router.get(spec, retest=True)
        return True, f"{models.label(models.to_spec(spec))} works."
    except APIError as e:
        return False, here(e)
    except Exception as e:  # a slow or odd answer from the model server is still an answer
        return False, f"It did not answer: {type(e).__name__}: {str(e)[:200]}"


def providers(uid) -> list:
    """The provider tiles: a name, and on the second line whether your key is saved."""
    mine = {k["provider"]: f"Key ····{k['tail']} saved" if k["ok"] else "Key unreadable, add it again" for k in (keys.saved(uid) if uid else [])}
    return [(f"{v[0]}\n{mine.get(k, 'No key yet')}", k) for k, v in models.CLOUD.items()]


def save_key(router: Router, provider: str, key: str):
    """(message, ok). The key is tried once with the provider; a key that fails is not kept."""
    uid = users.current.get()
    if not uid:
        return "Sign in first.", False
    if provider not in models.CLOUD:
        return "Pick a provider.", False
    before = keys.get(uid, provider)
    try:
        added = keys.save(uid, provider, key)
    except APIError as e:
        return str(e), False
    ok, message = test_model(router, f"{provider}:{models.CLOUD[provider][4][0]}")
    if ok:
        return f"Saved. {message}", True
    keys.save(uid, provider, before) if before else keys.remove(uid, provider, added)
    return f"Not saved. {message}", False


def discover(url: str, key: str, headers: dict) -> list:
    """The model names a server lists at /models, or [] when it does not say."""
    try:
        with netguard.client(6) as c:
            r = c.get(url + "/models", headers={**({"Authorization": f"Bearer {key}"} if key else {}), **headers})
            r.raise_for_status()
            return sorted(n for n in (m["id"] for m in r.json()["data"]) if not models.NOT_CHAT.search(n))[:100]
    except Exception:
        return []


def save_server(router: Router, url: str, key: str, headers: str, names: str):
    """(message, ok). The server is tried once, and a server that fails is not kept."""
    uid = users.current.get()
    if not uid or users.is_guest(uid):
        return "Sign in first.", False
    key = (key or "").strip()
    try:
        url, extra = netguard.check_url(url), netguard.check_headers(headers)
        if key and (len(key) > 400 or not key.isascii() or any(c.isspace() for c in key)):
            raise APIError("That does not look like an API key.")
    except APIError as e:
        return str(e), False
    wanted = [n for n in re.split(r"[,\n]", names or "") if n.strip()]
    wanted = [n.strip() for n in wanted][:50] or discover(url, key, extra)
    if not wanted or any(not re.fullmatch(r"[\w./:@-]{1,120}", n) for n in wanted):
        return "Type the model names this server runs, separated by commas. It did not list them itself.", False
    before = keys.custom(uid)
    added = keys.save_custom(uid, {"url": url, "key": key, "headers": extra, "models": wanted})
    ok, message = test_model(router, f"{keys.CUSTOM}:{wanted[0]}")
    if ok:
        return f"Saved. {message}", True
    keys.save_custom(uid, before) if before else keys.remove(uid, keys.CUSTOM, added)
    return f"Not saved. {message}", False


def server_note(uid) -> str:
    s = keys.custom(uid) if uid else {}
    if not s.get("url"):
        return "No server saved yet."
    return f"Saved: {html.escape(s['url'])} · {len(s.get('models') or [])} model(s)" + (f" · {len(s.get('headers') or {})} extra header(s)" if s.get("headers") else "")


def stored(type_: str) -> str:
    """The model in use for this role, as the boxes show it."""
    if type_ == "grading":
        return models.to_spec(db.get_setting("model.grading", "")) or models.grader_for(models.SAME)
    if type_ == "writer":
        return models.to_spec(db.get_setting("model.writer", "")) or models.SAME
    return models.assigned(type_)


def shared() -> str | None:
    """The model every kind of interview uses, or None when they differ."""
    used = {stored(t) for _, t in interview_types}
    return used.pop() if len(used) == 1 else None


def get_models_ui(router: Router) -> None:
    own_keys = not keys.self_host()
    with gr.Tab("Models") as tab:
        where = ("Cloud models appear once you have saved your own API key under Connections." if own_keys
                 else "Local models come from Ollama or LM Studio; cloud models appear once their API key is in the server settings (<code>.env</code>).")
        gr.HTML(f'<div class="page"><div class="page-head"><h1>Models</h1><p>Changes save immediately and apply to the next interview. {where}</p></div></div>')
        failed = gr.HTML(FAILED)
        with gr.Column(elem_id="models_page", elem_classes=["off"]) as body:  # empty boxes are not your settings
            dropdowns = []
            if own_keys:
                side = gr.Radio(["Interviews", "Connections"], value="Interviews", interactive=True, show_label=False, container=False, elem_classes=["segmented"], elem_id="models_side")  # style.css shows one of the two
                with gr.Column(elem_id="models_connections"):
                    with gr.Row(elem_classes=["model-pair"]):
                        with gr.Column(min_width=0):
                            with gr.Group(elem_classes=["settings-card"]):
                                gr.Markdown("#### Your keys\nPick a provider, then paste your key. Everything the AI does here runs on it, and the provider bills you, so set a spend limit there. "
                                            "The key is stored encrypted and never shown again.")
                                provider = gr.Radio(providers(None), value=None, show_label=False, container=False, elem_id="provider_pick")
                                with gr.Row(equal_height=True, elem_classes=["model-row"]):
                                    key_box = gr.Textbox(type="password", placeholder="Paste your API key", show_label=False, container=False, scale=2, min_width=220)
                                    save_btn = gr.Button("Save key", size="sm", variant="primary", scale=0, min_width=100, interactive=False)
                                    remove_btn = gr.Button("Remove", size="sm", scale=0, min_width=90, interactive=False)
                                asked = gr.State(("", 0))  # the provider, and when its key was added
                                with gr.Column(elem_classes=["off"], elem_id="key_question") as confirm:
                                    question = gr.Markdown()
                                    with gr.Row(elem_classes=["button-row"]):
                                        yes_btn = gr.Button("Remove key", size="sm", variant="stop", scale=0, min_width=120)
                                        no_btn = gr.Button("Cancel", size="sm", scale=0, min_width=90)

                            with gr.Group(elem_classes=["settings-card"]):
                                gr.Markdown("#### Models you can use\nEvery model your keys offer is on. To avoid picking one by mistake, for example an expensive one, add it to its provider's box: it is then turned off for every interview.")
                                with gr.Column(elem_classes=["off-grid"]):
                                    hide = {p: gr.Dropdown(label=f"{models.NAMES[p][0]}: turned off", multiselect=True, filterable=True, choices=[], value=[], visible=False, elem_classes=["model-off"],
                                                              info="All on", container=True) for p in (*models.CLOUD, models.CUSTOM)}
                                no_models = gr.Markdown("Add a key above, and the models it offers are listed here.", elem_classes=["muted-note"])
                        with gr.Group(elem_classes=["settings-card"]):
                            gr.Markdown("#### Your own server\nAny server that speaks the OpenAI chat API. It needs a public https address: a private network cannot be reached from here. Its key and headers are stored encrypted too.")
                            server_url = gr.Textbox(label="Address", placeholder="https://models.example.com/v1", max_lines=1)
                            server_key = gr.Textbox(label="API key (if it needs one)", type="password", max_lines=1)
                            server_headers = gr.Textbox(label="Extra headers (one per line, Name: value)", placeholder="x-api-key: ...", lines=2)
                            server_models = gr.Textbox(label="Model names (optional, separated by commas)", placeholder="Left empty, the server is asked for its list", max_lines=1)
                            with gr.Row(elem_classes=["button-row"]):
                                server_save = gr.Button("Test and save server", size="sm", variant="primary", scale=0, min_width=160, interactive=False)
                                server_remove = gr.Button("Remove server", size="sm", scale=0, min_width=130, interactive=False, elem_id="server_remove")  # ask.js asks first
                            server_status = gr.Markdown(server_note(None))

            def check(spec):
                ok, message = test_model(router, spec)
                (gr.Info if ok else gr.Warning)(html.escape(message), duration=4 if ok else 8)
                return gr.update(elem_classes=["test-btn", "ok" if ok else "bad"])

            def try_model(button, box):
                """Ring while the model answers, then a tick or a cross for a moment, then the word again."""
                (button.click(check, inputs=[box], outputs=[button])
                       .then(None, js="() => new Promise((done) => setTimeout(done, 2500))")
                       .then(lambda: gr.update(elem_classes=["test-btn"]), outputs=[button]))

            def tile(label: str, type_: str, note: str = ""):
                """One job: what it is, its model, and a button that tries the model."""
                with gr.Column(elem_classes=["role-card", f"for-{type_}"], min_width=0):
                    gr.HTML(f'<div class="role-name role-{type_}"><i aria-hidden="true"></i>{html.escape(label)}</div>{f"<p>{html.escape(note)}</p>" if note else ""}')
                    with gr.Row():
                        return (gr.Dropdown(label=f"Model for {label}", show_label=False, container=False, choices=[], value=None, allow_custom_value=True, scale=2, min_width=0),
                                gr.Button("Test", size="sm", scale=0, min_width=56, elem_classes=["test-btn"]))

            def row(label: str, type_: str, note: str = "") -> None:
                dd, test = tile(label, type_, note)

                def save(spec):
                    """Keep a choice that can work; otherwise say why and show the stored one again. Also: what the tile for all interviews shows."""
                    if not spec:
                        return gr.update(value=stored(type_)), gr.skip()
                    spec = models.to_spec(spec)
                    try:
                        models.check(spec, grading=type_ in ("grading", "writer"))
                    except APIError as e:
                        gr.Warning(html.escape(here(e)), duration=8)
                        return gr.update(value=stored(type_)), gr.skip()
                    db.set_setting(f"model.{type_}", spec)
                    gr.Info(html.escape(f"Saved: {models.label(spec)}"), duration=4)
                    return gr.update(), shared()

                dd.input(save, inputs=[dd], outputs=[dd, every])

                try_model(test, dd)
                dropdowns.append(dd)

            def save_all(spec):
                """The same model for every kind of interview: all of them, or none when it cannot be used."""
                if not spec:
                    return shared(), *[gr.skip()] * len(interview_types)
                spec = models.to_spec(spec)
                try:
                    models.check(spec, grading=False)
                except APIError as e:
                    gr.Warning(html.escape(here(e)), duration=8)
                    return shared(), *[gr.skip()] * len(interview_types)
                with db.transaction():
                    for _, type_ in interview_types:
                        db.set_setting(f"model.{type_}", spec)
                gr.Info(html.escape(f"Saved for every interview: {models.label(spec)}"), duration=4)
                return gr.skip(), *[spec] * len(interview_types)

            with gr.Column(elem_id="models_jobs"):
                with gr.Row(elem_classes=["model-pair"]):
                    with gr.Group(elem_classes=["settings-card"]):
                        gr.Markdown("#### Interviewers\nOne model for every interview, or one for each kind.")
                        with gr.Column(elem_classes=["role-grid"]):
                            every, every_test = tile("Every interview", "all", "Sets all eight. Empty while they differ.")
                            try_model(every_test, every)
                            for label, type_ in interview_types:
                                row(NAMES.get(type_, label), type_, "Also the coding agent, if you choose it. That needs a strong cloud model." if type_ == "ade" and ade.agent_on() else "")
                        every.input(save_all, inputs=[every], outputs=[every, *dropdowns])
                    with gr.Group(elem_classes=["settings-card"]):
                        gr.Markdown("#### Behind the scenes\nJobs done by a model that is not talking to you.")
                        with gr.Column(elem_classes=["role-grid"]):
                            row("Timed simulation", "lld_sim", "The limited assistant of a timed low-level design and of Build with AI. A small model is enough.")
                            row("Grader", "grading", "Writes the feedback and the score. A strong model grades more honestly.")
                            row("Problem writer", "writer", "Writes the problem when you ask to be surprised with a new one. A strong model makes fewer mistakes.")
                with gr.Column(elem_classes=["pref-grid"]):
                    with gr.Group(elem_classes=["settings-card"]):
                        gr.Markdown("#### Tools")
                        agentic = gr.Checkbox(label="Interviewer can use tools", info="It runs your tests, reads your verdicts, checks the clock and keeps notes before it replies. Cloud models only; local models keep the plain chat.", elem_id="agentic")
                        agentic.input(lambda v: db.set_setting("agent.enabled", "1" if v else "0"), inputs=[agentic])
                        remembers = gr.Checkbox(label="Interviewer remembers what you missed", info="Mistakes from your graded interviews are told to the interviewer next time, on the same topic, so it knows what to probe. They never change your grade. Delete them from Profile, Reset.", elem_id="remembers")
                        remembers.input(lambda v: db.set_setting("memory.on", "1" if v else "0"), inputs=[remembers])
                    with gr.Group(elem_classes=["settings-card"]):
                        gr.Markdown("#### Voice")
                        keep = gr.Checkbox(label="Start voice without asking", info="Talk uses your last voice choice straight away, so stopping the call by mistake costs nothing to undo.", elem_id="voice_keep")
                        keep.input(lambda v: db.set_setting("voice.keep", "1" if v else "0"), inputs=[keep])
                        gr.HTML('<div id="voice_looks"></div>')  # filled by voice.js with the previews of voice-look.js
                    with gr.Group(elem_classes=["settings-card"]):
                        gr.Markdown("#### Revision\nHow often a random interview brings back a problem you have done. Low scores come first.")
                        chance = gr.Slider(0, 100, step=1, label="Chance (%)")
                        chance.release(lambda v: db.set_setting("revision_chance", int(v)), inputs=[chance], js="(v) => Math.min(100, Math.max(0, Math.round(v)))")  # the box corrects a number that is too big, but sends it as typed

        def tiles():
            return gr.update(choices=providers(None if users.is_guest() else users.current.get()))

        def load():
            choices = models.choices()
            known = {s for _, s in choices}
            blocked = [(l, s) for l, s in models.unavailable() if s not in known]  # shown, but refused with the reason when chosen

            def with_current(spec):
                """What can be chosen, and the one in use when it is not among them."""
                return choices + ([] if spec in known or not spec else [(models.label(spec), spec)]) + [b for b in blocked if b[1] != spec]
            out = []
            for type_ in [t for _, t in interview_types] + ["lld_sim"]:
                current = stored(type_)
                out.append(gr.update(choices=with_current(current), value=current))
            grading = stored("grading")
            options = [(models.label(models.SAME), models.SAME)] + choices
            if grading not in {s for _, s in options}:
                options.append((models.label(grading), grading))
            out.append(gr.update(choices=options, value=grading))
            writer = stored("writer")
            out.append(gr.update(choices=options if writer in {s for _, s in options} else options + [(models.label(writer), writer)], value=writer))
            extras = []
            if own_keys:
                mine, hidden = models.my_providers(), models.off()
                lists = []
                for p in hide:
                    names = models.available(p) if p in mine else []
                    specs = [f"{p}:{m}" for m in names]
                    off_here = [s for s in specs if s in hidden]
                    lists.append(gr.update(visible=bool(specs), choices=[(m, f"{p}:{m}") for m in names], value=off_here,
                                           info=f"{len(specs) - len(off_here)} of {len(specs)} on" + ("" if off_here else ". Type to search the list.")))
                uid = users.current.get()
                extras = [*lists, gr.update(visible=not any(u["visible"] for u in lists)), server_note(uid), gr.update(interactive=bool(uid and keys.custom(uid).get("url"))), tiles()]
            return out + [float(db.get_setting("revision_chance", "20")), db.get_setting("agent.enabled", "1") == "1", db.get_setting("memory.on", "1") == "1", db.get_setting("voice.keep", "0") == "1",
                          gr.update(choices=with_current(shared()), value=shared())] + extras

        view = dropdowns + [chance, agentic, remembers, keep, every] + ([*hide.values(), no_models, server_status, server_remove, provider] if own_keys else [])
        tab.select(lambda: (*load(), "", box(True)), outputs=[*view, failed, body])
        if own_keys:  # nothing works without a key, so that side comes first until there is one
            tab.select(lambda: gr.update() if models.my_providers() else "Connections", outputs=[side], show_progress="hidden")
        if own_keys:
            def add(name, key):
                message, ok = save_key(router, name, key)
                (gr.Info if ok else gr.Warning)(message, duration=4 if ok else 8)
                return "" if name else gr.update(), tiles()  # the key never stays in the page; without a provider there is nothing to try it with yet

            def has_key(name):
                uid = users.current.get()
                return gr.update(interactive=not users.is_guest(uid) and any(k["provider"] == name for k in keys.saved(uid)))

            def ask(name):
                added = next((k["added"] for k in keys.saved(users.current.get()) if k["provider"] == name), 0)
                return f"Remove your {models.CLOUD[name][0]} key? It cannot be shown again, so you would have to get it from the provider.", box(True), (name, added)

            def drop(asked):
                name, added = asked
                gone = keys.remove(users.current.get(), name, added)
                (gr.Info if gone else gr.Warning)(f"{models.CLOUD[name][0]} key removed." if gone else "That key was changed or removed in another tab, so nothing was removed.", duration=4 if gone else 8)
                return tiles(), box()

            def ready(name, key):
                return gr.update(interactive=bool(name and key and key.strip()))

            def turn(p, chosen):
                """What is turned off for this provider is exactly what is in its box; the other providers' choices stay as they are."""
                here = {f"{p}:{m}" for m in models.available(p)}
                with db.transaction():  # read and written in one step: another tab may change another provider
                    db.set_setting("models.off", json.dumps(sorted((models.off() - here) | set(chosen or []))))

            def add_server(url, key, headers, names):
                message, ok = save_server(router, url, key, headers, names)
                (gr.Info if ok else gr.Warning)(html.escape(message), duration=4 if ok else 10)
                return ("", "", "", "") if ok else (url, key, headers, names)

            def drop_server():
                uid = users.current.get()
                added = next((k["added"] for k in keys.saved(uid) if k["provider"] == keys.CUSTOM), 0) if uid else 0
                gone = bool(added) and keys.remove(uid, keys.CUSTOM, added)
                (gr.Info if gone else gr.Warning)("Server removed." if gone else "There was no server to remove.", duration=4)

            for p, box_ in hide.items():
                box_.input(partial(turn, p), inputs=[box_], show_progress="hidden").then(load, outputs=view)
            server_url.change(lambda u: gr.update(interactive=bool(u and u.strip())), inputs=[server_url], outputs=[server_save], show_progress="hidden")
            server_save.click(add_server, inputs=[server_url, server_key, server_headers, server_models], outputs=[server_url, server_key, server_headers, server_models]).then(load, outputs=view)
            server_remove.click(drop_server).then(load, outputs=view)
            # in the browser, not a round trip to the server: pasting, autofill and a slow server all enable it at once
            gr.on([provider.change, key_box.input, key_box.change, key_box.blur], fn=None, inputs=[provider, key_box], outputs=[save_btn], queue=False, show_progress="hidden",
                  js="(name, key) => ({ __type__: 'update', interactive: !!(name && key && key.trim()) })")
            save_btn.click(add, inputs=[provider, key_box], outputs=[key_box, provider]).then(load, outputs=view).then(has_key, inputs=[provider], outputs=[remove_btn]).then(ready, inputs=[provider, key_box], outputs=[save_btn])
            remove_btn.click(ask, inputs=[provider], outputs=[question, confirm, asked]).then(None, js="() => setTimeout(() => document.getElementById('key_question').scrollIntoView({ block: 'center' }), 100)")
            no_btn.click(lambda: box(), outputs=[confirm])
            yes_btn.click(drop, inputs=[asked], outputs=[provider, confirm]).then(load, outputs=view).then(has_key, inputs=[provider], outputs=[remove_btn])
            tab.select(has_key, inputs=[provider], outputs=[remove_btn], show_progress="hidden")
            provider.change(has_key, inputs=[provider], outputs=[remove_btn], show_progress="hidden")
            provider.input(lambda: box(), outputs=[confirm], queue=False)  # the question was about the other provider
