"""Location questions, arithmetic, and the rule that a model label cannot refuse a question about the developer."""

import pytest

from app.chat import ChatService
from app.config import Settings
from app import chat as chat_module
from app.retrieval import ARITHMETIC, Retriever, llm_classify

PROFILE = {
    "embedding": {"schema": 2},
    "owner": {"short_name": "Steve", "github_username": "steve", "pronoun": "he", "linkedin": ""},
    "github": {"username": "steve", "name": "Steve", "url": "https://github.com/steve", "followers": 3, "following": 1, "location": "Berlin, Germany", "organizations": []},
    "stats": {"repositories": 1, "total_stars": 0, "top_languages": ["C"], "top_repositories": []},
    "repositories": [{"name": "Alpha-Tools", "description": "x", "languages": {}, "stars": 0, "url": "u", "topics": []}],
    "skills": [],
}
NO_LOCATION = {**PROFILE, "github": {**PROFILE["github"], "location": None}}


class LabelLLM:
    """Always labels the question off_topic, like the real model did for 'where does he live?'."""

    def __init__(self, label="off_topic"):
        self.label, self.prompts = label, []

    def chat(self, messages, max_tokens=None):
        self.prompts.append(messages[0]["content"])
        return self.label


class NoSearchEmbedder:
    def embed_query(self, text):
        return [0.0]


class NoSearchStore:
    def search(self, *args, **kwargs):
        return []

    def keyword(self, *args, **kwargs):
        return []

    def count(self):
        return 1


def retriever(llm=None):
    return Retriever(Settings(), NoSearchEmbedder(), NoSearchStore(), llm)


@pytest.mark.parametrize(
    "question",
    ["where he is from?", "where he is located?", "where does he live?", "what is his location?", "Where is Steve based?", "which country does he live in?", "what city is he in?"],
)
def test_location_questions_are_answered_from_the_profile(question):
    result = retriever(LabelLLM()).retrieve(question, PROFILE)
    assert (result.query_type, result.facts) == ("location", "Berlin, Germany")


@pytest.mark.parametrize("question", ["where he is from?", "where does he live?"])
def test_without_a_location_on_github_the_visitor_is_pointed_to_the_contact_links(question):
    assert retriever(LabelLLM()).retrieve(question, NO_LOCATION).query_type == "unknown"


@pytest.mark.parametrize("question", ["what is the capital city of France?", "which country has the most people?", "where is Paris located?", "where are you from?"])
def test_places_that_are_not_about_the_developer_are_not_taken_for_location_questions(question):
    assert retriever(LabelLLM()).retrieve(question, PROFILE).query_type == "off_topic"


def test_a_repository_that_is_called_something_with_location_is_not_a_location_question():
    profile = {**PROFILE, "repositories": [{**PROFILE["repositories"][0], "name": "Location-Finder"}]}
    assert retriever(LabelLLM()).retrieve("where is Location-Finder located in the code?", profile).query_type != "location"


def test_the_model_label_cannot_refuse_a_question_the_rules_know_is_about_him():
    result = retriever(LabelLLM()).retrieve("who is he?", PROFILE)
    assert result.query_type == "profile"  # the label said off_topic; the confident rule wins


def test_the_model_label_still_refuses_general_questions():
    assert retriever(LabelLLM()).retrieve("what is germany like?", PROFILE).query_type == "off_topic"


def test_the_label_prompt_treats_where_he_lives_as_about_him():
    llm = LabelLLM()
    llm_classify(llm, "where is he from?", ["Alpha-Tools"])
    assert "IS about the developer" in llm.prompts[0]


@pytest.mark.parametrize("question", ["what is 2 + 2", "2+2", "What's 12 * 7?", "calculate 100 / 4 =", "3 x 4"])
def test_plain_arithmetic_is_refused_without_calling_the_model(question):
    assert ARITHMETIC.search(question)
    llm = LabelLLM("general")
    assert Retriever(Settings(), None, None, llm).retrieve(question, PROFILE).query_type == "off_topic"
    assert llm.prompts == []  # the model was never asked


@pytest.mark.parametrize("question", ["How many followers does he have?", "Does he have 2 repositories?", "what is 2 + 2 repos"])
def test_questions_with_numbers_in_them_are_not_arithmetic(question):
    assert not ARITHMETIC.search(question)


def test_the_visitor_gets_a_plain_sentence_with_the_location(monkeypatch):
    monkeypatch.setattr(chat_module, "read_profile", lambda: PROFILE)
    service = ChatService(Settings(), retriever(LabelLLM()), LabelLLM())
    answer = service.answer("where does he live?", [])
    assert answer["answer"] == "According to Steve's GitHub profile, Steve is based in Berlin, Germany."
    assert answer["query_type"] == "location" and answer["sources"] == []
