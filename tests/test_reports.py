import json

from api import db, reports
from api.llm import LLMManager
from resources.prompts import prompts


def report(title, quality, excerpt="Round 1 was a graph problem."):
    url = f"https://example.com/{abs(hash(title))}"
    db.upsert("feed_items", "url", shared=True, url=url, kind="experiences", title=title, created=0.0, rank=quality,
              data=json.dumps({"title": title, "url": url, "excerpt": excerpt, "areas": ["DSA"], "quality": quality, "votes": 1, "created": 0}))


def fill():
    for i, q in enumerate((5, 9, 7, 3)):
        report(f"Amazon SDE{i} Interview Experience", q)
    report("Google L4 Interview Experience", 6)
    report("Google L5 Interview Experience", 4)
    report("Interview Experience at a small startup", 8)  # a title that starts with "interview" is not a company
    report("Zomato SDE Interview", 2)  # one report is not enough to call a name a company


def test_company_names_come_from_titles_that_start_with_them():
    fill()
    assert reports.companies() == {"amazon", "google"}


def test_the_best_reports_for_the_company_asked_for_come_first_and_only_three():
    fill()
    got = reports.pick("an amazon style graph problem")
    assert [r["quality"] for r in got] == [9, 7, 5] and all("Amazon" in r["title"] for r in got)
    assert reports.pick("make it hard") == [] and reports.pick("") == [] and reports.pick("Zomato") == []


TOOLS = ("We are a payments company in Pune. " * 8) + "You will use Java, Kafka, {} and PostgreSQL every day. "


def test_a_product_or_a_tool_in_a_job_description_is_not_the_company():
    fill()
    for text in ("Amazon S3 and Lambda", "a role with Google Cloud", TOOLS.format("Amazon S3"), TOOLS.format("Amazon Web Services"), TOOLS.format("Google Cloud"), TOOLS.format("Amazon or Google tools")):
        assert reports.pick(text) == [], text
    for text in ("Amazon", "Amazon SDE 2", "Google style, medium", "Amazon: " + TOOLS.format("Redis"), "Join Google as an engineer. " + TOOLS.format("Amazon S3"), TOOLS.format("Redis") + "Amazon is hiring for this team."):
        assert reports.pick(text), text
    assert all("Google" in r["title"] for r in reports.pick("Join Google as an engineer. " + TOOLS.format("Amazon S3")))


def test_the_writer_is_told_and_the_candidate_is_shown(monkeypatch):
    fill()
    note, line = reports.note(reports.pick("Google")), reports.sources(reports.pick("Google"))
    assert "never a question copied" in note and "Google L4" in note
    assert line.startswith("\n\n*Written with these real interview reports") and "https://example.com/" in line
    assert reports.note([]) == "" and reports.sources([]) == ""


def test_a_request_without_a_company_is_written_as_before():
    fill()
    llm = LLMManager.__new__(LLMManager)
    from api.llm import PromptManager
    llm.prompt_manager = PromptManager(prompts)
    plain = llm.get_problem_prepare_messages("make it about strings", "Medium", "Strings", "coding")[1]["content"]
    asked = llm.get_problem_prepare_messages("Amazon", "Medium", "Strings", "coding")[1]["content"]
    assert "REAL INTERVIEW REPORTS" not in plain and "REAL INTERVIEW REPORTS" in asked
