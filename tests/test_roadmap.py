import html
import json

import pytest

from api import bank, roadmap, simulate, visuals


def test_roadmap_places_every_ladder_exactly_once():
    assert sorted(roadmap.names()) == sorted(l["name"] for l in bank.LADDERS)


def test_roadmap_edges_use_known_patterns_and_never_loop():
    names = set(roadmap.names())
    after = {}
    for a, b in roadmap.LAYOUT["edges"]:
        assert a in names and b in names, (a, b)
        after.setdefault(a, []).append(b)

    def walk(n, trail):
        assert n not in trail, f"loop through {n}"
        for m in after.get(n, []):
            walk(m, trail | {n})

    for n in names:
        walk(n, set())


def test_next_up_starts_at_the_first_pattern_then_follows_progress():
    none = {n: {"state": ""} for n in roadmap.names()}
    assert roadmap.next_up(none) == roadmap.names()[0]
    first = roadmap.names()[0]
    done = {**none, first: {"state": "complete"}}
    assert roadmap.next_up(done) != first
    assert roadmap.next_up({n: {"state": "complete"} for n in roadmap.names()}) == ""


def test_edges_only_join_neighbouring_rows():
    row = {n["name"]: i for i, r in enumerate(roadmap.LAYOUT["rows"]) for g in r for n in g["nodes"]}
    for a, b in roadmap.LAYOUT["edges"]:
        assert row[b] == row[a] + 1, f"{a} -> {b} skips a row"


def test_the_canvas_is_fixed_and_nothing_overlaps():
    g = roadmap.geometry()
    assert g == roadmap.geometry() and set(g["nodes"]) == set(roadmap.names())
    boxes = [(x["x"], x["y"], x["x"] + x["w"], x["y"] + x["h"]) for x in g["groups"]]
    for i, a in enumerate(boxes):
        assert a[0] >= 0 and a[1] >= 0 and a[2] <= g["width"] and a[3] <= g["height"]
        for b in boxes[i + 1:]:
            assert a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1], "two groups overlap"
    for n in g["nodes"].values():
        assert any(b[0] <= n["x"] and n["x"] + n["w"] <= b[2] and b[1] <= n["y"] and n["y"] + n["h"] <= b[3] for b in boxes), "a node sits outside its group"
    assert len(g["edges"]) == len(roadmap.LAYOUT["edges"]) and all(e["d"].startswith("M") for e in g["edges"])


def test_every_pattern_has_an_interactive_diagram_that_runs_on_its_defaults():
    slugs = [visuals.slug(n) for n in roadmap.names()]
    assert len(set(slugs)) == len(slugs) and set(slugs) == set(simulate.SIMS)
    for slug in slugs:
        out = simulate.run(slug, {})
        assert out["steps"] and len(out["steps"]) <= simulate.MAX_STEPS, slug
        for st in out["steps"]:
            assert st["note"] and st["scene"], slug
            assert all(visuals.widget_problems(w) == [] for w in st["scene"]), (slug, st["note"])


def test_diagrams_never_crash_on_rubbish_input():
    junk = ["", "abc", "-5", "999", "1 2 3", "A-B", "A>B", "A-B:3", "0 0 0", "1,2,,3", "null null", "x" * 200, "9 8 7 6 5 4 3 2 1 0 1", "A-A:2", "<script>"]
    for slug, (_, fields, _) in simulate.SIMS.items():
        for text in junk:
            try:
                out = simulate.run(slug, {k: text for k, _, _ in fields})
            except ValueError as err:
                assert str(err), slug  # a friendly message, not an empty one
            else:
                assert out["steps"], slug


def test_changing_the_input_changes_the_story():
    a = simulate.run("binary-search", {"nums": "1 3 5 7 9 11 13", "target": "9"})
    b = simulate.run("binary-search", {"nums": "1 3 5 7 9 11 13", "target": "4"})
    assert a["steps"][-1]["note"] != b["steps"][-1]["note"] and "not in the list" in b["steps"][-1]["note"]
    assert "A valid order" in simulate.run("topological-sort", {})["steps"][-1]["note"]
    assert "cycle" in simulate.run("topological-sort", {"edges": "A>B B>A"})["steps"][-1]["note"]


def test_simulator_limits_hold():
    with pytest.raises(ValueError):
        simulate.run("two-pointers", {"nums": " ".join(["1"] * 11), "target": "2"})
    with pytest.raises(ValueError):
        simulate.run("graphs", {"edges": "A-B", "start": "A", "goal": "Z"})
    with pytest.raises(ValueError):
        simulate.run("matrix-grid", {"grid": "1111111"})


def test_the_diagram_route_checks_its_input():
    import asyncio

    from starlette.requests import Request

    from ui import roadmap as page

    def get(slug, query=""):
        scope = {"type": "http", "method": "GET", "path": f"/roadmap/sim/{slug}", "query_string": query.encode(), "headers": [], "path_params": {"slug": slug}}
        r = asyncio.run(page.sim_route(Request(scope)))
        return r.status_code, json.loads(r.body)

    assert get("sliding-window")[0] == 200
    assert get("sliding-window", "text=abcabc")[1]["values"]["text"] == "abcabc"
    assert get("sliding-window", "text=%3Cscript%3E")[0] == 400
    assert get("../../.env")[0] == 404 and get("nope")[0] == 404


def test_every_pattern_has_a_quiz_with_a_clear_answer():
    from ui import quiz

    assert set(quiz.PATTERNS) == set(roadmap.names())
    for name, rows in quiz.PATTERNS.items():
        assert len(rows) >= 4, name
        for text, right, wrong, why in rows:
            assert len(wrong) == 3 and right not in wrong and why, (name, text)
    state = quiz.start("pq:Sliding Window")
    assert state["mode"] == "pq:Sliding Window" and len(state["questions"]) >= 4
    assert quiz.start("pq:No such pattern") is None and quiz.name_of("pq:Tries") == "Tries quiz"


def test_the_page_lists_every_pattern_with_a_panel():
    if not bank.count():
        pytest.skip("no problem bank here")
    from ui import roadmap as page

    out = page.html_page()
    for n in roadmap.names():
        e = html.escape(n)
        assert out.count(f'data-node="{e}"') == 2 and out.count(f'data-for="{e}"') == 1  # on the graph, and in the list a narrow screen shows instead
        assert out.count(f'data-node="{e}" aria-pressed="false" aria-label="{e}, ') == 2
    assert out.count('data-act="start"') == len(roadmap.names())  # a quiz link per pattern
    assert out.count('class="rm-line"') == len(roadmap.LAYOUT["edges"])
    assert out.count('class="rm-stagebox"') == sum(len(row) for row in roadmap.LAYOUT["rows"])  # every stage of the graph is a section of the list
    assert out.count('style="left') == len(roadmap.names()) + 2 * sum(len(row) for row in roadmap.LAYOUT["rows"])  # only the graph's own boxes carry coordinates
