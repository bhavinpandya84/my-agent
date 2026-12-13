import html
import smtplib
from email.message import EmailMessage

from .scoring import SECTION_ORDER, SECTION_TITLES


def _line(job):
    where = job.location or job.region
    flags = f" [{', '.join(job.flags)}]" if job.flags else ""
    company = f" - {job.company}" if job.company else ""
    return f"{job.title}{company} ({where}){flags} score {job.score}"


def build_digest(sections, run_date):
    total = sum(len(v) for v in sections.values())
    text = [f"Job Radar {run_date}: {total} new matches", ""]
    rows = [f"<h2>Job Radar {html.escape(run_date)}: {total} new matches</h2>"]
    if total == 0:
        text.append("Nothing new today.")
        rows.append("<p>Nothing new today.</p>")
    for key in SECTION_ORDER:
        jobs = sections.get(key) or []
        if not jobs:
            continue
        text += [SECTION_TITLES[key].upper(), ""]
        rows.append(f"<h3>{html.escape(SECTION_TITLES[key])}</h3><ul>")
        for job in jobs:
            text += [f"- {_line(job)}", f"  {job.url}", ""]
            rows.append(
                f'<li><a href="{html.escape(job.url, quote=True)}">{html.escape(job.title)}</a>'
                f" - {html.escape(job.company)} ({html.escape(job.location or job.region)})"
                f" <b>{html.escape(', '.join(job.flags))}</b> score {job.score}</li>"
            )
        rows.append("</ul>")
    return "\n".join(text), "\n".join(rows)


def send_email(subject, text, html_body, to_addr, user, password):
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = user
    msg["To"] = to_addr
    msg.set_content(text)
    msg.add_alternative(html_body, subtype="html")
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as smtp:
        smtp.login(user, password)
        smtp.send_message(msg)
