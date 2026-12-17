"""Workspaces tab: the folders created by "Open in VS Code / IntelliJ", with a way to delete them."""

import time

import gradio as gr

from api import db, workspace


def size_of(n: int) -> str:
    return f"{n / 1e6:.1f} MB" if n >= 1e5 else f"{n / 1e3:.0f} KB"


def choices():
    out = []
    for w in workspace.list_workspaces():
        p = db.get_problem(int(w["name"].split("-")[1]))
        title = p["title"] if p else "Unknown problem"
        out.append((f"{title}  ·  {size_of(w['size'])}  ·  {time.strftime('%d %b %Y', time.localtime(w['modified']))}  ·  {w['name']}", w["name"]))
    return out


def summary() -> str:
    found = workspace.list_workspaces()
    if not found:
        return "No workspaces. One is created each time you use **Open in VS Code** or **Open in IntelliJ**."
    return f"**{len(found)}** workspace{'s' if len(found) != 1 else ''} using **{size_of(sum(w['size'] for w in found))}**, in `{workspace.root()}`"


def get_workspaces_ui() -> None:
    with gr.Tab("Workspaces") as tab:
        gr.HTML('<div class="page"><div class="page-head"><h1>Workspaces</h1><p>Folders created when you open a problem in VS Code or IntelliJ. Delete the ones you no longer need.</p></div></div>')
        info = gr.Markdown(elem_id="workspace_info")
        picked = gr.CheckboxGroup(show_label=False, choices=[], elem_id="workspace_list")
        with gr.Row(elem_classes=["button-row"]):
            all_btn = gr.Button("Select all", size="sm", scale=0, min_width=110)
            refresh_btn = gr.Button("Refresh", size="sm", scale=0, min_width=110)
            delete_btn = gr.Button("Delete selected", size="sm", variant="stop", scale=0, min_width=150)
        pending = gr.State([])
        with gr.Column(visible=False, elem_id="workspace_confirm") as confirm:
            question = gr.Markdown()
            with gr.Row(elem_classes=["button-row"]):
                yes_btn = gr.Button("Delete permanently", size="sm", variant="stop", scale=0, min_width=170)
                no_btn = gr.Button("Cancel", size="sm", scale=0, min_width=110)

        def refresh():
            return summary(), gr.update(choices=choices(), value=[]), gr.update(visible=False)

        def ask(names):
            if not names:
                gr.Info("Select at least one workspace first.")
                return [], "", gr.update(visible=False)
            what = "\n".join(f"- `{n}`" for n in names)
            return names, f"Permanently delete these folders, including any code you wrote in them? This cannot be undone.\n\n{what}", gr.update(visible=True)

        def delete(names):
            gr.Info(f"Deleted {len(workspace.delete_workspaces(names))} workspace(s).")
            return refresh()

        view = [info, picked, confirm]
        tab.select(refresh, outputs=view)
        refresh_btn.click(refresh, outputs=view)
        all_btn.click(lambda: [value for _, value in choices()], outputs=[picked])
        delete_btn.click(ask, inputs=[picked], outputs=[pending, question, confirm])
        # deletes what the confirmation listed, even if the checkboxes changed since
        yes_btn.click(delete, inputs=[pending], outputs=view)
        no_btn.click(lambda: gr.update(visible=False), outputs=[confirm])
