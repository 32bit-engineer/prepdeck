import logging
import os
from functools import partial
from pathlib import Path

import gradio as gr
from gradio import routes
from jinja2 import ChoiceLoader, DictLoader
from starlette.responses import JSONResponse
from starlette.routing import Route

from api.llm import LLMManager
from api.models import Router
from utils.config import Config
from utils.errors import hook_failures
from resources.prompts import prompts
from api import auth, bank, search, db, game, integrity, jobs, keys, lists, migrate, relay, sheet, voice
from ui.admin import get_admin_ui
from ui.achievements import get_achievements_ui
from ui.coding import get_problem_solving_ui, grade_stored
from ui.dashboard import get_dashboard_ui
from ui.history import get_history_ui
from ui.learn import get_learn_ui
from ui.saved import get_saved_ui
from ui.models import get_models_ui
from ui.nav import sidebar
from ui.plan import get_plan_ui
from ui import account
from ui.community import routes as community_routes
from ui.saved import routes as saved_routes
from ui.problems import get_problems_ui, routes as problem_routes
from ui.roadmap import routes as roadmap_routes
from ui.profile import get_profile_ui
from ui.progress import get_progress_ui
from ui.quiz import get_quiz_ui


def load_model():
    """The model set up in .env, or None when every user brings their own key (the server's keys are not used then)."""
    config = Config()
    db.ready()
    migrate.run()  # only with DB_MIGRATE=1. Here: .env is loaded, and nothing has used the database yet
    if keys.self_host():
        return LLMManager(config, prompts)
    done, lost = keys.rekey()  # after KEY_ENCRYPTION_KEYS changed, this moves every saved key to the newest one
    if done or lost:
        logging.info(f"saved API keys: {done} current, {lost} unreadable")
    return None


def look() -> dict:
    """The theme, styles and scripts of the page, as launch() takes them."""
    assets = Path(__file__).parent / "ui" / "assets"
    head = "".join(f"<script>{(assets / name).read_text()}</script>" for name in ("theme.js", "ask.js", "busy.js", "stepper.js", "roadmap.js", "layout.js", "routing.js", "palette.js", "stdlib.js", "symbols.js", "complete.js", "format.js", "cases.js", "editor.js", "timer.js", "bridge.js", "reader.js", "game.js", "lists.js", "mdbar.js", "voice-text.js", "voice-look.js", "intro.js", "voice.js", "auth.js", "draft.js", "integrity.js"))
    if os.getenv("DEV"):
        # refresh the page once dev.py has restarted the server (app_id changes per process)
        head += """<script>let appId; setInterval(() => fetch("/config").then(r => r.json()).then(c => {
            if (!c.app_id) return; if (appId && c.app_id !== appId) location.reload(); appId = c.app_id;
        }).catch(() => {}), 1500);</script>"""
    return {"theme": gr.themes.Base(primary_hue="blue", neutral_hue="zinc", radius_size="md", font=["IBM Plex Sans", "system-ui", "sans-serif"], font_mono=["IBM Plex Mono", "ui-monospace", "monospace"]), "css": (assets / "tokens.css").read_text() + (assets / "style.css").read_text(), "head": head}


LOADER = '<div class="load" role="status" data-on><b aria-hidden="true"><i></i><i></i><i></i></b><span>Loading</span></div>'


def first_frame() -> None:
    """Put the theme colour and the loader (ui/assets/first.html) into the HTML itself: Gradio adds look()'s head by script, after a white page."""
    env, name = routes.templates.env, "frontend/index.html"
    page = env.loader.get_source(env, name)[0]
    assets = Path(__file__).parent / "ui" / "assets"
    first = (assets / "first.html").read_text().replace("/*tokens*/", (assets / "tokens.css").read_text())
    for old, new in (("shrink-to-fit=no", "viewport-fit=cover"), ("</head>", first + "</head>"), ("<gradio-app", LOADER + "<gradio-app")):
        if old not in page:
            raise RuntimeError(f"Gradio's page changed: {old} is not in {name}")
        page = page.replace(old, new, 1)
    env.loader = ChoiceLoader([DictLoader({name: page}), env.loader])


def create_interface(llm):
    """The whole page. `llm` is the model set up in .env, if any."""
    with gr.Blocks(title="Probeora") as demo:
        # Render problem-solving and instructions UI components
        router = Router(llm)
        sidebar()
        # Gradio only builds a tab once it is opened. The editor and its hidden inputs must exist from the start, so that one is; routing.js then shows the right page.
        with gr.Tabs(elem_id="main_tabs", selected="interview"):
            get_dashboard_ui(demo)
            get_problem_solving_ui(demo, router).render()
            get_problems_ui()
            get_plan_ui(demo, router)
            get_quiz_ui()
            get_history_ui()
            get_progress_ui(router)
            get_achievements_ui(demo)
            get_learn_ui()
            get_saved_ui()
            get_models_ui(router)
            get_profile_ui()
            get_admin_ui()
        # Gradio's own progress display is never seen (the loader in first.html is), but it was drawn in every part an event fills.
        # Only the chat keeps it: voice.js reads there that an answer failed.
        for event in demo.fns.values():
            if not any(getattr(c, "elem_id", None) == "chat" for c in event.outputs):
                event.show_progress = "hidden"
    return demo


def main():
    """
    Main function to initialize services and launch the Gradio interface.
    """
    llm = load_model()
    auth.ensure_admin()  # ADMIN_EMAIL and ADMIN_PASSWORD in .env
    bank.ensure_async()  # first run: download and build the problem bank in the background
    search.index_in_background()  # embeds the problems for search by meaning, if an embedding model is set up; words answer until then
    demo = create_interface(llm)
    jobs.start(partial(grade_stored, router=Router(llm)))  # grades that a restart cut off

    # Launch the Gradio interface
    state = Route("/game/state", lambda request: JSONResponse(game.state()))  # polled by ui/assets/game.js
    hook_failures()
    account.hook_gradio()
    first_frame()
    # One slow model call must never block everyone else: Gradio's default is a single running call per event function for all
    # users, and an unbounded queue. Calls are bounded in api/llm.py (timeouts and slots); here the queue is sized.
    demo.queue(default_concurrency_limit=int(os.getenv("QUEUE_CONCURRENCY", "8")), max_size=int(os.getenv("QUEUE_MAX_SIZE", "64")), api_open=False)
    demo.launch(max_threads=int(os.getenv("MAX_THREADS", "64")), app_kwargs={"routes": [state, *lists.routes, *integrity.routes, *sheet.routes, *voice.routes, *relay.routes, *problem_routes, *roadmap_routes, *community_routes, *saved_routes, *account.routes], "middleware": account.middleware, "exception_handlers": {404: account.not_found}}, ssr_mode=False, run_history=False, server_name=os.getenv("GRADIO_SERVER_NAME", "127.0.0.1"), server_port=int(os.getenv("PORT", "7860")), **look())


if __name__ == "__main__":
    main()
