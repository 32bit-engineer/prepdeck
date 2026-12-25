from resources.data import topic_lists, interview_types
from resources.prompts import prompts


def test_topics_completeness() -> None:
    """
    Test the completeness of topic lists.
    """

    assert len(topic_lists) == len(interview_types)
    for _, interview_type in interview_types:  # (label, value)
        assert interview_type in topic_lists
        assert len(topic_lists[interview_type]) > 0


def test_prompts_completeness() -> None:
    """
    Test the completeness of prompts.
    """

    assert len(prompts) == len(interview_types) * 3 + 6  # the extra ones are the introduction and the limited assistants of a timed low-level design simulation and of a build round, its coding agent, its review, and the plan of its warmup
    assert {"lld_sim_interviewer_prompt", "ade_sim_interviewer_prompt", "ade_coding_agent_prompt", "ade_review_prompt", "ade_plan_prompt", "intro_prompt"} <= set(prompts)
    for _, interview_type in interview_types:
        assert f"{interview_type}_problem_generation_prompt" in prompts
        assert f"{interview_type}_interviewer_prompt" in prompts
        assert f"{interview_type}_grading_feedback_prompt" in prompts
