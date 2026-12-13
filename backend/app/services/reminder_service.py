"""Reminders inside the app: visits, medicines and insurance end dates.

There is no background clock: the reminders that are due are written when the person's notifications are
loaded, which the bell does every minute while SMARTCARE is open. Each reminder has a fixed name, so it
appears once. Nothing is sent by e-mail, SMS or push (those services are NOT_CONFIGURED).
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Iterator

from app.middleware.auth_middleware import ROLE_DOCTOR, ROLE_PATIENT, has_role
from app.services.consultation_service import ACTIVE_APPOINTMENTS, ENTER_BEFORE
from app.services.firebase_service import firebase_gw
from app.services.partner_service import INDIA_TZ, india_now, parse_iso

Reminder = tuple[str, str, str, str, str]  # key, category, title, text, resource id
DOSE_WINDOW = timedelta(hours=2)
INSURANCE_STEPS = (1, 7, 30)  # days before the end date
CHECK_EVERY_SECONDS = 45


def _visits(user: dict[str, Any], now: datetime) -> Iterator[Reminder]:
    today, tomorrow = now.date(), now.date() + timedelta(days=1)
    store = firebase_gw.store
    for field, other in (("patient_user_id", "doctor_name"), ("doctor_user_id", None)):
        for a in store.query("appointments", [(field, "==", user["id"])]):
            if a.get("status") not in ACTIVE_APPOINTMENTS:
                continue
            try:
                start = datetime.strptime(f"{a.get('appointment_date')} {a.get('slot_time')}", "%Y-%m-%d %H:%M").replace(tzinfo=INDIA_TZ)
            except ValueError:
                continue
            if start <= now:
                continue
            key = f"{a['id']}-{start:%Y%m%d%H%M}"  # a moved visit is announced again
            with_whom = f" with {a[other]}" if other and a.get(other) else ""
            online = a.get("visit_type") == "online"
            if online and start - now <= ENTER_BEFORE:
                yield f"soon-{key}", "appointment", "Online visit starts soon", f"Your online visit{with_whom} is at {a['slot_time']}. The waiting room is open.", a["id"]
            elif other and start.date() == today:
                yield f"today-{key}", "appointment", "Visit today", f"You have a visit{with_whom} today at {a['slot_time']}.", a["id"]
            elif other and start.date() == tomorrow:
                yield f"tomorrow-{key}", "appointment", "Visit tomorrow", f"You have a visit{with_whom} tomorrow at {a['slot_time']}.", a["id"]


def is_running(schedule: dict[str, Any], day: str) -> bool:
    return str(schedule.get("start_date") or "") <= day and (not schedule.get("end_date") or day <= schedule["end_date"])


def ticked_today(schedule: dict[str, Any], day: str) -> int:
    """Doses ticked as taken or skipped on this Indian calendar day."""
    count = 0
    for entry in schedule.get("taken_log") or []:
        at = parse_iso(entry.get("logged_at"))
        count += bool(at and at.astimezone(INDIA_TZ).date().isoformat() == day)
    return count


def _medicines(user: dict[str, Any], now: datetime) -> Iterator[Reminder]:
    """One message per time of day. It gives the number of medicines, never their names."""
    day = now.date().isoformat()
    due: dict[str, int] = {}
    for schedule in firebase_gw.store.query("medicine_schedules", [("patient_user_id", "==", user["id"])]):
        if not is_running(schedule, day):
            continue
        done = ticked_today(schedule, day)
        for number, clock in enumerate(sorted(schedule.get("schedule_times") or [])):
            try:
                at = datetime.strptime(f"{day} {clock}", "%Y-%m-%d %H:%M").replace(tzinfo=INDIA_TZ)
            except ValueError:
                continue
            if number >= done and timedelta(0) <= now - at <= DOSE_WINDOW:
                due[clock] = due.get(clock, 0) + 1
    for clock, count in due.items():
        text = f"{'One medicine is' if count == 1 else f'{count} medicines are'} due at {clock}. Open Medicines & Family to tick {'it' if count == 1 else 'them'} off."
        yield f"dose-{day}-{clock.replace(':', '')}", "medicine", "Time for your medicine", text, ""


def _insurance(user: dict[str, Any], now: datetime) -> Iterator[Reminder]:
    from app.routes.insurance_routes import days_left

    for policy in firebase_gw.store.query("insurance_documents", [("patient_user_id", "==", user["id"])]):
        left = days_left(policy)
        if left is None or left < 0:
            continue
        step = next((s for s in INSURANCE_STEPS if left <= s), None)
        if step is None:
            continue
        when = "today" if left == 0 else "tomorrow" if left == 1 else f"in {left} days"
        yield f"policy-{policy['id']}-{policy['expiry_date']}-{step}", "insurance", "Insurance ends soon", f"One of your policies ends {when}. Ask your insurer about renewing it.", policy["id"]


def due_reminders(user: dict[str, Any], now: datetime | None = None) -> list[Reminder]:
    now = now or india_now()
    out = list(_visits(user, now)) if has_role(user, ROLE_PATIENT, ROLE_DOCTOR) else []
    if has_role(user, ROLE_PATIENT):
        out += [*_medicines(user, now), *_insurance(user, now)]
    return out


def write_due_reminders(user: dict[str, Any]) -> int:
    """Add the due reminders to the person's notifications; returns how many are new."""
    store = firebase_gw.store
    recently = f"reminders:{user['id']}"
    if store.get_ephemeral(recently):
        return 0
    store.set_ephemeral(recently, True, CHECK_EVERY_SECONDS)
    new = 0
    for key, category, title, text, resource_id in due_reminders(user):
        doc_id = f"rem-{user['id']}-{key}"
        if store.get_doc("notifications", doc_id) is None:
            store.add_doc(
                "notifications",
                {"user_id": user["id"], "category": category, "title": title, "body": text, "resource_id": resource_id, "is_read": False, "is_reminder": True},
                doc_id=doc_id,
            )
            new += 1
    return new
