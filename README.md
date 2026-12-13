# my-agent

Personal agents that work on my behalf. Each agent lives in `agents/<name>/`, has its own
`config.toml`, and runs on a free GitHub Actions schedule.

## Agent 1: Job Radar (`agents/job_radar/`)

Every day it pulls Azure architect / integration / platform roles from three free sources,
scores them against the keywords in `config.toml`, and emails a digest.

| Source | Covers | Key needed |
|---|---|---|
| Arbeitnow | Europe + remote | no |
| Adzuna | USA, Australia, UK, Germany, Netherlands, Poland, France | free app id + key |
| Remotive | remote worldwide (small feed) | no |

The digest has four sections:

1. **Sponsorship or relocation signalled** (any region)
2. **Remote, no location restriction**
3. **USA / Australia - confirm visa transfer**
4. **Europe / UK - sponsorship unclear, verify before applying** (only high-scoring ones)

Rules: a posting that says it will not sponsor is dropped in Europe, UK, USA and Australia;
citizenship or security-clearance roles are always dropped; junior/engineer-level titles are
dropped. Contract/B2B and permanent roles are treated equally (tagged `CONTRACT` when detected).

The agent never applies for anything. It only finds and ranks; you click apply.

### One-time setup

1. **Adzuna key (free):** register at <https://developer.adzuna.com/> and note the `app_id` and `app_key`.
2. **Gmail app password:** turn on 2-Step Verification on your Google account, then create an
   app password at <https://myaccount.google.com/apppasswords>. Never use your normal password.
3. **GitHub secrets:** in the repo go to *Settings -> Secrets and variables -> Actions* and add:
   `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`, `GMAIL_ADDRESS`, `GMAIL_APP_PASSWORD`
   (optional `DIGEST_TO` if the digest should go to another address).
4. **Run it once by hand:** *Actions -> Job Radar -> Run workflow*. After that it runs daily.

### Try it on your PC first (PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m unittest discover -s tests

$env:ADZUNA_APP_ID = "your_id"
$env:ADZUNA_APP_KEY = "your_key"
python -m agents.job_radar --dry-run     # prints the digest, sends nothing
```

`--dry-run` also writes `output/digest.md`. Without the Gmail variables the agent skips the
email and just prints.

### Tuning

Edit `agents/job_radar/config.toml`: target titles, must-have and bonus keywords, countries,
and the score thresholds. If you get too few results, lower `min_score` or `min_score_unclear`.
If you get noise, raise them or add words to `exclude_title`.

### Known limits (be aware)

- Sponsorship detection is keyword based. It can miss or misread a posting, so always read the ad.
- Adzuna returns short snippets, so keyword scoring is weaker for those postings than for Arbeitnow.
- Worldwide-remote roles skip the sponsorship check. Whether you may contract from your country is your decision.
- Seen-job memory uses the Actions cache. If the cache is evicted you may see a job twice.
- **Public repo:** GitHub switches off scheduled workflows after 60 days without repo activity.
  Make a small commit now and then, or re-enable it in the Actions tab.
- **Privacy:** keep your resume, phone number and email out of this repo (the `.gitignore` already
  blocks `resume*`, `.docx` and `.pdf`). Only keywords belong in `config.toml`.

## Adding the next agent

Create `agents/<name>/` with its own `config.toml`, a `__main__.py`, a workflow in
`.github/workflows/`, and tests in `tests/`. Reuse the same pattern: fetch, filter, draft, email.
Agents that write LinkedIn posts should only draft; you review and post them yourself.
