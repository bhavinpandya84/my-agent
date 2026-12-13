"""Run with:  python -m agents.job_radar [--dry-run]"""
import argparse
import datetime
import json
import os
import tomllib
from pathlib import Path

from . import digest, scoring, sources

HERE = Path(__file__).parent


def load_config(path):
    with open(path, "rb") as fh:
        return tomllib.load(fh)


def load_seen(path):
    try:
        return set(json.loads(Path(path).read_text()))
    except (OSError, ValueError):
        return set()


def save_seen(path, seen):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(sorted(seen)))


def collect(cfg, env, get=sources.get_json):
    src = cfg["sources"]
    jobs = []
    try:
        jobs += sources.fetch_arbeitnow(src["arbeitnow_pages"], get=get)
    except Exception as exc:
        print(f"[arbeitnow] failed: {exc}")
    if env.get("ADZUNA_APP_ID") and env.get("ADZUNA_APP_KEY"):
        jobs += sources.fetch_adzuna(
            env["ADZUNA_APP_ID"], env["ADZUNA_APP_KEY"],
            src["adzuna_countries"], src["adzuna_queries"],
            pages=src["adzuna_pages"], max_days_old=src["adzuna_max_days_old"], get=get,
        )
    else:
        print("[adzuna] skipped: ADZUNA_APP_ID / ADZUNA_APP_KEY not set")
    jobs += sources.fetch_remotive(src["remotive_searches"], get=get)
    return jobs


def main(argv=None):
    parser = argparse.ArgumentParser(description="Daily Azure job digest")
    parser.add_argument("--config", default=str(HERE / "config.toml"))
    parser.add_argument("--state", default=".state/seen.json")
    parser.add_argument("--out", default="output")
    parser.add_argument("--dry-run", action="store_true",
                        help="print and save the digest, do not email or update seen-jobs state")
    args = parser.parse_args(argv)

    cfg = load_config(args.config)
    Path(args.state).parent.mkdir(parents=True, exist_ok=True)
    seen = load_seen(args.state)

    jobs = collect(cfg, os.environ)
    print(f"fetched {len(jobs)} postings")
    sections = scoring.select_jobs(jobs, cfg, seen)
    today = datetime.date.today().isoformat()
    text, html_body = digest.build_digest(sections, today)

    Path(args.out).mkdir(parents=True, exist_ok=True)
    Path(args.out, "digest.md").write_text(text, encoding="utf-8")
    print(text)

    user = os.environ.get("GMAIL_ADDRESS")
    password = os.environ.get("GMAIL_APP_PASSWORD")
    if args.dry_run or not (user and password):
        if not args.dry_run:
            print("email skipped: GMAIL_ADDRESS / GMAIL_APP_PASSWORD not set")
        return 0

    total = sum(len(v) for v in sections.values())
    digest.send_email(f"Job Radar {today}: {total} matches", text, html_body,
                      os.environ.get("DIGEST_TO", user), user, password)
    for jobs_in in sections.values():
        seen.update(j.url or f"{j.title}|{j.company}" for j in jobs_in)
    save_seen(args.state, seen)
    print("digest emailed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
