"""Job posting models shared by every source."""

from __future__ import annotations

from pydantic import BaseModel, Field


class Job(BaseModel):
    id: str = Field("", description="'<source>:<id at the source>', stable between searches")
    title: str
    company: str = ""
    location: str = ""
    remote: bool = False
    url: str = ""
    description: str = Field("", description="Plain text (HTML stripped)")
    posted: str = Field("", description="ISO date YYYY-MM-DD, empty if unknown")
    source: str = ""
    salary: str = Field("", description="As given by the source; empty if not given")
    tags: list[str] = Field(default_factory=list)

    def text(self) -> str:
        """Everything a resume is matched against: title, tags and description."""
        return "\n".join(x for x in [self.title, ", ".join(self.tags), self.description] if x)


class SearchResult(BaseModel):
    jobs: list[Job]
    warnings: list[str] = Field(default_factory=list, description="Sources that failed, and why")


class RankedJob(BaseModel):
    job: Job
    score: float = Field(description="Weighted match_pct plus a title bonus; higher is better")
    match_pct: float
    matched: list[str]
    missing: list[str]
    required_pct: float | None = Field(None, description="% of the ad's required keywords covered")
    missing_required: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(description="Why the job ranked here, in plain words")
