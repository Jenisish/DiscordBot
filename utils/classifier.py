"""
Keyword-based opportunity classifier.
Classifies opportunities into: internship, job, hackathon, or unknown.
"""

KEYWORDS = {
    "internship": [
        "intern", "internship", "interns", "intern program",
        "summer intern", "winter intern", "research intern",
        "student program", "campus drive", "campus recruitment",
        "trainee", "apprenticeship", "fellowship", "stipend",
        "undergraduate opportunity", "graduate program",
        "co-op", "coop", "placement", "industrial training",
    ],
    "job": [
        "hiring", "job", "jobs", "position", "positions",
        "opening", "openings", "role", "roles", "vacancy",
        "vacancies", "recruitment", "career", "careers",
        "full-time", "fulltime", "part-time", "parttime",
        "remote job", "work from home", "wfh",
        "software engineer", "developer", "sde", "swe",
        "data scientist", "data analyst", "ml engineer",
        "devops", "sre", "backend", "frontend", "full stack",
        "apply now", "apply today", "we are hiring",
        "join our team", "looking for", "seeking",
        "lateral hiring", "experienced", "fresher", "freshers",
        "entry level", "mid level", "senior",
        "codevita", "hackerrank", "codechef", "competitive programming",
        "get placed", "placement drive", "hiring challenge",
    ],
    "hackathon": [
        "hackathon", "hackathons", "hack", "hackfest",
        "codeathon", "code jam", "coding competition",
        "programming contest", "tech contest",
        "buildathon", "makeathon", "datathon",
        "game jam", "ai hackathon", "ml hackathon",
        "blockchain hackathon", "web3 hackathon",
        "prize pool", "win prizes", "cash prize",
        "register now", "registration open",
        "submission deadline", "last date to apply",
        "devpost", "unstop", "mlh", "hackthebox",
        "hack mit", "hack berkeley", "hack nyu",
        "major league hacking",
    ],
}

# Source-specific hints (boost confidence)
SOURCE_HINTS = {
    "unstop": {
        "internship": ["internship", "hiring challenge", "placement"],
        "hackathon": ["hackathon", "competition", "coding challenge"],
        "job": ["job", "hiring", "fresher", "experienced"],
    },
    "devpost": {
        "hackathon": ["hackathon"],
    },
    "mlh": {
        "hackathon": ["hackathon", "event"],
    },
    "telegram": {},
    "youtube": {},
}


def classify(title: str, description: str = "", source: str = "") -> dict:
    """
    Classify an opportunity based on keyword matching.

    Returns:
        {
            "category": "internship" | "job" | "hackathon" | "unknown",
            "confidence": float 0.0-1.0,
            "matched_keywords": [str, ...]
        }
    """
    text = f"{title} {description}".lower()
    if not text.strip():
        return {"category": "unknown", "confidence": 0.0, "matched_keywords": []}

    scores = {}
    matched = {}

    for category, keywords in KEYWORDS.items():
        category_score = 0
        category_matches = []
        for kw in keywords:
            if kw in text:
                # Longer keywords get higher weight (more specific)
                weight = len(kw.split())
                category_score += weight
                category_matches.append(kw)
        scores[category] = category_score
        matched[category] = category_matches

    # Apply source hints as a small boost
    source_key = source.lower().split(".")[0] if source else ""
    if source_key in SOURCE_HINTS:
        for cat, hint_kws in SOURCE_HINTS[source_key].items():
            for hk in hint_kws:
                if hk in text and cat in scores:
                    scores[cat] += 0.5

    # Determine winner
    total_score = sum(scores.values())
    if total_score == 0:
        return {"category": "unknown", "confidence": 0.0, "matched_keywords": []}

    best_category = max(scores, key=scores.get)
    best_score = scores[best_category]

    # Check if there's a close second (ambiguous)
    second_score = sorted(scores.values(), reverse=True)[1] if len(scores) > 1 else 0
    if second_score > 0 and best_score - second_score < 1:
        # Ambiguous — lower confidence
        confidence = best_score / total_score * 0.7
    else:
        confidence = best_score / total_score

    return {
        "category": best_category,
        "confidence": round(min(confidence, 1.0), 2),
        "matched_keywords": matched[best_category],
    }
