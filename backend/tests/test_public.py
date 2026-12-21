from app.public import FALLBACK, public_profile


def test_no_profile_gives_neutral_text():
    assert public_profile(None) == FALLBACK


def test_pronouns_and_contact_follow_the_owner_answers():
    profile = {"owner": {"short_name": "Ana", "pronoun": "she", "linkedin": "https://linkedin.com/in/ana"}, "github": {"url": "https://github.com/ana"}}
    result = public_profile(profile)
    assert (result["heading_object"], result["heading_possessive"]) == ("her", "her")
    assert (result["contact_label"], result["contact_url"]) == ("LinkedIn", "https://linkedin.com/in/ana")


def test_unknown_pronoun_becomes_they_and_name_falls_back_to_github():
    result = public_profile({"owner": {"pronoun": "x"}, "github": {"username": "kim", "url": "https://github.com/kim"}})
    assert result["heading_object"] == "them" and result["name"] == "kim" and result["contact_label"] == "GitHub"


def test_nothing_private_is_exposed():
    profile = {"owner": {"short_name": "Ana", "github_username": "ana"}, "github": {"url": "u", "followers": 9}, "repositories": [{"name": "secret"}]}
    assert set(public_profile(profile)) == set(FALLBACK)
