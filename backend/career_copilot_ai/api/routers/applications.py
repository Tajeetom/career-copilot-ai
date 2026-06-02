from __future__ import annotations

import json
import random
import smtplib
import string
from datetime import datetime, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from career_copilot_ai.core.config import settings

router = APIRouter()

# ── Disk-backed application store ─────────────────────────────────────────────
_APPS_FILE = Path("/tmp/career_copilot_uploads/applications.json")
_APPS_FILE.parent.mkdir(parents=True, exist_ok=True)


def _load_apps() -> list[dict]:
    try:
        if _APPS_FILE.exists():
            return json.loads(_APPS_FILE.read_text(encoding="utf-8"))
    except Exception:
        pass
    return []


def _save_apps(apps: list[dict]) -> None:
    try:
        _APPS_FILE.write_text(json.dumps(apps, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


APPLICATIONS: list[dict] = _load_apps()


def _generate_app_number() -> str:
    today = datetime.now(timezone.utc).strftime("%Y%m%d")
    suffix = "".join(random.choices(string.ascii_uppercase + string.digits, k=6))
    return f"APP-{today}-{suffix}"


# ── Pydantic models ────────────────────────────────────────────────────────────

class ApplicationItem(BaseModel):
    id: str
    job_id: str
    job_title: str
    company: str
    status: str
    application_number: str = ""
    salary: str = ""
    source: str = ""
    location: str = ""
    apply_url: str = ""
    applied_at: datetime | None = None
    notes: str = ""
    user_email: str = ""
    user_name: str = ""


class ApplicationListResponse(BaseModel):
    applications: list[ApplicationItem]


class CreateApplicationRequest(BaseModel):
    job_id: str = Field(min_length=1)
    resume_version_id: str | None = None
    status: str = "draft"


class CreateApplicationResponse(BaseModel):
    application_id: str
    application_number: str
    status: str
    created_at: datetime


class SyncApplicationRequest(BaseModel):
    """Frontend pushes its full localStorage application list here."""
    applications: list[dict]
    user_email: str = ""


class EmailConfirmationRequest(BaseModel):
    to_email: str
    to_name: str
    company: str
    position: str
    application_number: str
    salary: str = ""


class EmailConfirmationResponse(BaseModel):
    sent: bool
    message: str


class ApplicationEventRequest(BaseModel):
    event_type: str = Field(min_length=1)
    from_status: str | None = None
    to_status: str | None = None
    notes: str | None = None


class ApplicationEventResponse(BaseModel):
    application_id: str
    event_id: str
    event_type: str
    created_at: datetime


# ── Email helper ───────────────────────────────────────────────────────────────

def _send_email(to_email: str, subject: str, html_body: str) -> tuple[bool, str]:
    if not settings.smtp_username or not settings.smtp_password:
        return False, "Email not configured — set SMTP_USERNAME and SMTP_PASSWORD in .env"
    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = settings.email_from
        msg["To"] = to_email
        msg.attach(MIMEText(html_body, "html"))
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port) as server:
            server.starttls()
            server.login(settings.smtp_username, settings.smtp_password)
            server.sendmail(settings.email_from, to_email, msg.as_string())
        return True, f"Sent to {to_email}"
    except Exception as exc:
        return False, f"Email error: {exc}"


# ── Routes ─────────────────────────────────────────────────────────────────────

@router.get("", response_model=ApplicationListResponse)
def list_applications(user_email: str = "") -> ApplicationListResponse:
    """Return all applications, optionally filtered by user_email."""
    def _match(a: dict) -> bool:
        if not isinstance(a, dict) or not a.get("id"):
            return False
        if user_email:
            return (a.get("user_email", "") or "").lower() == user_email.lower()
        return True
    items = [ApplicationItem(**a) for a in APPLICATIONS if _match(a)]
    return ApplicationListResponse(applications=items)


@router.post("", response_model=CreateApplicationResponse)
def create_application(payload: CreateApplicationRequest) -> CreateApplicationResponse:
    created_at = datetime.now(timezone.utc)
    application_id = f"app_{len(APPLICATIONS) + 1:05d}"
    application_number = _generate_app_number()
    record = {
        "id": application_id,
        "job_id": payload.job_id,
        "job_title": "New application",
        "company": "",
        "status": payload.status,
        "application_number": application_number,
        "applied_at": created_at.isoformat(),
        "notes": "",
        "salary": "",
        "source": "",
        "location": "",
        "apply_url": "",
        "user_email": "",
        "user_name": "",
    }
    APPLICATIONS.append(record)
    _save_apps(APPLICATIONS)
    return CreateApplicationResponse(
        application_id=application_id,
        application_number=application_number,
        status=payload.status,
        created_at=created_at,
    )


@router.post("/sync")
def sync_applications(payload: SyncApplicationRequest) -> dict:
    """
    Frontend pushes its full application list (from localStorage) here.
    Backend merges by application_number, avoiding duplicates.
    """
    existing_nums = {a.get("application_number") for a in APPLICATIONS if isinstance(a, dict)}
    added = 0
    for app in payload.applications:
        if not isinstance(app, dict):
            continue
        num = app.get("appNumber") or app.get("application_number", "")
        if num and num in existing_nums:
            # Update status/notes if changed
            for existing in APPLICATIONS:
                if isinstance(existing, dict) and existing.get("application_number") == num:
                    existing["status"] = app.get("status", existing.get("status", "applied"))
                    existing["notes"] = app.get("notes", existing.get("notes", ""))
                    if payload.user_email:
                        existing["user_email"] = payload.user_email
            continue
        # New record
        record = {
            "id": app.get("id", f"app_{len(APPLICATIONS)+added+1:05d}"),
            "job_id": app.get("jobId", ""),
            "job_title": app.get("title", ""),
            "company": app.get("company", ""),
            "status": app.get("status", "applied"),
            "application_number": num or _generate_app_number(),
            "applied_at": app.get("appliedAt", datetime.now(timezone.utc).isoformat()),
            "notes": app.get("notes", ""),
            "salary": app.get("salary", ""),
            "source": app.get("source", ""),
            "location": app.get("location", ""),
            "apply_url": app.get("apply_url", ""),
            "user_email": payload.user_email,
            "user_name": "",
        }
        APPLICATIONS.append(record)
        existing_nums.add(record["application_number"])
        added += 1
    _save_apps(APPLICATIONS)
    return {"synced": len(payload.applications), "added": added, "total": len(APPLICATIONS)}


@router.post("/send-confirmation", response_model=EmailConfirmationResponse)
def send_email_confirmation(payload: EmailConfirmationRequest) -> EmailConfirmationResponse:
    """Send application confirmation email with new subject format."""
    salary_part = f" | {payload.salary}" if payload.salary else ""
    subject = f"Appln No. {payload.application_number} | {payload.position} | {payload.company}{salary_part}"

    html_body = f"""
    <div style="font-family:Inter,system-ui,sans-serif;max-width:580px;margin:0 auto;padding:24px">
      <div style="background:linear-gradient(135deg,#6366f1,#818cf8);border-radius:14px;padding:26px;color:#fff;margin-bottom:24px">
        <p style="margin:0 0 4px;opacity:.8;font-size:12px;text-transform:uppercase;letter-spacing:.08em">Application Confirmation</p>
        <h1 style="margin:0 0 6px;font-size:20px;font-weight:800;letter-spacing:-.01em">🎯 {payload.position}</h1>
        <p style="margin:0;font-size:15px;opacity:.9">{payload.company}</p>
      </div>
      <div style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:12px;padding:20px;margin-bottom:20px">
        <table style="width:100%;border-collapse:collapse">
          <tr><td style="padding:8px 0;color:#94a3b8;font-size:11px;text-transform:uppercase;letter-spacing:.06em;font-weight:700;width:140px">Application No.</td>
              <td style="padding:8px 0;font-weight:900;font-size:17px;color:#4f46e5;letter-spacing:.05em">{payload.application_number}</td></tr>
          <tr><td style="padding:8px 0;color:#94a3b8;font-size:11px;text-transform:uppercase;letter-spacing:.06em;font-weight:700">Position</td>
              <td style="padding:8px 0;font-weight:700;color:#0f172a;font-size:14px">{payload.position}</td></tr>
          <tr><td style="padding:8px 0;color:#94a3b8;font-size:11px;text-transform:uppercase;letter-spacing:.06em;font-weight:700">Company</td>
              <td style="padding:8px 0;font-weight:600;color:#1e293b;font-size:14px">{payload.company}</td></tr>
          {f'<tr><td style="padding:8px 0;color:#94a3b8;font-size:11px;text-transform:uppercase;letter-spacing:.06em;font-weight:700">Salary</td><td style="padding:8px 0;font-weight:700;color:#16a34a;font-size:14px">{payload.salary}</td></tr>' if payload.salary else ""}
          <tr><td style="padding:8px 0;color:#94a3b8;font-size:11px;text-transform:uppercase;letter-spacing:.06em;font-weight:700">Applied On</td>
              <td style="padding:8px 0;color:#475569;font-size:14px">{datetime.now(timezone.utc).strftime("%A, %B %d, %Y at %H:%M UTC")}</td></tr>
        </table>
      </div>
      <p style="color:#475569;font-size:13px;line-height:1.6">
        Track your application under <strong>Applications</strong> in CareerCopilot AI.
        You'll receive a daily summary every morning at 6:00 AM.
      </p>
      <p style="color:#94a3b8;font-size:11px;margin-top:24px;border-top:1px solid #f1f5f9;padding-top:16px">
        Sent by CareerCopilot AI · <a href="http://localhost:3001" style="color:#6366f1">Open app</a>
      </p>
    </div>"""

    ok, msg = _send_email(payload.to_email, subject, html_body)
    return EmailConfirmationResponse(sent=ok, message=msg)


class BulkResultItem(BaseModel):
    title: str
    company: str
    success: bool
    app_number: str = ""
    message: str = ""


class BulkSummaryRequest(BaseModel):
    to_email: str
    to_name: str = ""
    results: list[BulkResultItem]


@router.post("/bulk-summary")
def send_bulk_summary(payload: BulkSummaryRequest) -> dict:
    """Send a per-job status email after a bulk auto-apply run."""
    applied  = [r for r in payload.results if r.success]
    failed   = [r for r in payload.results if not r.success]

    rows = "".join(
        f"""<tr style="border-bottom:1px solid #f1f5f9">
          <td style="padding:10px 12px;font-size:13px;font-weight:600;color:#0f172a">{r.title}</td>
          <td style="padding:10px 12px;font-size:13px;color:#475569">{r.company}</td>
          <td style="padding:10px 12px">
            {'<span style="background:#dcfce7;color:#15803d;border-radius:99px;padding:3px 10px;font-size:11px;font-weight:700">✓ Applied</span>'
              if r.success else
             '<span style="background:#fee2e2;color:#dc2626;border-radius:99px;padding:3px 10px;font-size:11px;font-weight:700">✗ Failed</span>'}
          </td>
          <td style="padding:10px 12px;font-size:12px;color:#6366f1;font-weight:700">{r.app_number or "—"}</td>
        </tr>"""
        for r in payload.results
    )

    html_body = f"""
    <div style="font-family:Inter,system-ui,sans-serif;max-width:640px;margin:0 auto;padding:24px">
      <div style="background:linear-gradient(135deg,#6366f1,#818cf8);border-radius:14px;padding:24px;color:#fff;margin-bottom:24px">
        <p style="margin:0 0 4px;opacity:.75;font-size:12px;text-transform:uppercase;letter-spacing:.08em">Bulk Apply Complete</p>
        <h1 style="margin:0 0 6px;font-size:22px;font-weight:900">⚡ {len(payload.results)} Jobs Processed</h1>
        <p style="margin:0;opacity:.9;font-size:14px">
          Hi {payload.to_name or "there"} — here's your application summary.
        </p>
      </div>

      <!-- Stats -->
      <div style="display:flex;gap:12px;margin-bottom:20px">
        <div style="flex:1;background:#f0fdf4;border:1px solid #bbf7d0;border-radius:10px;padding:16px;text-align:center">
          <div style="font-size:28px;font-weight:900;color:#15803d">{len(applied)}</div>
          <div style="font-size:12px;color:#15803d;font-weight:600;margin-top:2px">✓ Applied</div>
        </div>
        <div style="flex:1;background:#fef2f2;border:1px solid #fca5a5;border-radius:10px;padding:16px;text-align:center">
          <div style="font-size:28px;font-weight:900;color:#dc2626">{len(failed)}</div>
          <div style="font-size:12px;color:#dc2626;font-weight:600;margin-top:2px">✗ Failed</div>
        </div>
        <div style="flex:1;background:#f8fafc;border:1px solid #e2e8f0;border-radius:10px;padding:16px;text-align:center">
          <div style="font-size:28px;font-weight:900;color:#4f46e5">{len(payload.results)}</div>
          <div style="font-size:12px;color:#4f46e5;font-weight:600;margin-top:2px">Total</div>
        </div>
      </div>

      <!-- Results table -->
      <div style="background:#fff;border:1px solid #e2e8f0;border-radius:12px;overflow:hidden;margin-bottom:20px">
        <table style="width:100%;border-collapse:collapse">
          <thead>
            <tr style="background:#f8fafc">
              <th style="padding:10px 12px;text-align:left;font-size:11px;color:#94a3b8;text-transform:uppercase;letter-spacing:.06em">Role</th>
              <th style="padding:10px 12px;text-align:left;font-size:11px;color:#94a3b8;text-transform:uppercase;letter-spacing:.06em">Company</th>
              <th style="padding:10px 12px;text-align:left;font-size:11px;color:#94a3b8;text-transform:uppercase;letter-spacing:.06em">Status</th>
              <th style="padding:10px 12px;text-align:left;font-size:11px;color:#94a3b8;text-transform:uppercase;letter-spacing:.06em">App No.</th>
            </tr>
          </thead>
          <tbody>{rows}</tbody>
        </table>
      </div>

      <p style="color:#475569;font-size:13px;line-height:1.6">
        Track all your applications under <strong>Applications</strong> in CareerCopilot AI.
        Each CV was individually tailored to the job description before submission.
      </p>
      <p style="color:#94a3b8;font-size:11px;margin-top:20px;border-top:1px solid #f1f5f9;padding-top:16px">
        CareerCopilot AI · <a href="http://localhost:3002" style="color:#6366f1">Open app</a>
      </p>
    </div>"""

    subject = (
        f"⚡ Bulk Apply Complete — {len(applied)}/{len(payload.results)} applied"
        f" | {datetime.now(timezone.utc).strftime('%b %d, %Y')}"
    )
    ok, msg = _send_email(payload.to_email, subject, html_body)
    return {"sent": ok, "message": msg, "applied": len(applied), "failed": len(failed)}


@router.post("/daily-summary")
def send_daily_summary(to_email: str = "") -> dict:
    """
    Send a summary of all applications for the current day.
    Called automatically at 6 AM by the scheduler, or triggered manually.
    """
    email = to_email or settings.smtp_username
    if not email:
        return {"sent": False, "message": "No email address configured"}

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    today_apps = [
        a for a in APPLICATIONS
        if isinstance(a, dict) and (a.get("applied_at", "") or "").startswith(today)
    ]
    all_apps = [a for a in APPLICATIONS if isinstance(a, dict) and a.get("job_title")]

    # Status counts
    status_counts: dict[str, int] = {}
    for a in all_apps:
        s = a.get("status", "applied")
        status_counts[s] = status_counts.get(s, 0) + 1

    status_colors = {
        "applied": "#1d4ed8", "reviewing": "#92400e", "interview": "#065f46",
        "offer": "#14532d", "rejected": "#dc2626",
    }

    rows = "".join(
        f"""<tr style="border-bottom:1px solid #f1f5f9">
          <td style="padding:10px 12px;font-weight:600;color:#0f172a;font-size:13px">{a.get('application_number','—')}</td>
          <td style="padding:10px 12px;font-size:13px">{a.get('job_title','')}</td>
          <td style="padding:10px 12px;font-size:13px;color:#475569">{a.get('company','')}</td>
          <td style="padding:10px 12px;font-size:13px;color:#16a34a;font-weight:600">{a.get('salary','') or '—'}</td>
          <td style="padding:10px 12px">
            <span style="background:{status_colors.get(a.get('status','applied'),'#64748b')}22;
              color:{status_colors.get(a.get('status','applied'),'#64748b')};
              border-radius:99px;padding:3px 10px;font-size:11px;font-weight:700;text-transform:capitalize">
              {a.get('status','applied')}
            </span>
          </td>
        </tr>"""
        for a in all_apps
    )

    today_rows = "".join(
        f"<li style='padding:4px 0;font-size:13px'><strong>{a.get('application_number')}</strong> — "
        f"{a.get('job_title')} @ {a.get('company')}"
        f"{' · ' + a.get('salary') if a.get('salary') else ''}</li>"
        for a in today_apps
    ) or "<li style='color:#94a3b8;font-size:13px'>No applications today.</li>"

    html_body = f"""
    <div style="font-family:Inter,system-ui,sans-serif;max-width:640px;margin:0 auto;padding:24px">
      <div style="background:linear-gradient(135deg,#6366f1,#818cf8);border-radius:14px;padding:24px;color:#fff;margin-bottom:24px">
        <p style="margin:0 0 4px;opacity:.75;font-size:12px;text-transform:uppercase;letter-spacing:.08em">Daily Summary · {datetime.now(timezone.utc).strftime("%A, %B %d, %Y")}</p>
        <h1 style="margin:0;font-size:22px;font-weight:900">📋 Your Job Application Summary</h1>
      </div>

      <!-- Stats row -->
      <div style="display:flex;gap:12px;margin-bottom:20px;flex-wrap:wrap">
        {''.join(f'<div style="flex:1;min-width:100px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:10px;padding:14px;text-align:center"><div style="font-size:22px;font-weight:900;color:{status_colors.get(s,"#64748b")}">{n}</div><div style="font-size:11px;color:#94a3b8;text-transform:capitalize;margin-top:3px">{s}</div></div>' for s,n in status_counts.items())}
      </div>

      <!-- Today's new applications -->
      <div style="background:#f0fdf4;border:1px solid #bbf7d0;border-radius:12px;padding:16px;margin-bottom:20px">
        <h3 style="margin:0 0 10px;font-size:14px;color:#15803d">
          🆕 Applied Today ({len(today_apps)} job{"s" if len(today_apps)!=1 else ""})
        </h3>
        <ul style="margin:0;padding-left:18px">{today_rows}</ul>
      </div>

      <!-- Full applications table -->
      <div style="background:#fff;border:1px solid #e2e8f0;border-radius:12px;overflow:hidden">
        <table style="width:100%;border-collapse:collapse">
          <thead>
            <tr style="background:#f8fafc">
              <th style="padding:10px 12px;text-align:left;font-size:11px;color:#94a3b8;text-transform:uppercase;letter-spacing:.06em">App No.</th>
              <th style="padding:10px 12px;text-align:left;font-size:11px;color:#94a3b8;text-transform:uppercase;letter-spacing:.06em">Role</th>
              <th style="padding:10px 12px;text-align:left;font-size:11px;color:#94a3b8;text-transform:uppercase;letter-spacing:.06em">Company</th>
              <th style="padding:10px 12px;text-align:left;font-size:11px;color:#94a3b8;text-transform:uppercase;letter-spacing:.06em">Salary</th>
              <th style="padding:10px 12px;text-align:left;font-size:11px;color:#94a3b8;text-transform:uppercase;letter-spacing:.06em">Status</th>
            </tr>
          </thead>
          <tbody>{rows}</tbody>
        </table>
      </div>

      <p style="color:#94a3b8;font-size:11px;margin-top:20px;text-align:center">
        CareerCopilot AI · Daily Summary · Sent at 6:00 AM UTC ·
        <a href="http://localhost:3001" style="color:#6366f1">Open app</a>
      </p>
    </div>"""

    subject = f"📋 Daily Job Summary | {len(today_apps)} new · {len(all_apps)} total | {today}"
    ok, msg = _send_email(email, subject, html_body)
    return {"sent": ok, "message": msg, "total": len(all_apps), "today": len(today_apps)}


@router.post("/{application_id}/events", response_model=ApplicationEventResponse)
def add_application_event(application_id: str, payload: ApplicationEventRequest) -> ApplicationEventResponse:
    application = next((a for a in APPLICATIONS if isinstance(a, dict) and a.get("id") == application_id), None)
    if application is None:
        raise HTTPException(status_code=404, detail="Application not found")
    if payload.to_status:
        application["status"] = payload.to_status
        _save_apps(APPLICATIONS)
    created_at = datetime.now(timezone.utc)
    return ApplicationEventResponse(
        application_id=application_id,
        event_id=f"evt_{created_at.timestamp():.0f}",
        event_type=payload.event_type,
        created_at=created_at,
    )
