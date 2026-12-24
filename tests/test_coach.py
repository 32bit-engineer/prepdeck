"""The chat model always sees the candidate's code, and behaves as an interviewer or a coach depending on the session."""

from api import llm as llm_mod
from api.llm import CODE_MARK, INTERVIEW_NOTE, MODE_MARK, PRACTICE_NOTE, LLMManager, PromptManager, clip_code, reminder_for
from resources.prompts import prompts
from ui import coding

FILES = "// File: Movie.java\npublic class Movie { String title; }\n\n// File: Cinema.java\npublic class Cinema { }\n"


def manager(**kw):
    m = LLMManager.__new__(LLMManager)
    m.prompt_manager = PromptManager(prompts)
    m.history_messages = 10
    m.__dict__.update(kw)
    return m


def history(*turns, system="You are an interviewer."):
    return [{"role": "system", "content": system}, *[{"role": r, "content": c} for r, c in turns]]


# ---- the code reaches the model, however the editor got its contents ----

def test_code_rides_on_the_latest_message_even_when_the_history_holds_none():
    # a restored or unchanged editor: no snapshot was ever put in the history
    out = manager().compact_history(history(("user", "am i on the right track?")), FILES)
    assert out[-1]["content"] == "am i on the right track?" + CODE_MARK + FILES


def test_every_file_of_a_multi_file_answer_is_kept():
    out = manager().compact_history(history(("user", "hi")), FILES)
    assert "// File: Movie.java" in out[-1]["content"] and "// File: Cinema.java" in out[-1]["content"]


def test_only_the_current_snapshot_is_sent_not_the_old_ones():
    h = history(("user", "first" + CODE_MARK + "OLD CODE"), ("assistant", "ok"), ("user", "second"))
    out = manager().compact_history(h, "NEW CODE")
    text = " ".join(m["content"] for m in out)
    assert "NEW CODE" in out[-1]["content"] and "OLD CODE" not in text
    assert "first [code omitted - see latest]" in text


def test_nothing_written_is_said_so():
    out = manager().compact_history(history(("user", "hi")), "  \n")
    assert out[-1]["content"].endswith("(nothing written yet)")


def test_without_code_the_history_is_used_as_before():
    h = history(("user", "hi" + CODE_MARK + "SNAPSHOT"))
    assert manager().compact_history(h)[-1]["content"] == "hi" + CODE_MARK + "SNAPSHOT"


def test_a_big_design_is_sent_whole_and_a_huge_one_says_what_it_leaves_out():
    big = "x" * 20000  # a 5-file LLD answer; the old cap was 4000
    assert clip_code(big) == big
    huge = "y" * 50000
    clipped = clip_code(huge)
    assert len(clipped) < len(huge) and "characters in the middle are left out" in clipped


def test_the_chat_passes_the_code_on(monkeypatch):
    seen = {}
    m = manager(max_tokens_chat=10)
    m.get_text = lambda messages, **kw: seen.setdefault("messages", messages) and iter(["ok"])
    list(m.chat(history(("user", "hi")), FILES))
    assert FILES in seen["messages"][-1]["content"]


def test_send_request_hands_the_current_code_to_the_model():
    got = {}

    class Llm:
        def update_chat_history(self, code, previous, h, display):
            return [*h, {"role": "user", "content": "q"}]

        def chat(self, h, code=None):
            got["code"] = code
            return iter(["hint"])

    list(coding.send_request(FILES, FILES, history(), [["q", None]], Llm()))  # unchanged since the last message, as in a restored editor
    assert got["code"] == FILES


# ---- interview or practice ----

def test_each_mode_gets_its_own_reminder():
    interview = reminder_for("x" + INTERVIEW_NOTE)
    practice = reminder_for("x" + PRACTICE_NOTE)
    assert "did not ask for" in interview and "Do not give the answer" in interview
    assert "next smallest hint" in practice and "NO hint" not in practice
    assert reminder_for("plain") == llm_mod.COACH_REMINDER  # a history without a mode keeps the old behaviour


def test_the_interviewer_flags_scope_and_keeps_the_decorum_but_does_not_hand_out_help():
    for needle in ("decorum", "did not ask for", "genuinely need it", "Never reveal"):
        assert needle in INTERVIEW_NOTE


def test_the_coach_helps_but_never_hands_over_the_solution():
    assert "Actually help" in PRACTICE_NOTE and "technique" in PRACTICE_NOTE
    assert "Never give the full solution" in PRACTICE_NOTE and "no corrected version of their code" in PRACTICE_NOTE


def test_both_modes_tell_the_model_where_the_code_is():
    for note in (INTERVIEW_NOTE, PRACTICE_NOTE):
        assert "MY NOTES AND CODE" in note and "never say you cannot see their code" in note


def test_nobody_talks_about_imports_or_what_the_platform_supports():
    on = llm_mod.with_teaching(coding.with_mode(history(system="Rules."), "practice"), True)[0]["content"]
    for text in (INTERVIEW_NOTE, PRACTICE_NOTE, reminder_for("x" + INTERVIEW_NOTE), reminder_for("x" + PRACTICE_NOTE), reminder_for(on), llm_mod.PRACTICE_REVIEW):
        assert text.count(llm_mod.NO_SETUP) == 1


def test_mode_is_set_once_and_survives_the_language_note():
    base = history(system="Rules.\n\nPROBLEM:\nMovies")
    practice = coding.with_mode(base, "practice")
    assert practice[0]["content"].count(MODE_MARK) == 1 and "practice" in practice[0]["content"]
    again = coding.with_mode(practice, "interview")  # switching replaces, never stacks
    assert again[0]["content"].count(MODE_MARK) == 1 and "real, evaluated interview" in again[0]["content"]
    both = coding.with_language(practice, "python")
    assert "practice" in both[0]["content"] and "Python" in both[0]["content"]
    assert coding.with_language(both, "java")[0]["content"].count(MODE_MARK) == 1


def test_the_timed_lld_assistant_keeps_its_own_rules():
    sim = history(system="You are a deliberately limited assistant.")
    assert coding.with_mode(sim, "interview") == sim


# ---- feedback at the end ----

def test_the_grader_sees_the_final_code_even_if_it_never_went_out_with_a_message():
    m = manager()
    h = history(("assistant", "Tell me about your design."), ("user", "I will start with Movie"))
    with_code = m.end_interview_prepare_messages("Movies", h, "lld", FILES)[1]["content"]
    assert "CANDIDATE'S FINAL CODE/NOTES" in with_code and "// File: Cinema.java" in with_code
    assert "FINAL CODE" not in m.end_interview_prepare_messages("Movies", h, "lld")[1]["content"]


def test_the_debrief_covers_scope_and_gives_only_earned_credit():
    text = prompts["lld_grading_feedback_prompt"]
    assert "Scope and complexity" in text and "Credit must be earned" in text and text.rstrip().endswith("OVERALL: <1-5>/5")


def test_the_practice_review_reads_the_code_and_the_chat_and_never_gives_the_answer():
    sent = {}
    m = manager(max_tokens_feedback=10)
    m.get_text = lambda messages, **kw: (sent.setdefault("messages", messages), iter(["Where you are: close."]))[1]
    out = list(m.practice_review("Movies", history(("assistant", "What have you got?"), ("user", "Movie class")), FILES))
    body = sent["messages"][1]["content"]
    assert out == ["Where you are: close."] and "// File: Cinema.java" in body and "Movie class" in body
    assert "Never give the full solution" in sent["messages"][0]["content"]


def test_nothing_to_review_says_so_without_calling_a_model():
    ctx = {"attempt_id": 1, "starters": {"java": "class A {}"}, "lang": "java", "model": "env:default"}
    out = list(coding.practice_feedback("Movies", "class A {}", "", history(), ctx, router=None))
    assert out and "nothing to review" in out[0]
