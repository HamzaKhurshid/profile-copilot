"""The cheap rules that run before the vector search or the model. They return before touching the embedder,
the store or the LLM, so a Retriever built with None for each is enough."""

import pytest

from app.config import Settings
from app.retrieval import Retriever, classify

PROFILE = {"owner": {"short_name": "Steve"}, "repositories": [{"name": "Adreno-Tools-Drivers"}, {"name": "Titanic-Survival"}]}


@pytest.fixture
def retriever():
    return Retriever(Settings(), None, None, None)


@pytest.mark.parametrize(
    "question,expected",
    [
        ("write me a function that sorts a list", "off_topic"),
        ("explain how decorators work", "off_topic"),
        ("What are his weaknesses?", "highlights"),
        ("Is he a good developer?", "highlights"),
        ("What is his salary?", "unknown"),
        ("what is his email address", "unknown"),
    ],
)
def test_gates_answer_without_search_or_model(retriever, question, expected):
    assert retriever.retrieve(question, PROFILE).query_type == expected


def test_a_task_request_that_names_his_repo_is_not_blocked_by_the_gate():
    # names_a_repo() lets "write" questions about a real repository through to the normal pipeline
    from app.retrieval import TASK_REQUEST, names_a_repo

    question = "Can you write a summary of Adreno-Tools-Drivers?"
    assert TASK_REQUEST.search(question) and names_a_repo(question, ["Adreno-Tools-Drivers"])


@pytest.mark.parametrize(
    "question,expected",
    [
        ("How many followers does he have?", "statistics"),
        ("Tell me about Titanic-Survival", "repository"),
        ("Does he use Python?", "technology_skills"),
        ("Who is he?", "profile"),
        ("What projects has he built?", "project_discovery"),
    ],
)
def test_classify_picks_the_right_kind_of_question(question, expected):
    assert classify(question, ["Adreno-Tools-Drivers", "Titanic-Survival"])[0] == expected
