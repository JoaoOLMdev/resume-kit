"""Career vault: every fact about a career, stored as Markdown files outside the repo.

Resumes and LinkedIn sections are generated from it (`to_resume`, `to_linkedin_sections`), and
facts from parsing (`import_resume`, `import_linkedin`) or interviews (`add_fact`) are merged into it.
"""

from resume_kit.career.export import add_fact, to_linkedin_sections, to_resume
from resume_kit.career.gaps import Gap, find_gaps
from resume_kit.career.importer import (
    Conflict,
    ImportReport,
    import_file,
    import_linkedin,
    import_resume,
)
from resume_kit.career.store import Vault, default_vault_path, init_vault, resolve_vault_path

__all__ = [
    "Conflict",
    "Gap",
    "ImportReport",
    "Vault",
    "add_fact",
    "default_vault_path",
    "find_gaps",
    "import_file",
    "import_linkedin",
    "import_resume",
    "init_vault",
    "resolve_vault_path",
    "to_linkedin_sections",
    "to_resume",
]
