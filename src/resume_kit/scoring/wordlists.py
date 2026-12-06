"""Word lists used by the rules. Extend them freely (PRs welcome for other languages)."""

# Bullet openers that describe duties instead of achievements.
WEAK_OPENERS = [
    "responsible for", "in charge of", "duties included", "tasked with", "worked on", "worked with",
    "helped", "assisted", "participated in", "involved in", "contributed to", "handled",
    "was part of", "took part in", "dealt with",
    # Portuguese
    "responsável por", "auxiliei", "ajudei", "participei", "trabalhei com", "trabalhei em",
    "atuei em", "fui responsável",
]

# Clichés recruiters skim past. Show the trait with evidence instead.
BUZZWORDS = [
    "hard-working", "hardworking", "team player", "go-getter", "detail-oriented", "detail oriented",
    "results-driven", "results driven", "self-starter", "self starter", "synergy", "think outside the box",
    "dynamic", "passionate", "motivated", "proactive", "best of breed", "go-to person",
    "proativo", "dinâmico", "apaixonado", "trabalho em equipe",
]

FIRST_PERSON = {"i", "me", "my", "we", "our", "eu", "meu", "minha", "nós"}

STRONG_VERBS = [
    "Led", "Built", "Designed", "Launched", "Reduced", "Increased", "Automated", "Migrated",
    "Shipped", "Scaled", "Negotiated", "Cut", "Grew", "Delivered", "Architected", "Optimized",
    "Created", "Mentored", "Owned", "Drove", "Streamlined", "Implemented", "Resolved",
]
