"""LinkedIn profile optimizer: a LinkedIn section model, a section-by-section scorer and
deterministic drafts from a resume. No LLM: the agent rewrites with the user."""

from resume_kit.linkedin.draft import LinkedInDraft, linkedin_from_resume
from resume_kit.linkedin.model import (
    LinkedInProfile,
    coerce_profile,
    load_profile,
    profile_from_resume,
)
from resume_kit.linkedin.scoring import LIMITS, LinkedInIssue, LinkedInReport, score_linkedin
from resume_kit.linkedin.vault import compare_vault, draft_from_vault, profile_from_vault

__all__ = [
    "LIMITS",
    "LinkedInDraft",
    "LinkedInIssue",
    "LinkedInProfile",
    "LinkedInReport",
    "coerce_profile",
    "compare_vault",
    "draft_from_vault",
    "linkedin_from_resume",
    "load_profile",
    "profile_from_resume",
    "profile_from_vault",
    "score_linkedin",
]
