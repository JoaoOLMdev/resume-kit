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

# Nouns that open "duty" bullets (common in Portuguese/Spanish resumes): "Manutenção de...", "Gestão de..."
NOUN_OPENERS = {
    "atuação", "participação", "desenvolvimento", "manutenção", "criação", "gestão", "suporte",
    "acompanhamento", "auxílio", "apoio", "elaboração", "execução", "realização", "colaboração",
    "sustentação", "operação", "implementação", "responsabilidade", "atendimento", "análise",
    "desarrollo", "mantenimiento", "gestión", "creación", "participación", "colaboración",
}

# Bullet labels that introduce a tool list rather than an achievement
SKILL_LIST_LABELS = {
    "stack", "tech stack", "tecnologias", "tecnologias utilizadas", "technologies", "tools",
    "ferramentas", "tecnologías", "herramientas", "skills", "competências",
}

FIRST_PERSON = {"i", "me", "my", "we", "our", "eu", "meu", "minha", "nós"}

STRONG_VERBS = [
    "Led", "Built", "Designed", "Launched", "Reduced", "Increased", "Automated", "Migrated",
    "Shipped", "Scaled", "Negotiated", "Cut", "Grew", "Delivered", "Architected", "Optimized",
    "Created", "Mentored", "Owned", "Drove", "Streamlined", "Implemented", "Resolved",
]

# Filler that sounds impressive but carries no information: typical of AI-written and template
# resumes. Each one should be replaced by the concrete fact behind it (what, how, for whom).
GENERIC_PHRASES = [
    # English
    "high availability", "high-traffic environment", "high traffic environment", "fast-paced environment",
    "cutting-edge", "state-of-the-art", "seamless", "seamlessly", "robust", "leveraging", "leveraged",
    "spearheaded", "end-to-end solutions", "best practices", "scalable solutions", "innovative solutions",
    "ensuring quality", "ensuring stability", "driving value", "added value", "high-quality", "world-class",
    "in a dynamic environment", "across the delivery cycle", "throughout the development lifecycle",
    # Portuguese
    "alta disponibilidade", "ambiente de alto tráfego", "ambientes de alto tráfego", "em operação internacional",
    "operações de escala internacional", "soluções escaláveis", "soluções robustas", "boas práticas",
    "ciclo de entrega", "garantindo estabilidade", "garantindo qualidade", "garantindo alta",
    "agregando valor", "de ponta", "alto nível", "de forma eficiente", "de forma eficaz",
    "ambiente dinâmico", "visão de produto", "orientada a resultados",
]
