import json
import logging
import re
from datetime import datetime, date, timedelta
from typing import Annotated, List, Optional
from urllib.parse import quote

from fastapi import FastAPI, APIRouter, UploadFile, File, Form, HTTPException, Request, Response, Depends, Body
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
import os
import io

from db import programs_col, sessions_col, mentors_col, seed_if_empty, new_id, now_iso
from excel_utils import time_to_minutes, parse_date_flexible
from attendance_processor import (
    process_attendance, process_attendance_batch, process_feedback_only, parse_teams_export,
    preview_nuveda, process_nuveda,
)
from nuveda_parser import NuvedaFormatError
from schedule_parser import parse_schedule
from sow_export import build_sow_excel, build_provision_excel
from monthly_export import build_monthly_excel
import auth
import audit as audit_mod
import delivery_status as status
import logic
import backup as backup_mod

# Interactive docs/schema hand an attacker a full map of the API surface for free —
# off by default, opt in for local debugging via ENABLE_API_DOCS=true.
_docs_enabled = os.environ.get("ENABLE_API_DOCS", "false").strip().lower() == "true"
app = FastAPI(
    docs_url="/docs" if _docs_enabled else None,
    redoc_url="/redoc" if _docs_enabled else None,
    openapi_url="/openapi.json" if _docs_enabled else None,
)
api = APIRouter(prefix="/api")
logger = logging.getLogger("opshub")
logging.basicConfig(level=logging.INFO)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response

MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July",
               "August", "September", "October", "November", "December"]

_last_backup = {"meta": None}


# --------------------------- Auth models ---------------------------
class LoginIn(BaseModel):
    username: str
    password: str


class ChangePwIn(BaseModel):
    current_password: str
    new_password: str


class UserIn(BaseModel):
    username: str
    password: str
    name: str = ""
    role: str = "team_member"
    shared_program_ids: List[str] = []


class UserUpdateIn(BaseModel):
    name: Optional[str] = None
    role: Optional[str] = None
    password: Optional[str] = None
    shared_program_ids: Optional[List[str]] = None


# --------------------------- Models ---------------------------
class ProgramIn(BaseModel):
    name: str
    client: str
    project_code: str
    team_member: str
    mentors: List[str] = []
    status: str = "active"
    # Share of a session someone has to attend to be marked present. None = leave as it is.
    attendance_threshold: Optional[int] = None
    # Accounts, unlike team_member, which is only a name. Read on create, from admins only;
    # after that they change through PUT /programs/{id}/owner.
    owner_id: Optional[str] = None
    backup_id: Optional[str] = None


class ProgramStatusIn(BaseModel):
    status: str


class ProgramOwnerIn(BaseModel):
    owner_id: Optional[str] = None
    backup_id: Optional[str] = None


class ProgramThresholdIn(BaseModel):
    attendance_threshold: int


class NotNeededIn(BaseModel):
    ref: str  # delivery_status.session_ref: date + module
    reason: str = ""
    undo: bool = False


class SessionKeyIn(BaseModel):
    program_id: str
    ref: str


class DecisionsIn(BaseModel):
    items: List[SessionKeyIn]
    decision: Optional[str] = None  # "count" | "skip" | None (undo)


class MentorReviewIn(BaseModel):
    session_ids: List[str]
    action: str  # "clear" | "keep"


class NoteIn(BaseModel):
    text: str
    program_id: Optional[str] = None
    due_date: Optional[str] = None


class NoteUpdateIn(BaseModel):
    text: Optional[str] = None
    program_id: Optional[str] = None
    due_date: Optional[str] = None
    done: Optional[bool] = None


class SessionIn(BaseModel):
    program_id: Optional[str] = None
    date: str
    planned_date: Optional[str] = None
    start_time: str
    end_time: str
    duration: Optional[float] = None
    topic: Optional[str] = ""
    mentor_name: str


class SessionUpdate(BaseModel):
    date: Optional[str] = None
    # "" clears it (the session is no longer measured against a plan).
    planned_date: Optional[str] = None
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    duration: Optional[float] = None
    topic: Optional[str] = None
    mentor_name: Optional[str] = None


class SessionStatusIn(BaseModel):
    status: str  # "scheduled" | "cancelled"


class MentorIn(BaseModel):
    name: str
    email: str = ""
    phone: str = ""
    notes: str = ""


class MentorUpdate(BaseModel):
    name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    notes: Optional[str] = None
    status: Optional[str] = None


class MentorUnavailabilityIn(BaseModel):
    mentor_name: str
    start_date: str
    end_date: str
    reason: str = ""


class ProvisionMentorIn(BaseModel):
    name: str
    cost_per_hour: float = 0.0


class ProvisionMentorUpdate(BaseModel):
    name: Optional[str] = None
    cost_per_hour: Optional[float] = None


class ProvisionChargeIn(BaseModel):
    month: str
    year: int
    trainer: str
    description: str
    total_cost: float


# --------------------------- Auth dependency aliases ---------------------------
# Annotated form (FastAPI's recommended style): declared once here so every
# route just names the alias instead of repeating Depends(...) at each site.
CurrentUser = Annotated[dict, Depends(auth.current_user_required)]
AdminUser = Annotated[dict, Depends(auth.require_role("admin"))]
TeamUser = Annotated[dict, Depends(auth.require_role("admin", "team_member"))]

# Common documented error responses, composed per-route to match whichever
# HTTPExceptions that route can actually raise.
_R400 = {400: {"description": "Invalid request"}}
_R401 = {401: {"description": "Not authenticated"}}
_R403 = {403: {"description": "Insufficient permissions"}}
_R404 = {404: {"description": "Not found"}}
_R409 = {409: {"description": "Conflict"}}
_R429 = {429: {"description": "Too many attempts"}}

# Pre-merged combos (rather than spreading these inline in each decorator) so the
# route's declared status codes are a single static reference, not a runtime-built
# dict — routes/tests that check documented status codes can follow the reference.
_R403_404 = {**_R404, **_R403}
_R400_404 = {**_R400, **_R404}
_R400_403_404 = {**_R400, **_R404, **_R403}
_R403_404_409 = {**_R404, **_R403, **_R409}
_R400_403_404_409 = {**_R400, **_R404, **_R403, **_R409}
_R401_429 = {**_R429, **_R401}
_R401_403_429 = {**_R429, **_R401, **_R403}

PROGRAM_NOT_FOUND = "Program not found"
SESSION_NOT_FOUND = "Session not found"
MENTOR_NOT_FOUND = "Mentor not found"
XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DATE_FMT_DDMMMYYYY = "%d %b %Y"
DEFAULT_THRESHOLD = 50


# --------------------------- Helpers ---------------------------
def session_hours(s):
    """Billable/scheduled hours for one session. The Start/End Time on the schedule
    is authoritative whenever it's usable — a stored `duration` field (which only
    ever comes from a schedule Excel's Duration/Hours column, never a deliberate
    manual override — there's no UI for that) is a fallback for the rare case where
    a session has no valid start/end time at all, not a value that overrides a real
    clock-time span."""
    st = time_to_minutes(s.get("start_time"))
    en = time_to_minutes(s.get("end_time"))
    if st is not None and en is not None and en > st:
        return round((en - st) / 60.0, 2)
    dur = s.get("duration")
    if dur is not None:
        try:
            return round(float(dur), 2)
        except Exception:
            pass
    return 0.0


def clean_planned_date(value):
    """A planned date as stored on a session: ISO 'YYYY-MM-DD', or None when it's
    blank or unreadable (a bad value just means no variance for that session)."""
    return parse_date_flexible(value) if value not in (None, "") else None


def with_variance(s):
    return {**s, "variance_days": logic.session_variance_days(s)}


def overlaps(a, b):
    return a["_s"] < b["_e"] and b["_s"] < a["_e"]


def conflict_message(mentor_name, conflict):
    """Human-readable 409 message for a check_availability conflict — either an
    existing double-booked session or the mentor being marked unavailable."""
    if conflict["kind"] == "unavailable":
        return (f"Mentor {mentor_name} is marked unavailable from {conflict['start_date']} "
                f"to {conflict['end_date']} ({conflict['reason']}). Please choose a different mentor.")
    return (f"Mentor {mentor_name} is already assigned to {conflict['program_name']} "
            f"from {conflict['start']} to {conflict['end']} on this date. "
            f"Please choose a different mentor or time.")


async def clean_sessions(query=None, include_cancelled=False):
    """The default view of "real" sessions — calendar, clashes, dashboard, SOW,
    provisioning, and mentor workload all read through here, so excluding
    cancelled sessions by default keeps them out of every one of those
    consumers at once. Pass include_cancelled=True for the few places (the
    program edit drawer, a full schedule replace) that need to see/manage
    cancelled sessions too."""
    q = dict(query or {})
    if not include_cancelled:
        q["status"] = {"$ne": "cancelled"}
    out = []
    async for s in sessions_col.find(q, {"_id": 0}):
        out.append(s)
    return out


async def programs_map():
    m = {}
    async for p in programs_col.find({}, {"_id": 0}):
        m[p["id"]] = p
    return m


def _clash_pair(a, b, pmap, dt):
    if not overlaps(a, b):
        return None
    pa = pmap.get(a["program_id"], {})
    pb = pmap.get(b["program_id"], {})
    return {
        "mentor": a["mentor_name"],
        "date": dt,
        "program_a": pa.get("name", "Unknown"),
        "program_b": pb.get("name", "Unknown"),
        "time_a": f"{a['start_time']} - {a['end_time']}",
        "time_b": f"{b['start_time']} - {b['end_time']}",
        "session_a": a["id"],
        "session_b": b["id"],
    }


def _clashes_in_group(group, pmap, dt):
    found = []
    for i in range(len(group)):
        for j in range(i + 1, len(group)):
            clash = _clash_pair(group[i], group[j], pmap, dt)
            if clash:
                found.append(clash)
    return found


async def compute_clashes():
    sessions = await clean_sessions()
    pmap = await programs_map()
    for s in sessions:
        s["_s"] = time_to_minutes(s["start_time"]) or 0
        s["_e"] = time_to_minutes(s["end_time"]) or 0
    by_key = {}
    for s in sessions:
        by_key.setdefault((s["mentor_name"].strip().lower(), s["date"]), []).append(s)
    clashes = []
    for (mentor, dt), group in by_key.items():
        if not mentor:
            continue
        clashes.extend(_clashes_in_group(group, pmap, dt))
    return clashes


# --------------------------- Dashboard ---------------------------
DASHBOARD_MONTHS_BACK = 12  # the dashboard moves between months; further back is All Programs' job


def _attendance_pct(assessed):
    """Everyone present out of everyone enrolled, over the sessions with attendance saved."""
    saved = [a["record"] for a in assessed if a["record"] is not None and a["record"].get("enrolled")]
    enrolled = sum(r["enrolled"] for r in saved)
    return round(100 * sum(r.get("present", 0) for r in saved) / enrolled) if enrolled else None


async def _assessed_by_program(program_ids, today):
    """{program id: its sessions, classified the way All Programs does}"""
    _, linked = await _linked_sessions(program_ids)
    out = {pid: [] for pid in program_ids}
    for o in linked:
        if o["program_id"] in out:
            out[o["program_id"]].append(status.assess(o, today))
    return out


def _progress(assessed, today):
    """How far along one program is, over its whole schedule. Counts are month_counts', so
    they agree with All Programs: whatever still needs checking isn't in them."""
    counts = status.month_counts(assessed)
    ahead = [a for a in assessed if a["bucket"] == "pending" and a["date"] >= today.isoformat()]
    upcoming = ahead[0] if ahead else None
    return {
        "total": counts["total"], "completed": counts["completed"], "missing": counts["missing"],
        "attendance_pct": _attendance_pct(assessed),
        "next": upcoming and {"date": upcoming["date"], "start_time": upcoming["start_time"]},
    }


def _dashboard_session(a, hours, detail):
    return {
        "program_id": a["program_id"], "ref": a["ref"], "date": a["date"],
        "start_time": a["start_time"], "end_time": a["end_time"], "mentors": a["mentors"],
        "module": a["module"] if detail and not status.is_unnamed(a["module"]) else "",
        "reserve": status.is_reserve(a["module"]), "extra": a["extra"],
        "hours": max((hours.get(i, 0) for i in a["session_ids"]), default=0),
        "bucket": a["bucket"], "state": a["state"],
        "present": (a["record"] or {}).get("present", 0), "enrolled": (a["record"] or {}).get("enrolled", 0),
    }


@api.get("/dashboard")
async def dashboard(user: CurrentUser):
    """Every session this user may see, already classified, so the page can switch month,
    client or program without asking again. Same rules as All Programs."""
    visible = await _visible_program_ids(user)
    detail = user["role"] != "viewer"  # viewers get the figures, not what each session was about
    today = date.today()
    names = await _user_names()
    pmap = {pid: p for pid, p in (await programs_map()).items() if visible is None or pid in visible}
    by_program = await _assessed_by_program(list(pmap), today)
    sessions = await clean_sessions({"program_id": {"$in": list(pmap)}})
    hours = {s["id"]: session_hours(s) for s in sessions}

    y, m = divmod(today.year * 12 + today.month - 1 - DASHBOARD_MONTHS_BACK, 12)
    first = date(y, m + 1, 1).isoformat()
    recent = sorted((a for group in by_program.values() for a in group if a["date"] >= first),
                    key=lambda a: (a["date"], a["start_time"], a["module"]))

    own = {s["id"]: s["program_id"] for s in sessions}
    clashes = [{**({"mentor": c["mentor"], "program_a": c["program_a"], "program_b": c["program_b"],
                    "time_a": c["time_a"], "time_b": c["time_b"]} if detail else {}),
                "date": c["date"], "program_ids": [own.get(c["session_a"]), own.get(c["session_b"])]}
               for c in await compute_clashes() if c["session_a"] in own or c["session_b"] in own]

    return {
        "today": today.isoformat(), "first_date": first, "reminders_start": status.reminders_start().isoformat(),
        "programs": [{"id": pid, "name": p["name"], "client": (p.get("client") or "").strip(),
                      "status": p.get("status") or "active",
                      "owner_name": names.get(_program_owner_id(p), "") or p.get("team_member", ""),
                      **_progress(by_program[pid], today)}
                     for pid, p in sorted(pmap.items(), key=lambda kv: (kv[1]["name"].lower(), kv[1].get("client") or ""))],
        "sessions": [_dashboard_session(a, hours, detail) for a in recent],
        "clashes": sorted(clashes, key=lambda c: c["date"]),
    }


# --------------------------- Programs ---------------------------
def _program_owner_id(program):
    """The account a program belongs to: whoever an admin assigned, else whoever uploaded it."""
    return program.get("owner_id") or program.get("created_by")


def _is_program_member(user, program):
    """Owns the program, or is covering for its owner."""
    return user["id"] in (_program_owner_id(program), program.get("backup_id"))


def _can_see_program(user, program):
    return user["role"] != "team_member" or _is_program_member(user, program)


def _assert_program_access(user, program):
    """The programs list already hides other people's programs from a team_member —
    but hiding something from a list view isn't access control if the same record
    is still fully readable/editable by ID. Enforce the same restriction here."""
    if not _can_see_program(user, program):
        raise HTTPException(403, "You don't have access to this program")


async def _visible_program_ids(user):
    """The programs whose figures this user may see, or None for all of them. The calendar
    is the one place that shows everybody everything."""
    if user["role"] != "team_member":
        return None
    return {p["id"] for p in (await programs_map()).values() if _is_program_member(user, p)}


async def _user_names():
    return {u["id"]: u.get("name") or u.get("username") or "" for u in await auth.list_users()}


async def _check_owner_accounts(*ids):
    for uid in ids:
        if not uid:
            continue
        u = await auth.get_user_by_id(uid)
        if not u or u["role"] not in ("admin", "team_member"):
            raise HTTPException(400, "Choose a team member or administrator account")


def _check_threshold(value):
    if not 0 <= value <= 100:
        raise HTTPException(400, "The attendance cut-off has to be between 0 and 100")
    return value


def _program_threshold(p):
    value = p.get("attendance_threshold")
    return DEFAULT_THRESHOLD if value is None else value


async def serialize_program(p, names=None):
    names = await _user_names() if names is None else names
    sess = await clean_sessions({"program_id": p["id"]})
    sess_mentors = {s["mentor_name"].strip() for s in sess if s.get("mentor_name")}
    mentors = list(dict.fromkeys(list(p.get("mentors", [])) + sorted(sess_mentors)))
    return {**p, "session_count": len(sess), "mentors": mentors,
            "variance": logic.variance_summary(sess),
            "attendance_threshold": _program_threshold(p),
            "owner_id": _program_owner_id(p), "owner_name": names.get(_program_owner_id(p), ""),
            "backup_id": p.get("backup_id"), "backup_name": names.get(p.get("backup_id"), "")}


@api.get("/programs")
async def list_programs(request: Request):
    user = await auth.current_user_required(request)
    names = await _user_names()
    programs = [p async for p in programs_col.find({}, {"_id": 0}).sort("created_at", -1) if _can_see_program(user, p)]
    today = date.today()
    assessed = await _assessed_by_program([p["id"] for p in programs], today)
    return [{**await serialize_program(p, names=names), "progress": _progress(assessed[p["id"]], today)} for p in programs]


@api.post("/programs")
async def create_program(body: ProgramIn, request: Request):
    user = await auth.current_user_required(request)
    fields = body.model_dump()
    if user["role"] != "admin":  # only admins hand programs to other people
        fields["owner_id"] = fields["backup_id"] = None
    await _check_owner_accounts(fields["owner_id"], fields["backup_id"])
    fields["owner_id"] = fields["owner_id"] or user["id"]
    fields["attendance_threshold"] = _check_threshold(
        DEFAULT_THRESHOLD if body.attendance_threshold is None else body.attendance_threshold)
    doc = {"id": new_id(), "created_at": now_iso(), "created_by": user["id"], **fields}
    await programs_col.insert_one(doc)
    await audit_mod.log_action(user, "Program created", f"{body.name} ({body.project_code})")
    return await serialize_program({k: v for k, v in doc.items() if k != "_id"})


@api.get("/programs/{program_id}", responses=_R403_404)
async def get_program(program_id: str, user: CurrentUser):
    p = await programs_col.find_one({"id": program_id}, {"_id": 0})
    if not p:
        raise HTTPException(404, PROGRAM_NOT_FOUND)
    _assert_program_access(user, p)
    # include_cancelled: the edit drawer needs to show cancelled sessions too,
    # so ops can see what was cancelled and restore one if it was a mistake.
    sess = await clean_sessions({"program_id": program_id}, include_cancelled=True)
    sess.sort(key=lambda s: (s["date"], s["start_time"]))
    base = await serialize_program(p)
    return {**base, "sessions": [with_variance(s) for s in sess]}


@api.put("/programs/{program_id}", responses=_R403_404)
async def update_program(program_id: str, body: ProgramIn, request: Request):
    user = await auth.current_user_required(request)
    existing = await programs_col.find_one({"id": program_id}, {"_id": 0})
    if not existing:
        raise HTTPException(404, PROGRAM_NOT_FOUND)
    _assert_program_access(user, existing)
    fields = body.model_dump(exclude={"owner_id", "backup_id"})
    if fields["attendance_threshold"] is None:
        del fields["attendance_threshold"]
    else:
        _check_threshold(fields["attendance_threshold"])
    r = await programs_col.update_one({"id": program_id}, {"$set": fields})
    if r.matched_count == 0:
        raise HTTPException(404, PROGRAM_NOT_FOUND)
    p = await programs_col.find_one({"id": program_id}, {"_id": 0})
    await audit_mod.log_action(user, "Program edited", f"{body.name} ({body.project_code})")
    return await serialize_program(p)


@api.delete("/programs/{program_id}", responses=_R403_404)
async def delete_program(program_id: str, request: Request):
    user = await auth.current_user_required(request)
    p = await programs_col.find_one({"id": program_id}, {"_id": 0})
    if not p:
        raise HTTPException(404, PROGRAM_NOT_FOUND)
    _assert_program_access(user, p)
    r = await programs_col.delete_one({"id": program_id})
    if r.deleted_count == 0:
        raise HTTPException(404, PROGRAM_NOT_FOUND)
    await sessions_col.delete_many({"program_id": program_id})
    await audit_mod.log_action(user, "Program deleted", p.get("name", program_id) if p else program_id)
    return {"ok": True}


@api.patch("/programs/{program_id}/status", responses=_R400_403_404)
async def update_program_status(program_id: str, body: ProgramStatusIn, request: Request):
    user = await auth.current_user_required(request)
    if body.status not in ("active", "completed"):
        raise HTTPException(400, "Invalid status")
    p = await programs_col.find_one({"id": program_id}, {"_id": 0})
    if not p:
        raise HTTPException(404, PROGRAM_NOT_FOUND)
    _assert_program_access(user, p)
    await programs_col.update_one({"id": program_id}, {"$set": {"status": body.status}})
    await audit_mod.log_action(user, "Program status changed", f"{p.get('name', program_id)} → {body.status}")
    return {"ok": True}


@api.put("/programs/{program_id}/owner", responses=_R400_404)
async def set_program_owner(program_id: str, body: ProgramOwnerIn, user: AdminUser):
    """Whose workspace the program is in, and who is covering for them. The name shown as
    Team Member / Owner follows, so the calendar's team filter keeps matching."""
    p = await programs_col.find_one({"id": program_id}, {"_id": 0})
    if not p:
        raise HTTPException(404, PROGRAM_NOT_FOUND)
    if not body.owner_id:
        raise HTTPException(400, "Choose who the program belongs to")
    if body.backup_id == body.owner_id:
        raise HTTPException(400, "The owner can't cover for themselves. Choose someone else, or nobody.")
    await _check_owner_accounts(body.owner_id, body.backup_id)
    names = await _user_names()
    fields = {"owner_id": body.owner_id, "backup_id": body.backup_id or None}
    if body.owner_id != _program_owner_id(p):
        fields["team_member"] = names[body.owner_id]
    await programs_col.update_one({"id": program_id}, {"$set": fields})
    await audit_mod.log_action(
        user, "Program owner changed",
        f"{p.get('name')}: owner={names[body.owner_id]}, covering={names.get(body.backup_id, 'nobody')}")
    return await serialize_program({**p, **fields}, names=names)


@api.put("/programs/{program_id}/threshold", responses=_R400_403_404)
async def set_program_threshold(program_id: str, body: ProgramThresholdIn, user: TeamUser):
    p = await programs_col.find_one({"id": program_id}, {"_id": 0})
    if not p:
        raise HTTPException(404, PROGRAM_NOT_FOUND)
    _assert_program_access(user, p)
    await programs_col.update_one(
        {"id": program_id}, {"$set": {"attendance_threshold": _check_threshold(body.attendance_threshold)}})
    await audit_mod.log_action(user, "Attendance cut-off changed",
                               f"{p.get('name')}: {_program_threshold(p)}% to {body.attendance_threshold}%")
    return {"attendance_threshold": body.attendance_threshold}


def _mentor_for_row(row, program):
    """A blank mentor in the schedule stays blank: it's a reserve slot, a kick-off or a
    session nobody has been assigned to yet, and filling in the program's first mentor billed
    them for it. Only a schedule with no mentor column at all takes the program's mentor, and
    only when there is exactly one, so there is nothing to guess."""
    if row["mentor_name"]:
        return row["mentor_name"]
    mentors = program.get("mentors") or []
    if not row.get("mentor_listed", True) and len(mentors) == 1 and not status.activity_label(row["topic"]):
        return mentors[0]
    return ""


async def _sort_schedule_rows(parsed, program):
    """Splits parsed schedule rows into those that can go in and those whose mentor is busy."""
    clean, conflicts = [], []
    for s in parsed:
        mentor = _mentor_for_row(s, program)
        row = {"date": s["date"], "planned_date": s.get("planned_date"),
               "start_time": s["start_time"], "end_time": s["end_time"],
               "duration": s.get("duration"), "topic": s["topic"], "mentor_name": mentor}
        avail = await logic.check_availability(mentor, s["date"], s["start_time"], s["end_time"])
        if avail["available"]:
            clean.append(row)
        else:
            conflicts.append({"session": row, "conflicts": avail["conflicts"]})
    return clean, conflicts


@api.post("/programs/{program_id}/schedule", responses=_R400_403_404)
async def upload_schedule(program_id: str, request: Request, file: Annotated[UploadFile, File(...)]):
    """Parse schedule, check mentor availability, and RETURN clean vs conflicting rows
    (nothing is committed yet — the UI resolves conflicts then calls /sessions/bulk)."""
    user = await auth.current_user_required(request)
    p = await programs_col.find_one({"id": program_id}, {"_id": 0})
    if not p:
        raise HTTPException(404, PROGRAM_NOT_FOUND)
    _assert_program_access(user, p)
    content = await file.read()
    try:
        parsed = parse_schedule(content)
    except Exception as e:
        raise HTTPException(400, f"Could not parse schedule: {e}")

    clean, conflicts = await _sort_schedule_rows(parsed, p)
    await audit_mod.log_action(user, "Schedule Excel uploaded",
                               f"file={file.filename}, program={p.get('name')}, "
                               f"clean={len(clean)}, conflicts={len(conflicts)}")
    return {"clean": clean, "conflicts": conflicts}


@api.post("/programs/{program_id}/schedule/replace", responses=_R400_403_404)
async def replace_schedule(program_id: str, request: Request, file: Annotated[UploadFile, File(...)]):
    """For a program with a lot of schedule changes, re-uploading a fresh Excel is
    faster than editing sessions one by one — this clears the program's existing
    sessions first (each logged as a schedule change, same as a manual delete) so
    the new file's rows are checked for conflicts against every OTHER program's
    sessions, not against the very slots they're about to replace. Nothing from
    the new file is committed yet — same clean/conflicts contract as
    upload_schedule, so the frontend reuses the same resolver + /sessions/bulk
    commit step. The program's own name/client/project code/team/mentors are
    untouched; only its sessions are replaced."""
    user = await auth.current_user_required(request)
    p = await programs_col.find_one({"id": program_id}, {"_id": 0})
    if not p:
        raise HTTPException(404, PROGRAM_NOT_FOUND)
    _assert_program_access(user, p)
    content = await file.read()
    try:
        parsed = parse_schedule(content)
    except Exception as e:
        raise HTTPException(400, f"Could not parse schedule: {e}")

    # include_cancelled: a full replace should clear out cancelled sessions too,
    # not just leave them behind as orphaned records nothing else surfaces.
    existing = await clean_sessions({"program_id": program_id}, include_cancelled=True)
    for s in existing:
        await logic.record_schedule_change(
            program_id, p.get("name", "Unknown"), s["id"], s.get("topic", ""), "removed",
            {f: s.get(f) for f in ("date", "start_time", "end_time", "duration")}, None,
            user.get("name") if user else "Unknown")
    if existing:
        await sessions_col.delete_many({"program_id": program_id})

    clean, conflicts = await _sort_schedule_rows(parsed, p)
    await audit_mod.log_action(
        user, "Schedule Excel re-uploaded (replaced existing sessions)",
        f"file={file.filename}, program={p.get('name')}, "
        f"removed={len(existing)}, clean={len(clean)}, conflicts={len(conflicts)}")
    return {"clean": clean, "conflicts": conflicts, "removed_count": len(existing)}


@api.post("/programs/{program_id}/sessions/bulk", responses=_R403_404)
async def bulk_sessions(program_id: str, request: Request, payload: Annotated[dict, Body(...)]):
    """Commit a list of (already-resolved) sessions; re-checks availability per row."""
    user = await auth.current_user_required(request)
    p = await programs_col.find_one({"id": program_id}, {"_id": 0})
    if not p:
        raise HTTPException(404, PROGRAM_NOT_FOUND)
    _assert_program_access(user, p)
    inserted, skipped = 0, []
    for s in payload.get("sessions", []):
        mentor = (s.get("mentor_name") or "").strip()
        avail = await logic.check_availability(mentor, s["date"], s["start_time"], s["end_time"])
        if not avail["available"]:
            skipped.append({"session": s, "conflicts": avail["conflicts"]})
            continue
        doc = {"id": new_id(), "program_id": program_id,
               "date": s["date"], "start_time": s["start_time"],
               "end_time": s["end_time"], "topic": s.get("topic", ""),
               "mentor_name": mentor, "mentor_confirmed": True}
        if s.get("duration") is not None:
            doc["duration"] = s.get("duration")
        planned = clean_planned_date(s.get("planned_date"))
        if planned:
            doc["planned_date"] = planned
        await sessions_col.insert_one(doc)
        inserted += 1
    await audit_mod.log_action(user, "Schedule committed",
                               f"program={p.get('name')}, inserted={inserted}, skipped={len(skipped)}")
    return {"inserted": inserted, "skipped": skipped}


@api.post("/availability/check")
async def availability_check(user: CurrentUser, payload: Annotated[dict, Body(...)]):
    return await logic.check_availability(
        payload.get("mentor_name", ""), payload.get("date", ""),
        payload.get("start_time", ""), payload.get("end_time", ""),
        payload.get("exclude_session_id"),
    )


# --------------------------- Sessions ---------------------------
@api.post("/sessions", responses=_R400_403_404_409)
async def create_session(body: SessionIn, request: Request):
    if not body.program_id:
        raise HTTPException(400, "program_id required")
    user = await auth.current_user_required(request)
    owner_prog = await programs_col.find_one({"id": body.program_id}, {"_id": 0})
    if not owner_prog:
        raise HTTPException(404, PROGRAM_NOT_FOUND)
    _assert_program_access(user, owner_prog)
    avail = await logic.check_availability(body.mentor_name, body.date, body.start_time, body.end_time)
    if not avail["available"]:
        raise HTTPException(409, conflict_message(body.mentor_name, avail["conflicts"][0]))
    doc = {"id": new_id(), **body.model_dump(), "mentor_confirmed": True}
    doc["planned_date"] = clean_planned_date(body.planned_date)
    if doc["planned_date"] is None:
        doc.pop("planned_date")
    await sessions_col.insert_one(doc)
    await audit_mod.log_action(user, "Session added", f"{body.topic} · {body.date} · {body.mentor_name}")
    return with_variance({k: v for k, v in doc.items() if k != "_id"})


_SCHEDULE_FIELDS = ("date", "start_time", "end_time", "duration")


@api.put("/sessions/{session_id}", responses=_R403_404_409)
async def update_session(session_id: str, body: SessionUpdate, request: Request):
    user = await auth.current_user_required(request)
    upd = {k: v for k, v in body.model_dump().items() if v is not None}
    if "planned_date" in upd:
        # The baseline a session is measured against; "" (or anything unreadable) clears it.
        upd["planned_date"] = clean_planned_date(upd["planned_date"])
    existing = await sessions_col.find_one({"id": session_id}, {"_id": 0})
    if not existing:
        raise HTTPException(404, SESSION_NOT_FOUND)
    owner_prog = await programs_col.find_one({"id": existing.get("program_id")}, {"_id": 0})
    if owner_prog:
        _assert_program_access(user, owner_prog)
    merged = {**existing, **upd}
    avail = await logic.check_availability(merged["mentor_name"], merged["date"],
                                           merged["start_time"], merged["end_time"],
                                           exclude_session_id=session_id)
    if not avail["available"]:
        raise HTTPException(409, conflict_message(merged["mentor_name"], avail["conflicts"][0]))
    rescheduled = any(existing.get(f) != merged.get(f) for f in _SCHEDULE_FIELDS)
    if "mentor_name" in upd:
        upd["mentor_confirmed"] = True
    await sessions_col.update_one({"id": session_id}, {"$set": upd})
    await logic.follow_session(existing.get("program_id"), existing.get("date"), existing.get("topic"),
                               merged.get("date"), merged.get("topic"))
    s = await sessions_col.find_one({"id": session_id}, {"_id": 0})
    if rescheduled:
        p = await programs_col.find_one({"id": existing.get("program_id")}, {"_id": 0})
        await logic.record_schedule_change(
            existing.get("program_id"), p.get("name", "Unknown") if p else "Unknown",
            session_id, s.get("topic", ""), "rescheduled",
            {f: existing.get(f) for f in _SCHEDULE_FIELDS}, {f: merged.get(f) for f in _SCHEDULE_FIELDS},
            user.get("name") if user else "Unknown")
    await audit_mod.log_action(user, "Session edited", f"{s.get('topic')} · {s.get('date')}")
    return with_variance(s)


@api.patch("/sessions/{session_id}/status", responses=_R403_404_409)
async def set_session_status(session_id: str, body: SessionStatusIn, request: Request):
    """Cancelling a session is a placeholder, not a delete — the record (and its
    client/program/mentor context) stays put, but it drops out of the calendar,
    SOW, and mentor-availability checks as if it never happened, and shows up
    in its own "cancelled" notification (kept separate from the general
    reschedule/removal one) since it's the kind of change that silently
    changes a SOW and is easy to miss. Restoring re-checks availability in
    case something else got booked into the freed-up slot in the meantime."""
    user = await auth.current_user_required(request)
    if body.status not in ("scheduled", "cancelled"):
        raise HTTPException(400, "status must be 'scheduled' or 'cancelled'")
    s = await sessions_col.find_one({"id": session_id}, {"_id": 0})
    if not s:
        raise HTTPException(404, SESSION_NOT_FOUND)
    p = await programs_col.find_one({"id": s.get("program_id")}, {"_id": 0})
    if p:
        _assert_program_access(user, p)
    if (s.get("status") or "scheduled") == body.status:
        return with_variance(s)
    if body.status == "scheduled":
        avail = await logic.check_availability(s["mentor_name"], s["date"], s["start_time"], s["end_time"],
                                               exclude_session_id=session_id)
        if not avail["available"]:
            raise HTTPException(409, conflict_message(s["mentor_name"], avail["conflicts"][0]))
    await sessions_col.update_one({"id": session_id}, {"$set": {"status": body.status}})
    updated = await sessions_col.find_one({"id": session_id}, {"_id": 0})
    if body.status == "cancelled":
        await logic.record_schedule_change(
            s.get("program_id"), p.get("name", "Unknown") if p else "Unknown",
            session_id, s.get("topic", ""), "cancelled",
            {f: s.get(f) for f in _SCHEDULE_FIELDS}, None,
            user.get("name") if user else "Unknown")
        await audit_mod.log_action(user, "Session cancelled", f"{s.get('topic')} · {s.get('date')}")
    else:
        await audit_mod.log_action(user, "Session restored", f"{s.get('topic')} · {s.get('date')}")
    return with_variance(updated)


@api.delete("/sessions/{session_id}", responses=_R403_404)
async def delete_session(session_id: str, request: Request):
    user = await auth.current_user_required(request)
    s = await sessions_col.find_one({"id": session_id}, {"_id": 0})
    if not s:
        raise HTTPException(404, SESSION_NOT_FOUND)
    p = await programs_col.find_one({"id": s.get("program_id")}, {"_id": 0})
    if p:
        _assert_program_access(user, p)
    r = await sessions_col.delete_one({"id": session_id})
    if r.deleted_count == 0:
        raise HTTPException(404, SESSION_NOT_FOUND)
    await logic.record_schedule_change(
        s.get("program_id"), p.get("name", "Unknown") if p else "Unknown",
        session_id, s.get("topic", ""), "removed",
        {f: s.get(f) for f in _SCHEDULE_FIELDS}, None,
        user.get("name") if user else "Unknown")
    await audit_mod.log_action(user, "Session deleted", s.get("topic", session_id))
    return {"ok": True}


# --------------------------- Calendar / Clashes ---------------------------
def _sessions_for_month(sessions, pmap, month, year, clash_ids):
    out = []
    for s in sessions:
        try:
            d = datetime.strptime(s["date"], "%Y-%m-%d").date()
        except Exception:
            continue
        if d.month != month or d.year != year:
            continue
        p = pmap.get(s["program_id"], {})
        out.append({
            **s,
            "program_name": p.get("name", "Unknown"),
            "client": p.get("client", ""),
            "project_code": p.get("project_code", ""),
            "team_member": p.get("team_member", ""),
            "has_clash": s["id"] in clash_ids,
        })
    return out


def _merge_comentor_rows(out):
    """A schedule row with co-mentors becomes one session record per mentor —
    SOW billing and clash detection both need that per-mentor granularity —
    but on the calendar it's one occurrence and should show as one entry
    with every mentor's name, not a duplicate block per mentor."""
    merged, order = {}, []
    for s in out:
        key = (s["program_id"], s["date"], s["start_time"], s["end_time"], s.get("topic", ""))
        if key not in merged:
            merged[key] = {**s, "mentor_names": [s["mentor_name"]] if s.get("mentor_name") else []}
            order.append(key)
        else:
            m = merged[key]
            name = s.get("mentor_name")
            if name and name not in m["mentor_names"]:
                m["mentor_names"].append(name)
            m["has_clash"] = m["has_clash"] or s["has_clash"]
    result = []
    for key in order:
        m = merged.pop(key)
        m["mentor_name"] = ", ".join(m["mentor_names"])
        del m["mentor_names"]
        result.append(m)
    return result


@api.get("/calendar")
async def calendar(month: int, year: int, user: CurrentUser):
    pmap = await programs_map()
    sessions = await clean_sessions()
    clashes = await compute_clashes()
    clash_ids = set()
    for c in clashes:
        clash_ids.add(c["session_a"])
        clash_ids.add(c["session_b"])

    out = _sessions_for_month(sessions, pmap, month, year, clash_ids)
    result = _merge_comentor_rows(out)
    return {"sessions": result, "clashes": clashes}


@api.get("/clashes")
async def get_clashes(user: CurrentUser):
    return {"clashes": await compute_clashes()}


@api.get("/schedule-changes/recent")
async def schedule_changes_recent(user: CurrentUser):
    visible = await _visible_program_ids(user)
    changes = await logic.recent_schedule_changes(days=7)
    return {"changes": [c for c in changes if visible is None or c["program_id"] in visible]}


@api.get("/meta")
async def meta(user: CurrentUser):
    pmap = await programs_map()
    sessions = await clean_sessions()
    mentors = set()
    team_members = set()
    scheduled = {s["program_id"] for s in sessions}
    for p in pmap.values():
        mentors.update(p.get("mentors", []))
        if p.get("team_member"):
            team_members.add(p["team_member"])
    for s in sessions:
        if s.get("mentor_name"):
            mentors.add(s["mentor_name"].strip())
    async for d in mentors_col.find({}, {"_id": 0, "name": 1}):
        if d.get("name"):
            mentors.add(d["name"].strip())
    return {
        "mentors": sorted(m for m in mentors if m),
        "team_members": sorted(t for t in team_members if t),
        # has_schedule: attendance can only be recorded for a program whose schedule
        # is in the tool, so its program pickers need to say which ones aren't ready.
        # mine: whether this user can work on it. The calendar needs every program; the
        # attendance and SOW pickers only offer these.
        "programs": [{"id": p["id"], "name": p["name"], "client": (p.get("client") or "").strip(),
                      "has_schedule": p["id"] in scheduled,
                      "mine": _can_see_program(user, p), "attendance_threshold": _program_threshold(p)}
                     for p in sorted(pmap.values(), key=lambda x: (x["name"], x.get("client") or ""))],
    }


# --------------------------- Mentors ---------------------------
def _aggregate_mentor_activity(pmap, sessions):
    """{mentor_name: {sessions, programs}} from program rosters + actual scheduled sessions."""
    agg = {}
    for p in pmap.values():
        for m in p.get("mentors", []):
            m = m.strip()
            if not m:
                continue
            agg.setdefault(m, {"sessions": 0, "programs": set()})
            agg[m]["programs"].add(p["name"])
    for s in sessions:
        m = (s.get("mentor_name") or "").strip()
        if not m:
            continue
        agg.setdefault(m, {"sessions": 0, "programs": set()})
        agg[m]["sessions"] += 1
        prog = pmap.get(s["program_id"])
        if prog:
            agg[m]["programs"].add(prog["name"])
    return agg


def _merge_mentor_directory(agg, directory):
    out = []
    for name in set(agg.keys()) | set(directory.keys()):
        d = directory.get(name, {})
        a = agg.get(name, {"sessions": 0, "programs": set()})
        out.append({
            "id": d.get("id"),
            "name": name,
            "email": d.get("email", ""),
            "phone": d.get("phone", ""),
            "notes": d.get("notes", ""),
            "status": d.get("status", "active"),
            "sessions_count": a["sessions"],
            "programs": sorted(a["programs"]),
            "source": "directory" if name in directory else "schedule",
            "created_at": d.get("created_at"),
        })
    out.sort(key=lambda x: x["name"].lower())
    return out


@api.get("/mentors")
async def list_mentors(user: CurrentUser):
    pmap = await programs_map()
    sessions = await clean_sessions()
    agg = _aggregate_mentor_activity(pmap, sessions)

    directory = {}
    async for d in mentors_col.find({}, {"_id": 0}):
        directory[d["name"]] = d

    return _merge_mentor_directory(agg, directory)


@api.post("/mentors", responses=_R400)
async def add_mentor(body: MentorIn, request: Request):
    user = await auth.current_user_required(request)
    name = body.name.strip()
    if not name:
        raise HTTPException(400, "Name is required")
    existing = await mentors_col.find_one({"name": {"$regex": f"^{re.escape(name)}$", "$options": "i"}})
    if existing:
        raise HTTPException(409, "A mentor with this name already exists in the directory")
    doc = {
        "id": new_id(), "name": name, "email": body.email.strip(), "phone": body.phone.strip(),
        "notes": body.notes.strip(), "status": "active",
        "created_at": now_iso(), "created_by": user["id"] if user else None,
    }
    await mentors_col.insert_one(doc)
    await audit_mod.log_action(user, "Mentor added", name)
    return {k: v for k, v in doc.items() if k != "_id"}


@api.put("/mentors/{mentor_id}", responses=_R400_404)
async def edit_mentor(mentor_id: str, body: MentorUpdate, request: Request):
    user = await auth.current_user_required(request)
    upd = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    if "name" in upd:
        upd["name"] = upd["name"].strip()
        if not upd["name"]:
            raise HTTPException(400, "Name cannot be empty")
    if not upd:
        raise HTTPException(400, "Nothing to update")
    r = await mentors_col.update_one({"id": mentor_id}, {"$set": upd})
    if r.matched_count == 0:
        raise HTTPException(404, MENTOR_NOT_FOUND)
    await audit_mod.log_action(user, "Mentor updated", mentor_id)
    return {"ok": True}


@api.delete("/mentors/{mentor_id}", responses=_R404)
async def remove_mentor(mentor_id: str, request: Request):
    user = await auth.current_user_required(request)
    r = await mentors_col.delete_one({"id": mentor_id})
    if r.deleted_count == 0:
        raise HTTPException(404, MENTOR_NOT_FOUND)
    await audit_mod.log_action(user, "Mentor removed", mentor_id)
    return {"ok": True}


@api.get("/mentor-unavailability")
async def get_mentor_unavailability(user: CurrentUser, mentor: str = ""):
    return await logic.list_mentor_unavailability(mentor_name=mentor or None)


@api.post("/mentor-unavailability", responses=_R400)
async def add_mentor_unavailability(body: MentorUnavailabilityIn, request: Request):
    user = await auth.current_user_required(request)
    mentor_name = body.mentor_name.strip()
    if not mentor_name:
        raise HTTPException(400, "Mentor name is required")
    if body.start_date > body.end_date:
        raise HTTPException(400, "Start date must be on or before end date")
    doc = await logic.add_mentor_unavailability(
        mentor_name, body.start_date, body.end_date, body.reason,
        user["id"] if user else None,
    )
    await audit_mod.log_action(user, "Mentor marked unavailable",
                                f"{mentor_name} ({body.start_date} to {body.end_date})")
    return doc


@api.delete("/mentor-unavailability/{period_id}", responses=_R404)
async def remove_mentor_unavailability(period_id: str, request: Request):
    user = await auth.current_user_required(request)
    ok = await logic.delete_mentor_unavailability(period_id)
    if not ok:
        raise HTTPException(404, "Unavailability period not found")
    await audit_mod.log_action(user, "Mentor unavailability removed", period_id)
    return {"ok": True}


# --------------------------- SOW ---------------------------
def _month_to_int(month):
    try:
        return int(month)
    except (ValueError, TypeError):
        for i, n in enumerate(MONTH_NAMES, start=1):
            if n.lower() == str(month).lower():
                return i
    return None


def _sow_session_excluded(s, mnum, year, mentor_filter, program_filter, include_names, exclude_names):
    """Whether this session should be left out of the SOW/Provision aggregation."""
    try:
        d = datetime.strptime(s["date"], "%Y-%m-%d").date()
    except Exception:
        return True
    if mnum and d.month != mnum:
        return True
    if year and d.year != int(year):
        return True
    mname = (s.get("mentor_name") or "").strip()
    if not mname:  # nobody to bill for it: a reserve slot, or a mentor still to be assigned
        return True
    if include_names is not None and mname not in include_names:
        return True
    if exclude_names is not None and mname in exclude_names:
        return True
    if mentor_filter and mname not in mentor_filter:
        return True
    if program_filter and s.get("program_id") not in program_filter:
        return True
    return False


def _billing_row_for(agg, s, pmap, month_label):
    mname = s.get("mentor_name", "")
    p = pmap.get(s["program_id"], {})
    key = (mname, s["program_id"])
    if key not in agg:
        agg[key] = {"mentor": mname,
                    "program_id": s["program_id"],
                    "program_name": p.get("name", "Unknown"),
                    "project_code": p.get("project_code", ""),
                    "client": p.get("client", ""),
                    "month": month_label,
                    "sessions_conducted": 0, "total_hours": 0.0,
                    "_dates": set()}
    return agg[key]


def _aggregate_sow_sessions(sessions, pmap, mnum, year, month_label, mentor_filter, program_filter,
                            include_names=None, exclude_names=None):
    """Groups sessions into per (mentor, program) billing rows, applying the month/year
    window plus optional mentor/program filters and an include/exclude mentor-name set
    (Provision vs. regular SOW use opposite sides of that same filter)."""
    agg = {}
    for s in sessions:
        if _sow_session_excluded(s, mnum, year, mentor_filter, program_filter, include_names, exclude_names):
            continue
        row = _billing_row_for(agg, s, pmap, month_label)
        row["sessions_conducted"] += 1
        row["total_hours"] += session_hours(s)
        row["_dates"].add(s["date"])
    return agg


def _finalize_billing_row(row):
    """Rolls up a row's collected _dates into total_hours/dates/start_date/end_date,
    shared by the regular SOW and Provision exports (see build_sow_data /
    build_provision_data) since both produce the same per-row date fields."""
    row["total_hours"] = round(row["total_hours"], 2)
    # format dates like "2 May, 9 May, 16 May"
    sorted_dates = sorted(row.pop("_dates"))
    row["dates"] = ", ".join(
        datetime.strptime(d, "%Y-%m-%d").strftime("%-d %b") for d in sorted_dates
    )
    row["start_date"] = datetime.strptime(sorted_dates[0], "%Y-%m-%d").strftime(DATE_FMT_DDMMMYYYY)
    row["end_date"] = datetime.strptime(sorted_dates[-1], "%Y-%m-%d").strftime(DATE_FMT_DDMMMYYYY)
    row["project_manager"] = "Santosh"


async def build_sow_data(month, year, mentors, programs, visible=None):
    """visible: the program ids this user may bill for (None = all)."""
    mnum = _month_to_int(month)
    mentor_filter = [m for m in (mentors or "").split(",") if m] if mentors else None
    program_filter = [p for p in (programs or "").split(",") if p] if programs else None
    pmap = await programs_map()
    sessions = [s for s in await clean_sessions() if visible is None or s.get("program_id") in visible]
    month_label = f"{MONTH_NAMES[mnum-1]} {year}" if mnum else str(year)
    # Provision mentors are billed separately (see build_provision_data) — keep
    # them out of the regular SOW so nobody gets billed for the same hours twice.
    provision_names = {m["name"] for m in await logic.list_provision_mentors()}

    agg = _aggregate_sow_sessions(sessions, pmap, mnum, year, month_label, mentor_filter, program_filter,
                                  exclude_names=provision_names)

    by_mentor = {}
    for row in agg.values():
        _finalize_billing_row(row)
        by_mentor.setdefault(row["mentor"], []).append(row)

    grouped = []
    for mentor in sorted(by_mentor.keys()):
        rows = sorted(by_mentor[mentor], key=lambda r: r["program_name"])
        grouped.append({
            "mentor": mentor,
            "rows": rows,
            "subtotal_sessions": sum(r["sessions_conducted"] for r in rows),
            "subtotal_hours": round(sum(r["total_hours"] for r in rows), 2),
        })
    grand = {
        "sessions": sum(g["subtotal_sessions"] for g in grouped),
        "hours": round(sum(g["subtotal_hours"] for g in grouped), 2),
    }
    return grouped, grand, month_label


@api.get("/sow")
async def sow(request: Request, month: str, year: int, mentors: str = "", programs: str = ""):
    user = await auth.current_user_required(request)
    visible = await _visible_program_ids(user)
    grouped, grand, month_label = await build_sow_data(month, year, mentors, programs, visible)
    want_mentors = {m for m in mentors.split(",") if m}
    want_programs = {p for p in programs.split(",") if p}

    def in_scope(program_id, mentor=None):
        return ((visible is None or program_id in visible)
                and (not want_programs or program_id in want_programs)
                and (mentor is None or not want_mentors or mentor in want_mentors))

    changes = await logic.diff_sow_changes(month_label, year, grouped, in_scope)
    no_mentor = await _sessions_without_mentor(_month_to_int(month), year, in_scope)
    await logic.sow_records_col.insert_one({
        "id": new_id(), "month": month_label, "mentors": mentors, "programs": programs,
        "total_sessions": grand["sessions"], "total_hours": grand["hours"],
        "generated_by": (user.get("name") if user else "Anonymous"),
        "created_at": now_iso(),
    })
    await audit_mod.log_action(user, "SOW generated",
                               f"{month_label}; mentors=[{mentors}]; programs=[{programs}]")
    return {"grouped": grouped, "grand_total": grand, "month_label": month_label, "changes": changes,
            "no_mentor": no_mentor}


async def _sessions_without_mentor(mnum, year, in_scope):
    """Modules this month that the SOW leaves out because no mentor is on the schedule.
    Reserve slots, kick-offs and the like are expected not to have one, so they aren't listed."""
    if not mnum:
        return []
    pmap = await programs_map()
    return [{"program_id": o["program_id"], "program_name": pmap.get(o["program_id"], {}).get("name", "Unknown"),
             "date": o["date"], "module": o["module"]}
            for o in status.occurrences(await clean_sessions())
            if status.in_month(o, mnum, int(year)) and not o["mentors"]
            and not status.activity_label(o["module"]) and in_scope(o["program_id"])]


@api.get("/sow/download")
async def sow_download(request: Request, month: str, year: int, mentors: str = "", programs: str = ""):
    user = await auth.current_user_required(request)
    grouped, grand, month_label = await build_sow_data(
        month, year, mentors, programs, await _visible_program_ids(user))
    data = build_sow_excel(grouped, month_label)
    fname = f"SOW_{month_label.replace(' ', '_')}.xlsx"
    generated_by = user.get("name") if user else "Unknown"
    await logic.record_sow_snapshot(month_label, year, grouped, generated_by)
    await logic.record_sow_history(month, month_label, year, mentors, programs, grand, fname, generated_by,
                                   user["id"])
    await audit_mod.log_action(user, "SOW downloaded",
                               f"{month_label}; mentors=[{mentors}]; programs=[{programs}]")
    return StreamingResponse(
        io.BytesIO(data),
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@api.post("/sow/download")
async def sow_download_with_previous(
    request: Request,
    month: str,
    year: int,
    previous_sow: Annotated[UploadFile | None, File()] = None,
    mentors: str = "",
    programs: str = "",
):
    user = await auth.current_user_required(request)
    grouped, grand, month_label = await build_sow_data(
        month, year, mentors, programs, await _visible_program_ids(user))
    prev_bytes = await previous_sow.read() if previous_sow else None
    data = build_sow_excel(grouped, month_label, previous_sow_bytes=prev_bytes)
    fname = f"SOW_{month_label.replace(' ', '_')}.xlsx"
    generated_by = user.get("name") if user else "Unknown"
    await logic.record_sow_snapshot(month_label, year, grouped, generated_by)
    await logic.record_sow_history(month, month_label, year, mentors, programs, grand, fname, generated_by,
                                   user["id"])
    await audit_mod.log_action(user, "SOW downloaded",
                               f"{month_label}; mentors=[{mentors}]; programs=[{programs}]; previous_sow={previous_sow.filename if previous_sow else 'none'}")
    return StreamingResponse(
        io.BytesIO(data),
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@api.get("/sow/history")
async def sow_history(user: CurrentUser):
    return {"history": await logic.list_sow_history(user=user if user["role"] == "team_member" else None)}


# --------------------------- Provision (admin only) ---------------------------
# A small set of mentors (Ashutosh, Harish, Gagandeep, ... — see logic.DEFAULT_PROVISION_MENTORS)
# are billed separately from the regular client SOW: their sessions are raised as
# a standalone Provision SOW with a per-mentor hourly rate, plus flat monthly
# service charges (retainers, vendor fees) that aren't tied to any session at all.
async def build_provision_data(month, year, mentors, programs):
    mnum = _month_to_int(month)
    prov_mentors = await logic.list_provision_mentors()
    prov_names = {m["name"] for m in prov_mentors}
    rate_by_name = {m["name"]: m["cost_per_hour"] for m in prov_mentors}
    mentor_filter = [m for m in (mentors or "").split(",") if m] if mentors else None
    program_filter = [p for p in (programs or "").split(",") if p] if programs else None
    pmap = await programs_map()
    sessions = await clean_sessions()
    month_label = f"{MONTH_NAMES[mnum-1]} {year}" if mnum else str(year)

    agg = _aggregate_sow_sessions(sessions, pmap, mnum, year, month_label, mentor_filter, program_filter,
                                  include_names=prov_names)

    rows = []
    for row in agg.values():
        _finalize_billing_row(row)
        rate = rate_by_name.get(row["mentor"], 0.0)
        row["cost_per_hour"] = rate
        row["total_cost"] = round(row["total_hours"] * rate, 2)
        rows.append(row)
    rows.sort(key=lambda r: (r["mentor"], r["program_name"]))

    charges = await logic.list_provision_charges(month_label, year)
    grand_hours = round(sum(r["total_hours"] for r in rows), 2)
    grand_cost = round(sum(r["total_cost"] for r in rows) + sum(c["total_cost"] for c in charges), 2)
    return rows, charges, month_label, grand_hours, grand_cost


@api.get("/provision/mentors")
async def get_provision_mentors(user: AdminUser):
    return await logic.list_provision_mentors()


@api.post("/provision/mentors")
async def add_provision_mentor_ep(body: ProvisionMentorIn, user: AdminUser):
    m = await logic.add_provision_mentor(body.name, body.cost_per_hour)
    await audit_mod.log_action(user, "Provision mentor added", f"{m['name']} (₹{m['cost_per_hour']}/hr)")
    return m


@api.put("/provision/mentors/{mentor_id}", responses=_R404)
async def edit_provision_mentor_ep(mentor_id: str, body: ProvisionMentorUpdate, user: AdminUser):
    ok = await logic.update_provision_mentor(mentor_id, body.name, body.cost_per_hour)
    if not ok:
        raise HTTPException(404, MENTOR_NOT_FOUND)
    await audit_mod.log_action(user, "Provision mentor updated", mentor_id)
    return {"ok": True}


@api.delete("/provision/mentors/{mentor_id}", responses=_R404)
async def remove_provision_mentor_ep(mentor_id: str, user: AdminUser):
    ok = await logic.delete_provision_mentor(mentor_id)
    if not ok:
        raise HTTPException(404, MENTOR_NOT_FOUND)
    await audit_mod.log_action(user, "Provision mentor removed", mentor_id)
    return {"ok": True}


@api.get("/provision")
async def provision(request: Request, user: AdminUser, month: str, year: int, mentors: str = "", programs: str = ""):
    rows, charges, month_label, grand_hours, grand_cost = await build_provision_data(
        month, year, mentors, programs)
    return {"rows": rows, "charges": charges, "month_label": month_label,
            "grand_total": {"hours": grand_hours, "cost": grand_cost}}


@api.get("/provision/download")
async def provision_download(request: Request, user: AdminUser, month: str, year: int,
                             mentors: str = "", programs: str = ""):
    rows, charges, month_label, _, _ = await build_provision_data(
        month, year, mentors, programs)
    data = build_provision_excel(rows, charges, month_label)
    fname = f"Provision_{month_label.replace(' ', '_')}.xlsx"
    await audit_mod.log_action(user, "Provision SOW downloaded",
                               f"{month_label}; mentors=[{mentors}]; programs=[{programs}]")
    return StreamingResponse(
        io.BytesIO(data),
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@api.post("/provision/charges")
async def add_provision_charge_ep(body: ProvisionChargeIn, user: AdminUser):
    mnum = _month_to_int(body.month)
    month_label = f"{MONTH_NAMES[mnum-1]} {body.year}" if mnum else str(body.year)
    c = await logic.add_provision_charge(month_label, body.year, body.trainer, body.description,
                                         body.total_cost, user.get("name"))
    await audit_mod.log_action(user, "Provision charge added",
                               f"{body.trainer} - {body.description} (₹{body.total_cost})")
    return c


@api.delete("/provision/charges/{charge_id}", responses=_R404)
async def remove_provision_charge_ep(charge_id: str, user: AdminUser):
    ok = await logic.delete_provision_charge(charge_id)
    if not ok:
        raise HTTPException(404, "Charge not found")
    await audit_mod.log_action(user, "Provision charge removed", charge_id)
    return {"ok": True}


# --------------------------- Attendance ---------------------------
# What the pickers send instead of a schedule ref for a session that isn't on the schedule.
NOT_ON_SCHEDULE = "extra"


async def _require_scheduled_program(program_id, user):
    """Every attendance run belongs to a program whose schedule is already in the tool;
    otherwise nothing links that day's attendance to a session and it never reaches the
    program's records. The form fields stay optional in the signatures so a missing one
    gets this plain message rather than FastAPI's 422, whose detail is a list."""
    if not program_id:
        raise HTTPException(400, "Select a program first. Attendance is saved against its schedule.")
    p = await programs_col.find_one({"id": program_id}, {"_id": 0})
    if not p:
        raise HTTPException(404, PROGRAM_NOT_FOUND)
    _assert_program_access(user, p)
    if not await sessions_col.find_one({"program_id": program_id, "status": {"$ne": "cancelled"}}, {"_id": 1}):
        raise HTTPException(400, f"{p.get('name')} has no schedule yet. "
                                 "Upload its schedule in Programs, then process attendance.")
    return p


async def _linked_sessions(program_ids=None):
    """Every session on the schedule with its attendance record and any decision attached,
    plus attendance that isn't on the schedule. program_ids: None = all programs."""
    query = {} if program_ids is None else {"program_id": {"$in": list(program_ids)}}
    sessions = await clean_sessions(query)
    records = [r async for r in logic.attendance_records_col.find(query, {"_id": 0})]
    return sessions, status.link(status.occurrences(sessions), records, await logic.list_marks(program_ids))


def _saved_summary(record):
    if record is None:
        return None
    return {"present": record.get("present", 0), "enrolled": record.get("enrolled", 0),
            "saved_by": record.get("saved_by") or "", "saved_at": status._saved_at(record)}


def _fmt_day(iso):
    return datetime.strptime(iso, "%Y-%m-%d").strftime(DATE_FMT_DDMMMYYYY)


@api.get("/programs/{program_id}/attendance-sessions", responses=_R403_404)
async def attendance_sessions(program_id: str, user: TeamUser):
    """The program's sessions for the attendance pickers, with what is already saved."""
    p = await programs_col.find_one({"id": program_id}, {"_id": 0})
    if not p:
        raise HTTPException(404, PROGRAM_NOT_FOUND)
    _assert_program_access(user, p)
    today = date.today()
    _, linked = await _linked_sessions([program_id])
    out = []
    for o in linked:
        a = status.assess(o, today)
        out.append({
            "ref": a["ref"], "date": a["date"], "module": "" if status.is_unnamed(a["module"]) else a["module"],
            "start_time": a["start_time"], "end_time": a["end_time"], "extra": a["extra"],
            "state": a["state"], "reserve": status.is_reserve(a["module"]),
            "saved": _saved_summary(a["record"]),
        })
    return {"attendance_threshold": _program_threshold(p), "today": today.isoformat(), "sessions": out}


def _row(values, i):
    return values[i] if i < len(values) else ""


async def _match_to_schedule(program, wanted):
    """Ties each session being processed to one on the schedule, before anything is written.
    wanted: [{name, date, ref, replace}]. ref is the scheduled session the person picked,
    NOT_ON_SCHEDULE, or "" when the caller didn't say (then the name and date decide).

    Refuses, with a message to show as it is, when the pick is out of date, when two files are
    for one session, or when attendance is already saved and nobody agreed to replace it."""
    sessions, linked = await _linked_sessions([program["id"]])
    by_id = {s["id"]: s for s in sessions}
    on_schedule = {o["ref"]: o for o in linked if not o["extra"]}
    everything = {o["ref"]: o for o in linked}
    out, seen = [], set()
    for w in wanted:
        if status._iso(w["date"]) is None or len(w["date"]) != 10:
            raise HTTPException(400, "Give every session a valid date")
        name, ref = (w["name"] or "").strip(), w.get("ref") or ""
        occ = None
        if ref and ref != NOT_ON_SCHEDULE:
            occ = on_schedule.get(ref)
            if occ is None:
                raise HTTPException(400, f"“{name or 'That session'}” has changed on the schedule since you "
                                         "chose it. Choose the session again.")
            if not status.is_unnamed(occ["module"]):
                name = occ["module"]
        if not name or status.is_unnamed(name):
            raise HTTPException(400, "Give every session a module name")
        final = status.session_ref(w["date"], name)
        if occ is None:
            occ = on_schedule.get(final)
        elif final != occ["ref"] and final in on_schedule:
            raise HTTPException(400, f"{name} is already on the schedule for {_fmt_day(w['date'])}. "
                                     "Choose that session instead.")
        if final in seen:
            raise HTTPException(400, f"Two files are set to {name} on {_fmt_day(w['date'])}. "
                                     "Only one can be saved for a session, so remove one of them.")
        seen.add(final)

        saved = (occ or {}).get("record") or (everything.get(final) or {}).get("record")
        if saved is not None and not w.get("replace"):
            raise HTTPException(409, f"Attendance for {name} on {_fmt_day(saved['date'])} is already saved "
                                     f"({saved.get('present', 0)} of {saved.get('enrolled', 0)} present). "
                                     "Tick “Replace” to save it again.")
        if occ is not None:
            minutes = session_hours(by_id[occ["session_ids"][0]]) * 60
        elif ref == NOT_ON_SCHEDULE:
            minutes = None
        else:
            minutes = await _scheduled_minutes_for(program["id"], w["date"])
        out.append({"name": name, "date": w["date"], "occ": occ, "saved": saved, "minutes": minutes,
                    "extra": occ is None and ref == NOT_ON_SCHEDULE})
    return out


async def _save_attendance(program, match, info, threshold, filename, user):
    """Saves one processed session, first bringing the schedule in line with what the person
    confirmed: the day it was really held, or the module name it was missing."""
    occ, pid = match["occ"], program["id"]
    if occ is not None and status.session_ref(match["date"], match["name"]) != occ["ref"]:
        for sid in occ["session_ids"]:
            before = await sessions_col.find_one({"id": sid}, {"_id": 0})
            await sessions_col.update_one({"id": sid}, {"$set": {"date": match["date"], "topic": match["name"]}})
            if before["date"] != match["date"]:
                was = {f: before.get(f) for f in _SCHEDULE_FIELDS}
                await logic.record_schedule_change(pid, program.get("name", "Unknown"), sid, match["name"],
                                                   "rescheduled", was, {**was, "date": match["date"]},
                                                   user.get("name"))
        await logic.follow_session(pid, occ["date"], occ["module"], match["date"], match["name"])
        if occ["date"] != match["date"]:
            info["moved_from"] = occ["date"]
            await audit_mod.log_action(user, "Session moved from attendance",
                                       f"{program.get('name')}: {match['name']}, {occ['date']} to {match['date']}")
    doc = await logic.save_attendance_record(
        pid, match["name"], match["date"], info,
        info.get("avg_attendance_pct", 0.0), info.get("avg_attentiveness_pct", 0.0), filename,
        saved_by=user.get("name"), extra=match["extra"], threshold=threshold)
    if match["saved"] is not None:
        info["replaced_record"] = True
        # The one being replaced may have been filed under another name or day.
        if match["saved"]["id"] != doc["id"]:
            await logic.attendance_records_col.delete_many({"id": match["saved"]["id"]})


def _tracker_response(out_bytes, out_name, info):
    """The updated tracker, with the results in a header. Everyone's Yes/No stays out of it:
    it's already in the file, and headers have a size limit."""
    slim = {k: v for k, v in info.items() if k != "learners"}
    if "days" in slim:
        slim["days"] = [{k: v for k, v in d.items() if k != "learners"} for d in slim["days"]]
    return StreamingResponse(
        io.BytesIO(out_bytes),
        media_type=XLSX_MEDIA_TYPE,
        headers={
            "Content-Disposition": f'attachment; filename="{out_name}"',
            "X-Process-Info": quote(json.dumps(slim)),
            "X-Output-Filename": quote(out_name),
        },
    )


@api.post("/attendance/update", responses=_R400_403_404_409)
async def attendance_update(
    request: Request,
    tracker: Annotated[UploadFile, File()],
    teams: Annotated[UploadFile, File()],
    session_name: Annotated[str, Form()] = "",
    session_date: Annotated[str, Form()] = "",
    threshold: Annotated[Optional[int], Form()] = None,
    program_id: Annotated[str, Form()] = "",
    schedule_ref: Annotated[str, Form()] = "",
    replace: Annotated[str, Form()] = "",
):
    """threshold: left out, the program's own cut-off is used."""
    user = await auth.current_user_required(request)
    p = await _require_scheduled_program(program_id, user)
    threshold = _check_threshold(_program_threshold(p) if threshold is None else threshold)
    [match] = await _match_to_schedule(p, [{"name": session_name, "date": session_date,
                                            "ref": schedule_ref, "replace": replace == "1"}])
    tracker_bytes = await tracker.read()
    teams_bytes = await teams.read()
    try:
        out_bytes, out_name, info = process_attendance(
            tracker_bytes, tracker.filename, teams_bytes, teams.filename,
            match["name"], match["date"], threshold, match["minutes"],
        )
    except Exception as e:
        logger.exception("attendance processing failed")
        raise HTTPException(400, f"Processing failed: {e}")

    await _save_attendance(p, match, info, threshold, tracker.filename, user)
    await audit_mod.log_action(user, "Attendance processed",
                               f"session={match['name']}, date={match['date']}, file={tracker.filename}")
    return _tracker_response(out_bytes, out_name, info)


async def _scheduled_minutes_for(program_id, date_str):
    """This program's planned session duration on this date, in minutes — or None
    if there's no scheduled session there (attendance then falls back to the
    Teams export's own reported duration, unchanged from before this existed)."""
    if not program_id or not date_str:
        return None
    s = await sessions_col.find_one(
        {"program_id": program_id, "date": date_str, "status": {"$ne": "cancelled"}}, {"_id": 0})
    if not s:
        return None
    return session_hours(s) * 60


async def _sessions_by_date_for_program(program_id):
    """{iso_date: {module_name, faculty}} built from a program's schedule — used to
    fill in the Date/Module Name/Faculty a raw feedback export doesn't carry itself."""
    sessions = await clean_sessions({"program_id": program_id})
    by_date = {}
    for s in sessions:
        d = s.get("date")
        if not d:
            continue
        entry = by_date.setdefault(d, {"topics": [], "mentors": []})
        topic = (s.get("topic") or "").strip()
        if topic and topic not in entry["topics"]:
            entry["topics"].append(topic)
        mentor = (s.get("mentor_name") or "").strip()
        if mentor and mentor not in entry["mentors"]:
            entry["mentors"].append(mentor)
    return {d: {"module_name": "; ".join(v["topics"]), "faculty": ", ".join(v["mentors"])}
            for d, v in by_date.items()}


@api.post("/attendance/update-batch", responses=_R400_403_404_409)
async def attendance_update_batch(
    request: Request,
    tracker: Annotated[UploadFile, File()],
    teams_files: Annotated[List[UploadFile], File()],
    session_names: Annotated[List[str], Form()],
    session_dates: Annotated[List[str], Form()],
    schedule_refs: Annotated[List[str], Form(default_factory=list)],
    replaces: Annotated[List[str], Form(default_factory=list)],
    feedback: Annotated[UploadFile | None, File()] = None,
    threshold: Annotated[Optional[int], Form()] = None,
    program_id: Annotated[str, Form()] = "",
):
    user = await auth.current_user_required(request)
    if not teams_files:
        raise HTTPException(400, "Upload at least one Teams export")
    if not (len(teams_files) == len(session_names) == len(session_dates)):
        raise HTTPException(400, "Each Teams export needs a matching session name and date")
    p = await _require_scheduled_program(program_id, user)
    threshold = _check_threshold(_program_threshold(p) if threshold is None else threshold)
    matches = await _match_to_schedule(p, [
        {"name": n, "date": d, "ref": _row(schedule_refs, i), "replace": _row(replaces, i) == "1"}
        for i, (n, d) in enumerate(zip(session_names, session_dates))])

    tracker_bytes = await tracker.read()
    sessions = []
    for f, m in zip(teams_files, matches):
        sessions.append({
            "bytes": await f.read(), "filename": f.filename, "session_name": m["name"],
            "session_date_iso": m["date"], "scheduled_minutes": m["minutes"],
        })

    feedback_bytes = await feedback.read() if feedback is not None else None
    sessions_by_date = await _sessions_by_date_for_program(program_id) if feedback is not None else None

    try:
        out_bytes, out_name, summary = process_attendance_batch(
            tracker_bytes, tracker.filename, sessions, threshold,
            feedback_bytes=feedback_bytes,
            sessions_by_date=sessions_by_date,
        )
    except Exception as e:
        logger.exception("batch attendance processing failed")
        raise HTTPException(400, f"Processing failed: {e}")

    await _save_days(p, matches, summary, threshold, tracker.filename, user)

    audit_detail = f"sessions={len(sessions)}, file={tracker.filename}"
    if feedback is not None:
        audit_detail += f", feedback={feedback.filename}"
    await audit_mod.log_action(user, "Attendance batch processed", audit_detail)
    return _tracker_response(out_bytes, out_name, summary)


async def _save_days(program, matches, summary, threshold, filename, user):
    """One record per processed day. The processor puts days in date order, so they are
    paired up again by name and date rather than by position."""
    by_ref = {status.session_ref(m["date"], m["name"]): m for m in matches}
    for day in summary["days"]:
        await _save_attendance(program, by_ref[status.session_ref(day["session_date"], day["session_name"])],
                               day, threshold, filename, user)


@api.post("/attendance/feedback-only", responses=_R400_403_404)
async def attendance_feedback_only(
    request: Request,
    tracker: Annotated[UploadFile, File()],
    feedback: Annotated[UploadFile, File()],
    program_id: Annotated[str, Form()] = "",
):
    """Consolidate a feedback-form export into a tracker's Feedback sheet without
    any Teams/attendance processing — for when there's only feedback to fold in."""
    user = await auth.current_user_required(request)
    await _require_scheduled_program(program_id, user)

    tracker_bytes = await tracker.read()
    feedback_bytes = await feedback.read()
    sessions_by_date = await _sessions_by_date_for_program(program_id)

    try:
        out_bytes, out_name, summary = process_feedback_only(
            tracker_bytes, tracker.filename, feedback_bytes, sessions_by_date)
    except Exception as e:
        logger.exception("feedback-only consolidation failed")
        raise HTTPException(400, f"Processing failed: {e}")

    await audit_mod.log_action(user, "Feedback consolidated",
                               f"file={tracker.filename}, feedback={feedback.filename}")
    return _tracker_response(out_bytes, out_name, summary)


async def _schedule_topics_for(program_id):
    """{iso_date: topic} from a program's schedule, to name Nuveda sessions the way
    the team already does; {} without a program."""
    if not program_id:
        return {}
    return {d: v["module_name"] for d, v in (await _sessions_by_date_for_program(program_id)).items()
            if v.get("module_name")}


@api.post("/attendance/nuveda/preview", responses=_R400_403_404)
async def attendance_nuveda_preview(
    request: Request,
    report: Annotated[UploadFile, File()],
    tracker: Annotated[UploadFile | None, File()] = None,
    program_id: Annotated[str, Form()] = "",
):
    """Lists the sessions in a Nuveda report and which of them the tracker already
    has, so the user picks what to add before anything is written."""
    user = await auth.current_user_required(request)
    if program_id:
        p = await programs_col.find_one({"id": program_id}, {"_id": 0})
        if not p:
            raise HTTPException(404, PROGRAM_NOT_FOUND)
        _assert_program_access(user, p)
    report_bytes = await report.read()
    tracker_bytes = await tracker.read() if tracker is not None else None
    try:
        return preview_nuveda(tracker_bytes, report_bytes, await _schedule_topics_for(program_id))
    except NuvedaFormatError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        logger.exception("nuveda preview failed")
        raise HTTPException(400, f"Couldn't read the files: {e}")


@api.post("/attendance/nuveda", responses=_R400_403_404_409)
async def attendance_nuveda(
    request: Request,
    tracker: Annotated[UploadFile, File()],
    report: Annotated[UploadFile, File()],
    session_keys: Annotated[List[str], Form(default_factory=list)],
    session_names: Annotated[List[str], Form(default_factory=list)],
    session_dates: Annotated[List[str], Form(default_factory=list)],
    schedule_refs: Annotated[List[str], Form(default_factory=list)],
    replaces: Annotated[List[str], Form(default_factory=list)],
    feedback: Annotated[UploadFile | None, File()] = None,
    threshold: Annotated[Optional[int], Form()] = None,
    program_id: Annotated[str, Form()] = "",
):
    """Appends the chosen sessions of a Nuveda attendance report to the tracker in
    the same Consolidated / Overall / Login format as the Teams flow. session_dates:
    the day each was really held, when that isn't the date in the report."""
    user = await auth.current_user_required(request)
    if session_names and len(session_names) != len(session_keys):
        raise HTTPException(400, "Each selected session needs a matching name")
    p = await _require_scheduled_program(program_id, user)
    threshold = _check_threshold(_program_threshold(p) if threshold is None else threshold)

    tracker_bytes = await tracker.read()
    report_bytes = await report.read()
    # Session keys start with the report's own date: "2027-01-13T10:30".
    dates = [_row(session_dates, i) or k[:10] for i, k in enumerate(session_keys)]
    matches = None
    if session_names:
        matches = await _match_to_schedule(p, [
            {"name": n, "date": d, "ref": _row(schedule_refs, i), "replace": _row(replaces, i) == "1"}
            for i, (n, d) in enumerate(zip(session_names, dates))])
    feedback_bytes = await feedback.read() if feedback is not None else None
    sessions_by_date = await _sessions_by_date_for_program(program_id) if feedback is not None else None
    try:
        out_bytes, out_name, summary = process_nuveda(
            tracker_bytes, tracker.filename, report_bytes, threshold,
            selected_keys=session_keys or None,
            names_by_key={k: m["name"] for k, m in zip(session_keys, matches)} if matches else None,
            feedback_bytes=feedback_bytes, sessions_by_date=sessions_by_date,
            dates_by_key=dict(zip(session_keys, dates)),
        )
    except (NuvedaFormatError, ValueError) as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        logger.exception("nuveda attendance processing failed")
        raise HTTPException(400, f"Processing failed: {e}")

    if matches is None:  # nobody picked: Nuveda's own names and dates decide
        matches = await _match_to_schedule(p, [
            {"name": d["session_name"], "date": d["session_date"], "ref": "", "replace": False}
            for d in summary["days"]])
    await _save_days(p, matches, summary, threshold, tracker.filename, user)

    await audit_mod.log_action(user, "Nuveda attendance processed",
                               f"sessions={summary['sessions_processed']}, file={tracker.filename}, "
                               f"report={report.filename}")
    return _tracker_response(out_bytes, out_name, summary)


@api.post("/attendance/detect-date")
async def attendance_detect_date(user: CurrentUser, teams: Annotated[UploadFile, File()]):
    teams_bytes = await teams.read()
    try:
        parsed = parse_teams_export(teams_bytes, teams.filename)
        return {"session_date": parsed.get("session_date")}
    except Exception:
        return {"session_date": None}


# --------------------------- SOW status per program and month ---------------------------
async def _sow_status(sessions, pmap, months, today):
    """{(program_id, month, year): {state, by, at}} from the same figures the SOW itself
    uses. Programs with nothing to bill that month are left out."""
    provision = {m["name"] for m in await logic.list_provision_mentors()}
    snaps = {}
    async for s in logic.sow_snapshots_col.find({}, {"_id": 0}):
        snaps.setdefault((s["program_id"], s["month_label"]), {})[s["mentor"]] = s
    out = {}
    for m, y in months:
        label = f"{MONTH_NAMES[m-1]} {y}"
        rows = {}
        for r in _aggregate_sow_sessions(sessions, pmap, m, y, label, None, None, exclude_names=provision).values():
            rows.setdefault(r["program_id"], {})[r["mentor"]] = (r["sessions_conducted"], round(r["total_hours"], 2))
        for pid in pmap:
            saved = snaps.get((pid, label), {})
            state = status.sow_state(rows.get(pid, {}), saved, status.month_is_over(m, y, today))
            if state != "none":
                last = max(saved.values(), key=lambda s: s.get("generated_at") or "", default={})
                out[(pid, m, y)] = {"state": state, "by": last.get("generated_by", ""),
                                    "at": last.get("generated_at", "")}
    return out


# --------------------------- My workspace ---------------------------
SOW_TODO_STATES = ("not_done", "partial", "changed")
GAP_NOTICE_DAYS = 7  # say a session has no mentor or name this long before it runs


def _session_todos(a, today, start):
    """What one assessed session still needs from the person running the program."""
    base = {"program_id": a["program_id"], "ref": a["ref"], "date": a["date"],
            "module": "" if status.is_unnamed(a["module"]) else a["module"]}
    d = status._iso(a["date"])
    out = []
    days = status.attendance_due(a, today, start)
    if days is not None:
        out.append({**base, "kind": "attendance", "days": days, "late": days >= status.LATE_AFTER_DAYS,
                    "label": status.activity_label(a["module"])})
    if a["decision"] is None and start <= d <= today + timedelta(days=GAP_NOTICE_DAYS):
        if a["extra"]:
            out.append({**base, "kind": "extra"})
        elif not status.activity_label(a["module"]):
            missing = (["module name"] if status.is_unnamed(a["module"]) else []) + ([] if a["mentors"] else ["mentor"])
            if missing:
                out.append({**base, "kind": "gap", "missing": missing})
    return out


async def _workspace(user):
    """This person's programs (theirs and any they are covering for) and what each needs."""
    today, start = date.today(), status.reminders_start()
    mine = {pid: p for pid, p in (await programs_map()).items() if _is_program_member(user, p)}
    sessions, linked = await _linked_sessions(mine)
    assessed = [status.assess(o, today) for o in linked if o["program_id"] in mine]
    sow = await _sow_status(sessions, mine, status.months_since(start, today), today)

    todos = [t for a in assessed for t in _session_todos(a, today, start)]
    for (pid, m, y), s in sow.items():
        if s["state"] in SOW_TODO_STATES and not (s["state"] == "partial" and not status.month_is_over(m, y, today)):
            last_day = date(y + m // 12, m % 12 + 1, 1) - timedelta(days=1)
            todos.append({"kind": "sow", "program_id": pid, "state": s["state"], "month": m, "year": y,
                          "month_label": f"{MONTH_NAMES[m-1]} {y}", "date": min(last_day, today).isoformat()})
    for t in todos:
        t["program_name"] = mine[t["program_id"]]["name"]
    # late attendance first, then everything else in date order
    todos.sort(key=lambda t: (not t.get("late", False), t["date"], t["program_name"]))
    return mine, assessed, todos, today, start


@api.get("/workspace")
async def workspace(user: TeamUser):
    mine, assessed, todos, today, start = await _workspace(user)
    names = await _user_names()
    programs = []
    for pid, p in mine.items():
        if (p.get("status") or "active") == "completed":
            continue
        own = [a for a in assessed if a["program_id"] == pid and not a["extra"]
               and a["bucket"] != "not_counted" and not status.is_reserve(a["module"])]
        ahead = [a for a in own if a["date"] >= today.isoformat() and a["state"] in ("upcoming", "today")]
        programs.append({
            "id": pid, "name": p["name"], "client": p.get("client", ""),
            "covering_for": "" if _program_owner_id(p) == user["id"] else names.get(_program_owner_id(p), ""),
            "sessions": len(own), "held": sum(1 for a in own if a["date"] < today.isoformat()),
            "next": {"date": ahead[0]["date"], "module": ahead[0]["module"]} if ahead else None,
            "todo": sum(1 for t in todos if t["program_id"] == pid),
            "has_schedule": any(a["program_id"] == pid and not a["extra"] for a in assessed),
        })
    programs.sort(key=lambda r: (-r["todo"], (r["next"] or {}).get("date", "9999"), r["name"]))
    return {"today": today.isoformat(), "start_date": start.isoformat(), "todos": todos, "programs": programs}


@api.get("/workspace/count")
async def workspace_count(user: TeamUser):
    """Just the number for the badge in the menu."""
    return {"todo": len((await _workspace(user))[2])}


async def _find_linked_session(program_id, ref):
    """One session (or attendance that isn't on the schedule) by its ref, or a 404."""
    _, linked = await _linked_sessions([program_id])
    found = next((o for o in linked if o["ref"] == ref), None)
    if found is None:
        raise HTTPException(404, "That session isn't on the schedule any more. Refresh the page.")
    return found


@api.post("/programs/{program_id}/attendance-not-needed", responses=_R400_403_404)
async def attendance_not_needed(program_id: str, body: NotNeededIn, user: TeamUser):
    """Stops the reminders for a session nobody takes attendance for. It then waits for an
    administrator, because skipping attendance mustn't by itself add to or remove from the count."""
    p = await programs_col.find_one({"id": program_id}, {"_id": 0})
    if not p:
        raise HTTPException(404, PROGRAM_NOT_FOUND)
    _assert_program_access(user, p)
    o = await _find_linked_session(program_id, body.ref)
    reason = body.reason.strip()[:200]
    if not body.undo:
        if not reason:
            raise HTTPException(400, "Say why attendance isn't needed")
        if o["record"] is not None:
            raise HTTPException(400, "Attendance is already saved for this session")
    await logic.set_mark(program_id, o["date"], o["module"], not_needed=None if body.undo else {
        "reason": reason, "by": user.get("name"), "at": now_iso()})
    await audit_mod.log_action(user, "Attendance not needed" + (" (undone)" if body.undo else ""),
                               f"{p.get('name')}: {o['module'] or 'unnamed session'}, {o['date']}"
                               + ("" if body.undo else f"; {reason}"))
    return {"ok": True}


# --------------------------- Notes ---------------------------
async def _clean_note(user, fields):
    if "text" in fields:
        fields["text"] = (fields["text"] or "").strip()
        if not fields["text"]:
            raise HTTPException(400, "Write something in the note first")
        if len(fields["text"]) > 2000:
            raise HTTPException(400, "Keep a note under 2,000 characters")
    if fields.get("due_date"):
        if status._iso(fields["due_date"]) is None:
            raise HTTPException(400, "The due date isn't valid")
    elif "due_date" in fields:
        fields["due_date"] = None
    if fields.get("program_id"):
        p = await programs_col.find_one({"id": fields["program_id"]}, {"_id": 0})
        if not p or not _can_see_program(user, p):
            raise HTTPException(400, "Choose one of your own programs, or none")
    elif "program_id" in fields:
        fields["program_id"] = None
    return fields


@api.get("/notes")
async def get_notes(user: TeamUser):
    """Always the signed-in person's own; there is no way to ask for anyone else's."""
    return {"notes": await logic.list_notes(user["id"])}


@api.post("/notes", responses=_R400)
async def create_note(body: NoteIn, user: TeamUser):
    f = await _clean_note(user, body.model_dump())
    return await logic.add_note(user["id"], f["text"], f["program_id"], f["due_date"])


@api.put("/notes/{note_id}", responses=_R400_404)
async def edit_note(note_id: str, body: NoteUpdateIn, user: TeamUser):
    fields = await _clean_note(user, body.model_dump(exclude_unset=True))
    if fields.get("done", False) is None:
        del fields["done"]
    if not await logic.update_note(user["id"], note_id, fields):
        raise HTTPException(404, "Note not found")
    return {"ok": True}


@api.delete("/notes/{note_id}", responses=_R404)
async def remove_note(note_id: str, user: TeamUser):
    if not await logic.delete_note(user["id"], note_id):
        raise HTTPException(404, "Note not found")
    return {"ok": True}


# --------------------------- All programs (admin) ---------------------------
def _check_month(month, year):
    if not (1 <= month <= 12 and 2000 <= year <= 2100):
        raise HTTPException(400, "Choose a valid month")


def _overview_session(a):
    return {"ref": a["ref"], "date": a["date"], "module": "" if status.is_unnamed(a["module"]) else a["module"],
            "mentors": a["mentors"], "bucket": a["bucket"], "state": a["state"], "reasons": a["reasons"],
            "decision": a["decision"], "decided_by": (a["mark"] or {}).get("decided_by", ""),
            "reserve": status.is_reserve(a["module"]), "extra": a["extra"], "saved": _saved_summary(a["record"])}


async def _month_overview(month, year):
    """[(program, assessed sessions that month, counts)] for every program, and all assessed sessions."""
    today = date.today()
    pmap = await programs_map()
    sessions, linked = await _linked_sessions()
    assessed = [status.assess(o, today) for o in linked if o["program_id"] in pmap]
    by_program = {}
    for a in assessed:
        if status.in_month(a, month, year):
            by_program.setdefault(a["program_id"], []).append(a)
    rows = [(p, by_program.get(pid, []), status.month_counts(by_program.get(pid, []))) for pid, p in pmap.items()]
    return rows, assessed, sessions, pmap, today


@api.get("/overview", responses=_R400)
async def overview(month: int, year: int, user: AdminUser):
    """Every program for one month: what's done, what's missing, what needs a decision."""
    _check_month(month, year)
    rows, assessed, sessions, pmap, today = await _month_overview(month, year)
    sow = await _sow_status(sessions, pmap, [(month, year)], today)
    names = await _user_names()
    scheduled = {a["program_id"] for a in assessed if not a["extra"]}
    out = []
    for p, month_sessions, counts in rows:
        if not month_sessions and (p.get("status") or "active") == "completed":
            continue
        out.append({
            "id": p["id"], "name": p["name"], "client": p.get("client", ""), "status": p.get("status") or "active",
            "team_member": p.get("team_member", ""),
            "owner_id": _program_owner_id(p), "owner_name": names.get(_program_owner_id(p), ""),
            "backup_id": p.get("backup_id"), "backup_name": names.get(p.get("backup_id"), ""),
            "has_schedule": p["id"] in scheduled, **counts,
            "sow": sow.get((p["id"], month, year), {"state": "none", "by": "", "at": ""}),
            "sessions": [_overview_session(a) for a in month_sessions],
        })
    # What needs doing comes first; programs with nothing on this month go last.
    out.sort(key=lambda r: (not r["sessions"], -r["missing"], r["sow"]["state"] not in SOW_TODO_STATES,
                            -r["checking"], r["name"].lower()))
    totals = {k: sum(r[k] for r in out)
              for k in ("completed", "pending", "missing", "upcoming", "checking", "not_counted", "total")}
    totals["sow"] = sum(1 for r in out if r["sow"]["state"] in SOW_TODO_STATES)

    waiting = {}
    for a in assessed:
        d = status._iso(a["date"])
        if a["bucket"] == "checking" and (d.year, d.month) <= (today.year, today.month) \
                and (d.month, d.year) != (month, year):
            waiting[(d.year, d.month)] = waiting.get((d.year, d.month), 0) + 1
    return {"month": month, "year": year, "month_label": f"{MONTH_NAMES[month-1]} {year}",
            "today": today.isoformat(), "totals": totals, "programs": out,
            "checking_elsewhere": [{"month": m, "year": y, "month_label": f"{MONTH_NAMES[m-1]} {y}", "count": n}
                                   for (y, m), n in sorted(waiting.items(), reverse=True)]}


@api.post("/session-decisions", responses=_R400_404)
async def session_decisions(body: DecisionsIn, user: AdminUser):
    """An administrator says whether sessions in "Needs checking" count. Any month, any time."""
    if body.decision not in ("count", "skip", None):
        raise HTTPException(400, "The decision has to be count or skip")
    if not body.items:
        raise HTTPException(400, "Choose at least one session")
    _, linked = await _linked_sessions({i.program_id for i in body.items})
    by_ref = {(o["program_id"], o["ref"]): o for o in linked}
    chosen = []
    for i in body.items:
        o = by_ref.get((i.program_id, i.ref))
        if o is None:
            raise HTTPException(404, "One of these sessions isn't on the schedule any more. Refresh the page.")
        chosen.append(o)
    pmap = await programs_map()
    label = {"count": "Session counted", "skip": "Session not counted", None: "Session decision undone"}[body.decision]
    for o in chosen:
        await logic.set_mark(o["program_id"], o["date"], o["module"], decision=body.decision,
                             decided_by=user.get("name") if body.decision else None,
                             decided_at=now_iso() if body.decision else None)
        await audit_mod.log_action(user, label, f"{pmap.get(o['program_id'], {}).get('name', 'Unknown')}: "
                                                f"{o['module'] or 'unnamed session'}, {o['date']}")
    return {"updated": len(chosen)}


@api.get("/overview/export", responses=_R400_404)
async def overview_export(month: int, year: int, user: AdminUser, program_id: str = ""):
    """The month as Excel: the session count, then one attendance tab per program."""
    _check_month(month, year)
    rows, _, _, pmap, _ = await _month_overview(month, year)
    if program_id and program_id not in pmap:
        raise HTTPException(404, PROGRAM_NOT_FOUND)
    names = await _user_names()
    label = f"{MONTH_NAMES[month-1]} {year}"
    programs = [{"name": p["name"], "client": p.get("client", ""),
                 "owner": names.get(_program_owner_id(p)) or p.get("team_member", ""),
                 "counts": counts, "sessions": month_sessions}
                for p, month_sessions, counts in rows
                if month_sessions and (not program_id or p["id"] == program_id)]
    if not programs:
        raise HTTPException(400, f"There are no sessions in {label} to download")
    programs.sort(key=lambda p: (p["client"].lower(), p["name"].lower()))
    data = build_monthly_excel(label, programs)
    base = re.sub(r"[^\w\-]+", "_", programs[0]["name"]).strip("_") if program_id else "Session_Count_and_Attendance"
    fname = f"{base or 'Program'}_{label.replace(' ', '_')}.xlsx"
    await audit_mod.log_action(user, "Monthly count downloaded",
                               f"{label}; {programs[0]['name'] if program_id else f'{len(programs)} programs'}")
    # filename* carries the real name; the plain one has to be ASCII or the header is refused
    ascii_name = fname.encode("ascii", "ignore").decode() or "Program.xlsx"
    return StreamingResponse(
        io.BytesIO(data), media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(fname)}",
                 "X-Output-Filename": quote(fname)})


# --------------------------- Mentors filled in by mistake (admin) ---------------------------
async def _mentors_to_review():
    """Schedules uploaded before blank mentors stayed blank had the program's first mentor
    filled in, which put reserve slots and kick-offs on that mentor's SOW. What the file said
    wasn't kept, so these are the likely ones: an old row, that very mentor, and a slot that
    normally has none. Anything added or edited since is confirmed already."""
    pmap = await programs_map()
    out = []
    for s in await clean_sessions({"mentor_confirmed": {"$ne": True}}):
        p = pmap.get(s.get("program_id"))
        first = ((p or {}).get("mentors") or [""])[0].strip().lower()
        label = status.activity_label(s.get("topic"))
        if first and label and (s.get("mentor_name") or "").strip().lower() == first:
            out.append({"id": s["id"], "program_id": p["id"], "program_name": p["name"], "date": s["date"],
                        "module": s.get("topic", ""), "label": label, "mentor": s["mentor_name"],
                        "hours": session_hours(s)})
    out.sort(key=lambda r: (r["program_name"].lower(), r["date"]))
    return out


@api.get("/mentor-review")
async def mentor_review(user: AdminUser):
    return {"sessions": await _mentors_to_review()}


@api.post("/mentor-review", responses=_R400)
async def mentor_review_decide(body: MentorReviewIn, user: AdminUser):
    if body.action not in ("clear", "keep"):
        raise HTTPException(400, "The action has to be clear or keep")
    listed = {s["id"]: s for s in await _mentors_to_review()}
    chosen = [listed[i] for i in body.session_ids if i in listed]
    if not chosen:
        raise HTTPException(400, "Nothing left to review in that selection. Refresh the page.")
    fields = {"mentor_confirmed": True, **({"mentor_name": ""} if body.action == "clear" else {})}
    await sessions_col.update_many({"id": {"$in": [s["id"] for s in chosen]}}, {"$set": fields})
    for s in chosen:
        await audit_mod.log_action(
            user, "Mentor removed from slot" if body.action == "clear" else "Mentor confirmed on slot",
            f"{s['program_name']}: {s['module']}, {s['date']} ({s['mentor']})")
    return {"updated": len(chosen)}


# --------------------------- Auth ---------------------------
async def _authenticate(body: LoginIn):
    """Shared username/password check for /auth/login and /auth/viewer-login —
    raises the same lockout/invalid-credentials HTTPExceptions either way."""
    uname = body.username.strip().lower()
    if auth.is_locked_out(uname):
        raise HTTPException(429, "Too many failed login attempts. Try again in a few minutes.")
    user = await auth.get_user_by_username(uname)
    if not user or not auth.verify_password(body.password, user["password_hash"]):
        auth.record_failed_login(uname)
        raise HTTPException(401, "Invalid username or password")
    auth.clear_failed_logins(uname)
    return user


@api.post("/auth/login", responses=_R401_429)
async def login(body: LoginIn, response: Response):
    user = await _authenticate(body)
    token = auth.create_access_token(user)
    auth.set_auth_cookie(response, token)
    await audit_mod.log_action(auth._clean(user), "User login", f"username={user['username']}")
    return auth._clean(user)


@api.post("/auth/viewer-login", responses=_R401_403_429)
async def viewer_login(body: LoginIn, response: Response):
    user = await _authenticate(body)
    if user["role"] != "viewer":
        raise HTTPException(403, "This login is for viewers only")
    token = auth.create_access_token(user)
    auth.set_auth_cookie(response, token)
    await audit_mod.log_action(auth._clean(user), "User login", f"viewer={user['username']}")
    return auth._clean(user)


@api.post("/auth/logout")
async def logout(request: Request, response: Response):
    user = await auth.current_user_optional(request)
    auth.clear_auth_cookie(response)
    if user:
        await audit_mod.log_action(user, "User logout", f"username={user['username']}")
    return {"ok": True}


@api.get("/auth/me")
async def me(request: Request):
    return await auth.current_user_optional(request)


@api.post("/auth/change-password", responses=_R400)
async def change_password(body: ChangePwIn, request: Request):
    user = await auth.current_user_required(request)
    full = await auth.get_user_by_id(user["id"])
    if not auth.verify_password(body.current_password, full["password_hash"]):
        raise HTTPException(400, "Current password is incorrect")
    if len(body.new_password) < auth.MIN_PASSWORD_LENGTH:
        raise HTTPException(400, f"New password must be at least {auth.MIN_PASSWORD_LENGTH} characters")
    await auth.users_col.update_one(
        {"id": user["id"]},
        {"$set": {"password_hash": auth.hash_password(body.new_password),
                  "must_change_password": False}})
    await audit_mod.log_action(user, "Password changed", f"username={user['username']}")
    return {"ok": True}


# --------------------------- User management (admin) ---------------------------
@api.get("/users")
async def get_users(user: AdminUser):
    return await auth.list_users()


@api.post("/users")
async def add_user(body: UserIn, request: Request, user: AdminUser):
    created = await auth.create_user(body.username, body.password, body.name, body.role,
                                     body.shared_program_ids)
    await audit_mod.log_action(user, "User account created", f"{body.username} ({body.role})")
    return created


@api.put("/users/{user_id}", responses=_R400_404)
async def edit_user(user_id: str, body: UserUpdateIn, request: Request, user: AdminUser):
    upd = {}
    if body.name is not None:
        upd["name"] = body.name
    if body.role is not None:
        upd["role"] = body.role
    if body.shared_program_ids is not None:
        upd["shared_program_ids"] = body.shared_program_ids
    if body.password:
        if len(body.password) < auth.MIN_PASSWORD_LENGTH:
            raise HTTPException(400, f"Password must be at least {auth.MIN_PASSWORD_LENGTH} characters")
        upd["password_hash"] = auth.hash_password(body.password)
    if not upd:
        raise HTTPException(400, "Nothing to update")
    r = await auth.users_col.update_one({"id": user_id}, {"$set": upd})
    if r.matched_count == 0:
        raise HTTPException(404, "User not found")
    await audit_mod.log_action(user, "User account edited", user_id)
    return {"ok": True}


@api.delete("/users/{user_id}", responses=_R400_404)
async def remove_user(user_id: str, request: Request, user: AdminUser):
    target = await auth.get_user_by_id(user_id)
    if target and target["role"] == "admin":
        admins = await auth.users_col.count_documents({"role": "admin"})
        if admins <= 1:
            raise HTTPException(400, "Cannot delete the last admin")
    r = await auth.users_col.delete_one({"id": user_id})
    if r.deleted_count == 0:
        raise HTTPException(404, "User not found")
    await audit_mod.log_action(user, "User account deleted", user_id)
    return {"ok": True}


# --------------------------- Audit log (admin) ---------------------------
@api.get("/audit")
async def get_audit(request: Request, user: AdminUser, user_name: str = "", action: str = "",
                    date_from: str = "", date_to: str = ""):
    rows = await audit_mod.query_audit(user_name or None, action or None,
                                       date_from or None, date_to or None)
    return {
        "rows": rows,
        "users": await audit_mod.distinct_users(),
        "actions": await audit_mod.distinct_actions(),
    }


@api.get("/audit/export")
async def export_audit(user: AdminUser):
    data = await audit_mod.audit_csv_bytes()
    return StreamingResponse(
        io.BytesIO(data), media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="audit_log.csv"'})


# --------------------------- Backup (admin) ---------------------------
@api.get("/admin/backup")
async def download_backup(request: Request, user: AdminUser):
    data, fname, meta = await backup_mod.build_backup(user.get("name", "admin"))
    _last_backup["meta"] = meta
    await audit_mod.log_action(user, "Data backup downloaded", fname)
    return StreamingResponse(
        io.BytesIO(data), media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'})


@api.get("/admin/backup/last")
async def last_backup(user: AdminUser):
    return {"last_backup": _last_backup["meta"]}


@api.get("/")
async def root():
    return {"message": "Delivery Automation API"}


app.include_router(api)

# Same-origin deployments (e.g. the nginx reverse-proxy setup used on Azure App
# Service, where the browser only ever talks to the frontend's origin) don't
# need any cross-origin entries at all — CORS_ORIGINS only has to list origins
# the browser will call this API from *directly*.
_default_cors_origins = "http://localhost:3000,http://localhost:8001,http://127.0.0.1:3000,http://127.0.0.1:8001"
_cors_origins = [
    o.strip() for o in os.environ.get("CORS_ORIGINS", _default_cors_origins).split(",") if o.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH"],
    allow_headers=["*"],
    # NOTE: "*" is not honored as a wildcard for credentialed requests (browsers only
    # expose CORS-safelisted headers unless named explicitly) — list the custom
    # response headers the frontend actually reads.
    expose_headers=["Content-Disposition", "X-Process-Info", "X-Output-Filename"],
)


@app.on_event("startup")
async def startup():
    await auth.seed_admin()
    await seed_if_empty()
    await logic.seed_provision_mentors_if_empty()
