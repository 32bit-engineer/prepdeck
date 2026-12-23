"""Workspaces tab: the folders created by "Open in VS Code / IntelliJ", with a way to delete them."""

import html
import time

import gradio as gr

from api import db, workspace
from utils.ui import FAILED, box, empty


def size_of(n: int) -> str:
    return f"{n / 1e6:.1f} MB" if n >= 1e5 else f"{n / 1e3:.0f} KB"


def count_of(n: int) -> str:
    return f"{n} folder{'s' if n != 1 else ''}"


def title_for(name: str) -> str:
    p = db.get_problem(int(name.split("-")[1]))
    return p["title"] if p else "Folder without a problem"


def choices():
    out = []
    for w in workspace.list_workspaces():
        title = title_for(w["name"])
        # three lines: style.css shows the first one as the folder's name
        out.append((f"{title}\n{size_of(w['size'])}, {time.strftime('%d %b %Y', time.localtime(w['modified']))}\n{w['name']}", w["name"]))
    return out


def head_html(found: list) -> str:
    line = f"{count_of(len(found))}, {size_of(sum(w['size'] for w in found))}." if found else "The project folders you open in VS Code or IntelliJ."
    # on a server the path means nothing to the user
    where = f'<details class="where"><summary>Where is this?</summary><code>{html.escape(str(workspace.root()))}</code></details>' if found and workspace.local() else ""
    return f'<div class="page"><div class="page-head"><h1>Workspaces</h1><p>{line}</p></div>{where}</div>'


def empty_html(found: list) -> str:
    return "" if found else empty("No project folders yet", "A folder appears here when you open a problem in VS Code or IntelliJ. It holds the problem, your code and a build file.", '<a class="primary" href="#problems">Find a problem</a>')


def get_workspaces_ui() -> None:
    with gr.Tab("Workspaces") as tab, gr.Column(elem_id="workspaces_page"):
        head = gr.HTML(head_html([]))
        with gr.Row(elem_classes=["button-row"], elem_id="ws_actions"):
            all_btn = gr.Button("Select all", size="sm", elem_id="ws_all", scale=0, min_width=110)
            refresh_btn = gr.Button("Refresh", size="sm", scale=0, min_width=110)
            delete_btn = gr.Button("Delete", size="sm", variant="stop", scale=0, min_width=110, interactive=False)
        pending = gr.State([])
        with gr.Column(elem_classes=["off"], elem_id="workspace_confirm") as confirm:
            question = gr.Markdown()
            with gr.Row(elem_classes=["button-row"]):
                yes_btn = gr.Button("Delete for good", size="sm", variant="stop", scale=0, min_width=170)
                no_btn = gr.Button("Cancel", size="sm", scale=0, min_width=110)

        picked = gr.CheckboxGroup(show_label=False, choices=[], elem_id="workspace_list")
        info = gr.HTML(FAILED, elem_id="workspace_info")

        def refresh():
            found = workspace.list_workspaces()
            return head_html(found), empty_html(found), gr.update(choices=choices(), value=[]), box()

        def ask(names):
            if not names:
                gr.Warning("Select at least one folder first.", duration=8)
                return [], "", box()
            what = "\n".join(f"- {html.escape(title_for(n))} (`{n}`)" for n in names)
            return names, f"Permanently delete these folders, including any code you wrote in them? This cannot be undone.\n\n{what}", box(True)

        def delete(names):
            if names:  # the second click of a double click finds none
                gone = len(workspace.delete_workspaces(names))
                gr.Info(f"Deleted {count_of(gone)}." if gone else "Those folders were already gone.", duration=4)
            return *refresh(), []

        view = [head, info, picked, confirm]
        tab.select(refresh, outputs=view)
        refresh_btn.click(refresh, outputs=view)
        all_btn.click(lambda now: [] if len(now) == len(choices()) else [value for _, value in choices()], inputs=[picked], outputs=[picked])
        picked.change(lambda now: (gr.update(value="Clear" if now and len(now) == len(choices()) else "Select all"), gr.update(value=f"Delete {len(now)}" if now else "Delete", interactive=bool(now))), inputs=[picked], outputs=[all_btn, delete_btn], show_progress="hidden")
        picked.input(lambda: box(), outputs=[confirm], queue=False)  # the question names the folders that were ticked
        all_btn.click(lambda: box(), outputs=[confirm], queue=False)
        delete_btn.click(ask, inputs=[picked], outputs=[pending, question, confirm])
        # deletes what the confirmation listed, even if the checkboxes changed since
        yes_btn.click(delete, inputs=[pending], outputs=[*view, pending])
        no_btn.click(lambda: box(), outputs=[confirm])
