"""Scoring and filtering. Pure keyword logic: no LLM, no network, fully testable.

Rules in short:
  * Europe/UK roles need a visa/relocation signal to rank as "sponsorship signalled";
    otherwise they only appear if they score high, in a "verify first" section.
  * Any role that says it will NOT sponsor is dropped in Europe, UK, USA and Australia.
  * Citizenship / security-clearance roles are always dropped.
  * Worldwide-remote roles skip the sponsorship check (whether you may contract
    from your country is your own call).
"""
import re

SECTION_ORDER = ["sponsor", "remote", "us_au", "eu_unclear"]

SECTION_TITLES = {
    "sponsor": "Sponsorship or relocation signalled",
    "remote": "Remote, no location restriction",
    "us_au": "USA / Australia - confirm visa transfer",
    "eu_unclear": "Europe / UK - sponsorship unclear, verify before applying",
}

POSITIVE_SPONSOR = [
    "visa sponsorship", "sponsor visa", "sponsor your visa", "visa support",
    "we sponsor", "sponsorship available", "sponsorship is available",
    "sponsorship provided", "work permit support", "work permit provided",
    "relocation package", "relocation support", "relocation assistance",
    "relocation provided", "relocation bonus", "we offer relocation",
    "help with relocation", "visa and relocation", "eu blue card", "blue card",
    "h-1b transfer", "h1b transfer", "h-1b sponsorship", "h1b sponsorship",
    "visa sponsored", "employer sponsored", "employer-sponsored",
]

NEGATIVE_SPONSOR = [
    "no sponsorship", "no visa sponsorship", "without sponsorship",
    "unable to sponsor", "cannot sponsor", "can't sponsor", "not able to sponsor",
    "will not sponsor", "won't sponsor", "do not sponsor", "does not sponsor",
    "not offer sponsorship", "not provide sponsorship", "not provide visa",
    "no visa support", "sponsorship is not available", "sponsorship not available",
    "must have the right to work", "must have right to work",
    "valid work permit required", "existing right to work",
    "eligible to work in the eu", "authorized to work in the",
    "authorised to work in the", "work authorization required",
]

CITIZEN_ONLY = [
    "citizens only", "citizen only", "us citizen", "u.s. citizen",
    "must be a citizen", "security clearance", "clearance required",
    "australian citizen", "nv1", "nv2", "baseline clearance", "public trust",
]

CONTRACT_WORDS = ["contract", "contractor", "freelance", "b2b", "interim"]

WORLDWIDE_HINTS = ["worldwide", "anywhere", "global"]
US_HINTS = ["usa", "united states", "north america", "u.s."]
UK_HINTS = ["united kingdom", "uk"]
EUROPE_HINTS = [
    "europe", "emea", "germany", "poland", "netherlands", "france", "spain",
    "italy", "austria", "belgium", "ireland", "sweden", "denmark", "finland",
    "portugal", "switzerland", "czech", "romania",
]


def _norm(text):
    text = (text or "").lower().replace("’", "'")
    return re.sub(r"\s+", " ", text)


def _has(text, phrase):
    pattern = r"(?<![a-z0-9])" + re.escape(phrase.lower()) + r"(?![a-z0-9])"
    return re.search(pattern, text) is not None


def _any(text, phrases):
    return any(_has(text, p) for p in phrases)


def region_for(job, cfg):
    code = (job.country or "").upper()
    if code == "US":
        return "US"
    if code == "AU":
        return "AU"
    if code in ("GB", "UK"):
        return "UK"
    if code == "EU" or code in cfg["regions"]["eu_country_codes"]:
        return "EU"
    if code == "REMOTE":
        loc = _norm(job.location)
        worldwide = loc == "" or _any(loc, WORLDWIDE_HINTS)
        if worldwide:
            return "REMOTE"
        if _any(loc, US_HINTS):
            return "US"
        if _has(loc, "australia"):
            return "AU"
        if _any(loc, UK_HINTS):
            return "UK"
        if _any(loc, EUROPE_HINTS):
            return "EU"
    return "OTHER"


def evaluate(job, cfg):
    """Fill in score/section/flags on the job. section == "" means rejected."""
    profile, regions, thresholds = cfg["profile"], cfg["regions"], cfg["scoring"]
    title = _norm(job.title)
    text = _norm(" ".join([job.title, job.description, " ".join(job.tags), job.job_type]))

    job.region = region_for(job, cfg)
    job.contract = _any(text, CONTRACT_WORDS)
    job.remote = job.remote or _has(text, "remote")
    job.flags, job.reasons, job.section, job.score = [], [], "", 0

    def reject(reason):
        job.section, job.score, job.reasons = "", 0, [reason]
        return job

    if _any(title, profile["exclude_title"]):
        return reject("excluded title")
    if not _any(title, profile["title_must_contain_any"]):
        return reject("title not architect/lead level")
    if not _has(text, "azure"):
        return reject("no Azure mention")
    if job.region == "OTHER":
        return reject("region not workable")
    if _any(text, CITIZEN_ONLY):
        return reject("citizenship or clearance restriction")

    positive = [p for p in POSITIVE_SPONSOR if _has(text, p)]
    negative = [p for p in NEGATIVE_SPONSOR if _has(text, p)]
    if positive and negative:
        job.sponsorship = "unknown"
        job.reasons.append("mixed sponsorship signals")
    elif positive:
        job.sponsorship = "yes"
    elif negative:
        job.sponsorship = "no"
    else:
        job.sponsorship = "unknown"

    if job.sponsorship == "no" and job.region in regions["sponsorship_matters_regions"]:
        return reject("states no sponsorship")

    score = 0
    if _any(title, profile["target_titles"]):
        score += 30
    elif _has(title, "architect"):
        score += 15
    if _any(title, ["principal", "lead", "staff", "senior", "head"]):
        score += 5
    must = [k for k in profile["must_have"] if _has(text, k)]
    score += min(6 * len(must), 36)
    bonus = [k for k in profile["bonus"] if _has(text, k)]
    score += min(3 * len(bonus), 12)

    if job.remote:
        score += 8
        job.flags.append("REMOTE")
    if job.contract:
        job.flags.append("CONTRACT")
    if job.sponsorship == "yes":
        score += 25
        job.flags.insert(0, "SPONSOR")
    elif job.region in regions["needs_sponsorship_regions"]:
        score -= 15
        job.flags.insert(0, "CHECK-SPONSORSHIP")

    if job.sponsorship == "yes":
        section = "sponsor"
    elif job.region == "REMOTE":
        section = "remote"
    elif job.region in ("US", "AU"):
        section = "us_au"
    else:
        section = "eu_unclear"

    needed = thresholds["min_score_unclear"] if section == "eu_unclear" else thresholds["min_score"]
    if score < needed:
        return reject(f"score {score} below {needed}")

    job.score, job.section = score, section
    job.reasons = [f"matched: {', '.join(must + bonus) or 'title only'}"] + job.reasons
    return job


def select_jobs(jobs, cfg, seen=frozenset()):
    """Dedupe, score, drop already-seen jobs, rank and cap each section."""
    sections = {key: [] for key in SECTION_ORDER}
    taken = set()
    for job in jobs:
        key = job.url or f"{job.title}|{job.company}"
        if key in taken or key in seen:
            continue
        taken.add(key)
        evaluate(job, cfg)
        if job.section:
            sections[job.section].append(job)
    cap = cfg["scoring"]["max_per_section"]
    for key in sections:
        sections[key].sort(key=lambda j: j.score, reverse=True)
        sections[key] = sections[key][:cap]
    return sections
