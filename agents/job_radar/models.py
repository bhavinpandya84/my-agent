from dataclasses import dataclass, field


@dataclass
class Job:
    source: str
    title: str
    company: str = ""
    location: str = ""
    url: str = ""
    description: str = ""
    remote: bool = False
    country: str = ""  # "US", "AU", "GB", "DE"... "EU" (Arbeitnow), "REMOTE" (Remotive)
    job_type: str = ""
    posted: str = ""
    tags: list = field(default_factory=list)

    # filled in by scoring.evaluate()
    region: str = ""
    sponsorship: str = "unknown"  # yes | no | unknown
    contract: bool = False
    score: int = 0
    section: str = ""  # empty string means the job was rejected
    flags: list = field(default_factory=list)
    reasons: list = field(default_factory=list)
