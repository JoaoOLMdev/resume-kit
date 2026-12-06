"""resume-kit: parse, score and improve resumes and LinkedIn profiles with any AI agent."""

from resume_kit.matching import match_job
from resume_kit.parsers import parse_file
from resume_kit.schema import Resume
from resume_kit.scoring import score_resume, score_text

__all__ = ["Resume", "match_job", "parse_file", "score_resume", "score_text"]
__version__ = "0.1.0"
