import logging
import os
from pathlib import Path

import gradio as gr
from starlette.responses import JSONResponse
from starlette.routing import Route

from api.audio import STTManager, TTSManager
from api.llm import LLMManager
from api.models import Router
from utils.config import Config
from resources.prompts import prompts
from api import bank, game, keys, lists, sheet, workspace
from ui.achievements import get_achievements_ui
from ui.coding import get_problem_solving_ui
from ui.dashboard import get_dashboard_ui
from ui.history import get_history_ui
from ui.learn import get_learn_ui
from ui.saved import get_saved_ui
from ui.models import get_models_ui
from ui.plan import get_plan_ui
from ui import account
from ui.community import routes as community_routes
from ui.problems import get_problems_ui, routes as problem_routes
from ui.roadmap import routes as roadmap_routes
from ui.profile import get_profile_ui
from ui.progress import get_progress_ui
from ui.quiz import get_quiz_ui
from ui.workspaces import get_workspaces_ui
from utils.params import default_audio_params


def initialize_services():
    """
    Initialize configuration, LLM, TTS, and STT services.

    Returns:
        tuple: Containing Config, LLMManager, TTSManager, and STTManager instances.
    """
    config = Config()
    if keys.self_host():
        llm = LLMManager(config, prompts)
    else:  # every user brings their own key, so the server's keys are not used, for speech either
        llm = None
        for speech in (config.tts, config.stt):
            if speech.type == "OPENAI_API":
                speech.type = None
        done, lost = keys.rekey()  # after KEY_ENCRYPTION_KEYS changed, this moves every saved key to the newest one
        if done or lost:
            logging.info(f"saved API keys: {done} current, {lost} unreadable")
    tts = TTSManager(config)
    stt = STTManager(config)

    # Update default audio parameters with STT streaming setting
    default_audio_params["streaming"] = stt.streaming

    # Disable TTS in silent mode
    if os.getenv("SILENT", False):
        tts.read_last_message = lambda x: None

    return config, llm, tts, stt


def create_interface(llm, tts, stt, audio_params):
    """
    Create and configure the Gradio interface.

    Args:
        llm (LLMManager): Language model manager instance.
        tts (TTSManager): Text-to-speech manager instance.
        stt (STTManager): Speech-to-text manager instance.
        audio_params (dict): Audio parameters for the interface.

    Returns:
        gr.Blocks: Configured Gradio interface.
    """
    assets = Path(__file__).parent / "ui" / "assets"
    head = "".join(f"<script>{(assets / name).read_text()}</script>" for name in ("theme.js", "stepper.js", "roadmap.js", "layout.js", "routing.js", "stdlib.js", "symbols.js", "complete.js", "format.js", "cases.js", "editor.js", "timer.js", "bridge.js", "busy.js", "game.js", "lists.js", "mdbar.js", "auth.js"))
    head += ('<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
             '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&family=JetBrains+Mono:wght@400;500&display=swap">')
    if os.getenv("DEV"):
        # refresh the page once dev.py has restarted the server (app_id changes per process)
        head += """<script>let appId; setInterval(() => fetch("/config").then(r => r.json()).then(c => {
            if (!c.app_id) return; if (appId && c.app_id !== appId) location.reload(); appId = c.app_id;
        }).catch(() => {}), 1500);</script>"""
    with gr.Blocks(
        title="Prepdeck",
        theme=gr.themes.Base(primary_hue="blue", neutral_hue="zinc", radius_size="md"),
        css=(assets / "style.css").read_text(),
        head=head,
    ) as demo:
        # Create audio output component (visible only in debug mode)
        audio_output = gr.Audio(label="Play audio", autoplay=True, visible=os.environ.get("DEBUG", False), streaming=tts.streaming)

        # Render problem-solving and instructions UI components
        router = Router(llm)
        with gr.Tabs(elem_id="main_tabs"):
            get_dashboard_ui(demo)
            get_problem_solving_ui(demo, router, tts, stt, audio_params, audio_output).render()
            get_problems_ui()
            get_plan_ui(demo, router)
            get_quiz_ui()
            get_history_ui()
            get_progress_ui(router)
            get_achievements_ui(demo)
            get_learn_ui()
            get_saved_ui()
            get_workspaces_ui()
            get_models_ui(router)
            get_profile_ui()

    return demo


def main():
    """
    Main function to initialize services and launch the Gradio interface.
    """
    config, llm, tts, stt = initialize_services()
    bank.ensure_async()  # first run: download and build the problem bank in the background
    demo = create_interface(llm, tts, stt, default_audio_params)

    # Launch the Gradio interface
    state = Route("/game/state", lambda request: JSONResponse(game.state()))  # polled by ui/assets/game.js
    account.hook_gradio()
    # One slow model call must never block everyone else: Gradio's default is a single running call per event function for all
    # users, and an unbounded queue. Calls are bounded in api/llm.py (timeouts and slots); here the queue is sized.
    demo.queue(default_concurrency_limit=int(os.getenv("QUEUE_CONCURRENCY", "8")), max_size=int(os.getenv("QUEUE_MAX_SIZE", "64")), api_open=False)
    demo.launch(max_threads=int(os.getenv("MAX_THREADS", "64")), app_kwargs={"routes": [state, *lists.routes, *sheet.routes, *workspace.routes, *problem_routes, *roadmap_routes, *community_routes, *account.routes], "middleware": account.middleware}, show_api=False, server_name=os.getenv("GRADIO_SERVER_NAME", "127.0.0.1"), server_port=int(os.getenv("PORT", "7860")))


if __name__ == "__main__":
    main()
