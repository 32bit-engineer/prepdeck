from api import llm


def test_short_text_is_untouched():
    assert llm.cut_resume("one\n\ntwo", 100) == "one\n\ntwo"


def test_cut_falls_between_paragraphs_and_says_so():
    jobs = "\n\n".join(f"Job {n}: " + "w" * 90 for n in range(20))
    out = llm.cut_resume(jobs, 1000)
    assert len(out) <= 1000 and out.endswith(llm.CUT_MARK)
    body = out[: -len(llm.CUT_MARK)]
    assert all(len(p) == len(f"Job {n}: ") + 90 for n, p in enumerate(body.split("\n\n")))  # no job split mid-way


def test_one_long_block_is_still_cut_to_the_limit():
    assert len(llm.cut_resume("x" * 5000, 1000)) == 1000


def test_limit_is_small_for_a_local_model_and_bigger_for_an_api(monkeypatch):
    monkeypatch.delenv("RESUME_MAX_CHARS", raising=False)
    monkeypatch.setenv("SELF_HOST", "true")
    monkeypatch.setenv("LLM_URL", "http://localhost:11434/v1")
    assert llm.resume_limit() == 6000
    monkeypatch.setenv("LLM_URL", "https://api.anthropic.com")
    assert llm.resume_limit() == 12000
    monkeypatch.setenv("RESUME_MAX_CHARS", "3000")
    assert llm.resume_limit() == 3000
