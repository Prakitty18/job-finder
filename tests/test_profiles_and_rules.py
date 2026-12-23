"""Role profiles, title matching, experience limits and deal-breakers."""


from jobfinder.scoring import CASED_SKILLS, SKILLS, skills_in, skills_text


def test_skills_text_scores_like_the_resume():
    everything = set(SKILLS) | set(CASED_SKILLS)
    assert set(skills_in(skills_text(sorted(everything)))) == everything
    assert set(skills_in(skills_text(["Python", "R"]))) == {"Python", "R"}
