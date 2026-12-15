"""Budget logic without Home Assistant: periods, recurring items, totals and the import of the old to-do lists.

Everything works on plain dicts that are stored as JSON. Dates are ISO strings (YYYY-MM-DD), so they compare as text.

data = {
    "people":    [{"id", "name", "begin_day", "start", "next_start"}],
    "items":     [item],            # the running period of each person, and what is planned after it
    "recurring": [recurring],       # what comes back every month
    "archive":   [{"id", "person", "start", "end", "items": [item]}],
    "wishlist":  [{"id", "name", "amount", "priority", "link", "bought"}],
}
item      = {"id", "person", "name", "date", "amount", "kind", "paid", optional: category, supplier, manual, credit_card,
             mutual, ref}
recurring = {"id", "person", "name", "amount", "kind", "day", optional: from, until, category, supplier, manual,
             credit_card, mutual}

kind is fixed, variable, income or savings. manual means "pay it yourself, there is no direct debit". mutual means a
payment between the people of the household; it does not count in the household totals. ref is "<recurring id>@<date>"
for an item made from a recurring item, so the same occurrence is never made twice. day 0 means "at the start of the
period".
"""

from __future__ import annotations

import calendar
from collections.abc import Iterable
from datetime import date, timedelta
import json
import re
from typing import Any
import uuid

KINDS = ("fixed", "variable", "income", "savings")
COSTS = ("fixed", "variable")
MIN_PERIOD_DAYS = 20
MAX_BEGIN_DAY = 28
FORECAST_PERIODS = 12
FLAGS = ("manual", "credit_card", "mutual")
TEXTS = ("category", "supplier")
_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")


# ---- small helpers ----
def new_id() -> str:
    """A new random id."""
    return uuid.uuid4().hex


def iso_date(value: Any) -> str:
    """A date as YYYY-MM-DD, or "" when there is none or it is not a valid date."""
    if isinstance(value, date):
        return value.isoformat()
    text = str(value or "")[:10]
    if not _ISO.match(text):
        return ""
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        return ""


def add_days(value: str, days: int) -> str:
    """value plus a number of days."""
    return (date.fromisoformat(value) + timedelta(days=days)).isoformat()


def days_between(start: str, end: str) -> int:
    """Days from start to end."""
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def _add_months(year: int, month: int, months: int) -> tuple[int, int]:
    index = year * 12 + month - 1 + months
    return index // 12, index % 12 + 1


def _amount(value: Any) -> float:
    try:
        number = float(str(value).replace(",", ".")) if isinstance(value, str) else float(value or 0)
    except (TypeError, ValueError):
        return 0.0
    return round(number, 2) if number == number and abs(number) != float("inf") else 0.0


def _int(value: Any, default: int, low: int, high: int) -> int:
    try:
        number = int(float(value))
    except (TypeError, ValueError):
        return default
    return min(max(number, low), high)


def slug(name: str) -> str:
    """An id for a person: lower case letters, digits and underscores."""
    text = re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")
    return text or "person"


# ---- periods ----
def next_start(start: str, begin_day: int) -> str:
    """The first begin day that falls at least 20 days after start."""
    day = _int(begin_day, 1, 1, MAX_BEGIN_DAY)
    earliest = date.fromisoformat(start) + timedelta(days=MIN_PERIOD_DAYS)
    candidate = earliest.replace(day=day)
    if candidate >= earliest:
        return candidate.isoformat()
    year, month = _add_months(earliest.year, earliest.month, 1)
    return date(year, month, day).isoformat()


def initial_start(today: str, begin_day: int) -> str:
    """The start of the period that today falls in: the last begin day on or before today."""
    day = _int(begin_day, 1, 1, MAX_BEGIN_DAY)
    now = date.fromisoformat(today)
    if now.day >= day:
        return now.replace(day=day).isoformat()
    year, month = _add_months(now.year, now.month, -1)
    return date(year, month, day).isoformat()


# ---- cleaning input ----
def _optional(out: dict[str, Any], raw: dict[str, Any]) -> dict[str, Any]:
    for key in FLAGS:
        if raw.get(key):
            out[key] = True
    for key in TEXTS:
        text = str(raw.get(key) or "").strip()
        if text:
            out[key] = text[:100]
    return out


def clean_item(raw: dict[str, Any], person: str | None = None) -> dict[str, Any]:
    """An item with only known keys and valid values."""
    kind = raw.get("kind") if raw.get("kind") in KINDS else "variable"
    out: dict[str, Any] = {
        "id": str(raw.get("id") or new_id()),
        "person": str(person or raw.get("person") or ""),
        "name": str(raw.get("name") or "").strip()[:100],
        "date": iso_date(raw.get("date")),
        "amount": _amount(raw.get("amount")),
        "kind": kind,
        "paid": bool(raw.get("paid")),
    }
    _optional(out, raw)
    if raw.get("ref"):
        out["ref"] = str(raw["ref"])
    return out


def clean_recurring(raw: dict[str, Any], person: str | None = None) -> dict[str, Any]:
    """A recurring item with only known keys and valid values."""
    kind = raw.get("kind") if raw.get("kind") in KINDS else "fixed"
    out: dict[str, Any] = {
        "id": str(raw.get("id") or new_id()),
        "person": str(person or raw.get("person") or ""),
        "name": str(raw.get("name") or "").strip()[:100],
        "amount": _amount(raw.get("amount")),
        "kind": kind,
        "day": _int(raw.get("day"), 0, 0, 31),
    }
    for key in ("from", "until"):
        if iso_date(raw.get(key)):
            out[key] = iso_date(raw.get(key))
    return _optional(out, raw)


def clean_wish(raw: dict[str, Any]) -> dict[str, Any]:
    """A wish with only known keys and valid values."""
    link = str(raw.get("link") or "").strip()
    return {
        "id": str(raw.get("id") or new_id()),
        "name": str(raw.get("name") or "").strip()[:100],
        "amount": _amount(raw.get("amount")),
        "priority": _int(raw.get("priority"), 3, 1, 5),
        "link": link[:500] if re.match(r"^https?://", link) else "",
        "bought": bool(raw.get("bought")),
    }


def empty() -> dict[str, Any]:
    """Data without anything in it."""
    return {"people": [], "items": [], "recurring": [], "archive": [], "wishlist": []}


def normalize(raw: dict[str, Any] | None) -> dict[str, Any]:
    """Stored data, cleaned: unknown keys go, missing lists are added."""
    raw = raw or {}
    data = empty()
    for p in raw.get("people") or []:
        if not p.get("id"):
            continue
        data["people"].append(
            {
                "id": str(p["id"]),
                "name": str(p.get("name") or p["id"]),
                "begin_day": _int(p.get("begin_day"), 1, 1, MAX_BEGIN_DAY),
                "start": iso_date(p.get("start")),
                "next_start": iso_date(p.get("next_start")),
            }
        )
    data["items"] = [clean_item(x) for x in raw.get("items") or []]
    data["recurring"] = [clean_recurring(x) for x in raw.get("recurring") or []]
    for period in raw.get("archive") or []:
        start, end = iso_date(period.get("start")), iso_date(period.get("end"))
        if not start or not end:
            continue
        person = str(period.get("person") or "")
        data["archive"].append(
            {
                "id": str(period.get("id") or new_id()),
                "person": person,
                "start": start,
                "end": end,
                "items": [clean_item(x, person) for x in period.get("items") or []],
            }
        )
    data["wishlist"] = [clean_wish(x) for x in raw.get("wishlist") or []]
    return data


# ---- people ----
def get_person(data: dict[str, Any], person_id: str) -> dict[str, Any]:
    """The person with this id; KeyError when there is none."""
    for person in data["people"]:
        if person["id"] == person_id:
            return person
    raise KeyError(person_id)


def sync_people(data: dict[str, Any], configured: Iterable[dict[str, str]], today: str, begin_day: int = 1) -> None:
    """Make the people in data match the configured ones. New people start a period today; names are updated.

    People that are no longer configured are removed together with everything they have.
    """
    wanted = {p["id"]: p["name"] for p in configured}
    for person in data["people"]:
        if person["id"] in wanted:
            person["name"] = wanted[person["id"]]
    known = {p["id"] for p in data["people"]}
    for person_id, name in wanted.items():
        if person_id not in known:
            start = initial_start(today, begin_day)
            data["people"].append(
                {
                    "id": person_id,
                    "name": name,
                    "begin_day": _int(begin_day, 1, 1, MAX_BEGIN_DAY),
                    "start": start,
                    "next_start": next_start(start, begin_day),
                }
            )
    data["people"] = [p for p in data["people"] if p["id"] in wanted]
    for key in ("items", "recurring", "archive"):
        data[key] = [x for x in data[key] if x["person"] in wanted]
    for person in data["people"]:
        if not person["start"]:
            person["start"] = initial_start(today, person["begin_day"])
        if not person["next_start"] or person["next_start"] <= person["start"]:
            person["next_start"] = next_start(person["start"], person["begin_day"])


def has_data(data: dict[str, Any], person_id: str) -> bool:
    """Whether a person has items, recurring items or earlier periods."""
    return any(x["person"] == person_id for key in ("items", "recurring", "archive") for x in data[key])


# ---- items ----
def person_items(data: dict[str, Any], person_id: str) -> list[dict[str, Any]]:
    """All items of a person that are not archived."""
    return [x for x in data["items"] if x["person"] == person_id]


def current_items(data: dict[str, Any], person: dict[str, Any]) -> list[dict[str, Any]]:
    """The items of the running period: everything before the next start, and items without a date."""
    return [x for x in person_items(data, person["id"]) if x["date"] < person["next_start"]]


def _sort(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(items, key=lambda x: (x.get("date") or "", x.get("name") or ""))


def generate(
    recurring: Iterable[dict[str, Any]], base: str, lower: str, end: str, known: set[str]
) -> list[dict[str, Any]]:
    """The occurrences of the recurring items in [lower, end) that are not in known.

    A recurring item with a day falls on that day in the month of base and the two months after it (on the last day of
    a shorter month). One without a day falls on base.
    """
    out: list[dict[str, Any]] = []
    start = date.fromisoformat(base)
    for rec in recurring:
        day = int(rec.get("day") or 0)
        if day:
            dates = []
            for months in range(3):
                year, month = _add_months(start.year, start.month, months)
                dates.append(date(year, month, min(day, calendar.monthrange(year, month)[1])).isoformat())
        else:
            dates = [base]
        for when in dates:
            if not lower <= when < end:
                continue
            if rec.get("from") and when < rec["from"]:
                continue
            if rec.get("until") and when > rec["until"]:
                continue
            ref = f"{rec['id']}@{when}"
            if ref in known:
                continue
            known.add(ref)
            item = {k: v for k, v in rec.items() if k not in ("id", "day", "from", "until")}
            item.update({"id": None, "date": when, "paid": False, "ref": ref})
            out.append(item)
    return _sort(out)


def totals(items: Iterable[dict[str, Any]]) -> dict[str, float]:
    """Sums per kind, what is still to pay, the income still expected and what is left."""
    t = dict.fromkeys(("income", "fixed", "variable", "savings", "to_pay", "expected"), 0.0)
    for x in items:
        amount = x.get("amount") or 0.0
        kind = x.get("kind") if x.get("kind") in KINDS else "variable"
        t[kind] += amount
        if not x.get("paid"):
            if kind == "income":
                t["expected"] += amount
            elif kind in COSTS:
                t["to_pay"] += amount
    t["costs"] = t["fixed"] + t["variable"]
    t["left"] = t["income"] - t["costs"] - t["savings"]
    return {k: round(v, 2) for k, v in t.items()}


def forecast(data: dict[str, Any], person: dict[str, Any], count: int = FORECAST_PERIODS) -> list[dict[str, Any]]:
    """The coming periods: the recurring items that will fall in them and what is already planned."""
    items = person_items(data, person["id"])
    known = {x["ref"] for x in items if x.get("ref")}
    recurring = [r for r in data["recurring"] if r["person"] == person["id"]]
    out = []
    start = person["next_start"]
    for _ in range(count):
        end = next_start(start, person["begin_day"])
        planned = [x for x in items if start <= x["date"] < end]
        out.append({"start": start, "end": end, "items": _sort(generate(recurring, start, start, end, known) + planned)})
        start = end
    return out


def start_period(data: dict[str, Any], person_id: str, start: str | None = None) -> None:
    """Start a new period on start, or only move the end of the running period when start is None.

    With a start, the items before it go to the archive and the recurring items of the new period are added. Without
    one (the begin day changed), the end moves and the recurring items that now fall in the period are added. Items
    after the start stay where they are.
    """
    person = get_person(data, person_id)
    old_start, old_end = person["start"], person["next_start"]
    begin = iso_date(start) or old_start
    if begin < old_start:
        raise ValueError("The start lies before the running period")
    end = next_start(begin, person["begin_day"])
    items = person_items(data, person_id)
    known = {x["ref"] for x in items if x.get("ref")}
    closed = [x for x in items if x["date"] < begin] if begin > old_start else []
    if closed:
        data["archive"].append({"id": new_id(), "person": person_id, "start": old_start, "end": begin, "items": closed})
        closed_ids = {id(x) for x in closed}
        data["items"] = [x for x in data["items"] if id(x) not in closed_ids]
    person["start"], person["next_start"] = begin, end
    recurring = [r for r in data["recurring"] if r["person"] == person_id]
    lower = begin if begin > old_start else old_end
    for item in generate(recurring, begin, lower, end, known):
        item["id"] = new_id()
        item["person"] = person_id
        data["items"].append(item)


def set_begin_day(data: dict[str, Any], person_id: str, begin_day: int) -> None:
    """Change the begin day; the end of the running period moves with it."""
    person = get_person(data, person_id)
    person["begin_day"] = _int(begin_day, person["begin_day"], 1, MAX_BEGIN_DAY)
    start_period(data, person_id, None)


def roll_over(data: dict[str, Any], today: str) -> list[str]:
    """Start the new periods that are due, also several when Home Assistant was off for a while. Returns the people."""
    changed = []
    for person in data["people"]:
        guard = 0
        while person["next_start"] and person["next_start"] <= today and guard < 36:
            start_period(data, person["id"], person["next_start"])
            changed.append(person["id"])
            guard += 1
    return changed


def due_reminders(data: dict[str, Any], today: str, days_late: int) -> list[tuple[dict[str, Any], int]]:
    """Items to pay yourself that are due today, or were due days_late days ago and are still open.

    Returns (item, days overdue) pairs.
    """
    late = add_days(today, -days_late) if days_late > 0 else None
    out = []
    for item in data["items"]:
        if not item.get("manual") or item.get("paid") or item.get("amount", 0) <= 0:
            continue
        if item["date"] == today:
            out.append((item, 0))
        elif late and item["date"] == late:
            out.append((item, days_late))
    return out


def find(data: dict[str, Any], item_id: str) -> tuple[str, dict[str, Any], dict[str, Any] | None] | None:
    """Where an id is: ("item", item, None), ("archive", item, period), ("recurring", rec, None) or ("wish", wish, None)."""
    for item in data["items"]:
        if item["id"] == item_id:
            return "item", item, None
    for period in data["archive"]:
        for item in period["items"]:
            if item["id"] == item_id:
                return "archive", item, period
    for rec in data["recurring"]:
        if rec["id"] == item_id:
            return "recurring", rec, None
    for wish in data["wishlist"]:
        if wish["id"] == item_id:
            return "wish", wish, None
    return None


def categories(data: dict[str, Any]) -> list[str]:
    """All categories in use, for suggestions."""
    found = {x.get("category") for x in data["items"] + data["recurring"]}
    found |= {x.get("category") for p in data["archive"] for x in p["items"]}
    return sorted(c for c in found if c)


# ---- import of the old to-do lists ----
_OLD_KIND = {"vast": "fixed", "los": "variable", "inkomst": "income", "sparen": "savings"}


def _old_json(text: Any) -> dict[str, Any]:
    try:
        value = json.loads(text or "{}")
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _old_common(x: dict[str, Any]) -> dict[str, Any]:
    return {
        "amount": x.get("bedrag"),
        "category": x.get("categorie"),
        "supplier": x.get("leverancier"),
        "manual": x.get("zelf"),
        "credit_card": x.get("creditcard"),
        "mutual": x.get("onderling"),
    }


def from_old_item(todo: dict[str, Any], person: str) -> dict[str, Any]:
    """An item from the old to-do list of a person (description holds JSON with Dutch keys)."""
    x = _old_json(todo.get("description"))
    raw = {
        **_old_common(x),
        "id": todo.get("uid"),
        "name": todo.get("summary"),
        "date": todo.get("due"),
        "kind": _OLD_KIND.get(x.get("soort"), "variable"),
        "paid": todo.get("status") == "completed",
        "ref": x.get("vast_id"),
    }
    return clean_item(raw, person)


def from_old_recurring(todo: dict[str, Any], person: str) -> dict[str, Any]:
    """A recurring item from the old list of fixed items. The id stays the same, so refs keep working."""
    x = _old_json(todo.get("description"))
    raw = {
        **_old_common(x),
        "id": todo.get("uid"),
        "name": todo.get("summary"),
        "kind": _OLD_KIND.get(x.get("soort"), "fixed"),
        "day": x.get("dag", 0),
        "from": x.get("vanaf"),
        "until": x.get("tot"),
    }
    return clean_recurring(raw, person)


def from_old_period(todo: dict[str, Any]) -> dict[str, Any] | None:
    """An earlier period from the old archive list, or None when it is not one."""
    x = _old_json(todo.get("description"))
    person, start, end = str(x.get("persoon") or ""), iso_date(x.get("start")), iso_date(x.get("eind"))
    if not person or not start or not end:
        return None
    items = []
    for post in x.get("posten") or []:
        if not isinstance(post, dict):
            continue
        raw = {
            **_old_common(post),
            "name": post.get("naam"),
            "date": post.get("datum"),
            "kind": _OLD_KIND.get(post.get("soort"), "variable"),
            "paid": post.get("ok"),
            "ref": post.get("vast_id"),
        }
        items.append(clean_item(raw, person))
    return {"id": new_id(), "person": person, "start": start, "end": end, "items": items}


def from_old_wish(todo: dict[str, Any]) -> dict[str, Any]:
    """A wish from the old wishlist."""
    x = _old_json(todo.get("description"))
    return clean_wish(
        {
            "id": todo.get("uid"),
            "name": todo.get("summary"),
            "amount": x.get("bedrag"),
            "priority": x.get("prio"),
            "link": x.get("link"),
            "bought": todo.get("status") == "completed",
        }
    )
