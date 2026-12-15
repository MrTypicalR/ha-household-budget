"""Tests for logic.py. They need no Home Assistant.

Run: python tests/test_logic.py
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys
import unittest

_PATH = Path(__file__).resolve().parents[1] / "custom_components" / "household_budget" / "logic.py"
_SPEC = importlib.util.spec_from_file_location("budget_logic", _PATH)
assert _SPEC is not None and _SPEC.loader is not None
L = importlib.util.module_from_spec(_SPEC)
sys.modules["budget_logic"] = L
_SPEC.loader.exec_module(L)


def person(**kwargs):
    values = {"id": "ann", "name": "Ann", "begin_day": 21, "start": "2026-11-21", "next_start": "2026-12-21"}
    values.update(kwargs)
    return values


def data_with(*people, items=(), recurring=()):
    data = L.empty()
    data["people"] = [dict(p) for p in people] or [person()]
    data["items"] = [L.clean_item(x) for x in items]
    data["recurring"] = [L.clean_recurring(x) for x in recurring]
    return data


class DateTests(unittest.TestCase):
    def test_next_start_same_month(self):
        # 2026-12-01 + 20 days = 2026-12-21, which is the begin day itself
        self.assertEqual(L.next_start("2026-12-01", 21), "2026-12-21")

    def test_next_start_next_month(self):
        # 2026-11-21 + 20 = 2026-12-11; the 21st of December is later, so that one
        self.assertEqual(L.next_start("2026-11-21", 21), "2026-12-21")
        # 2026-12-15 + 20 = 2027-01-04; the 1st of January is before that, so February
        self.assertEqual(L.next_start("2026-12-15", 1), "2027-02-01")

    def test_next_start_clamps_begin_day(self):
        self.assertEqual(L.next_start("2027-01-31", 31), "2027-02-28")
        self.assertEqual(L.next_start("2027-01-10", 0), "2027-02-01")

    def test_initial_start(self):
        self.assertEqual(L.initial_start("2026-12-15", 21), "2026-11-21")
        self.assertEqual(L.initial_start("2026-12-21", 21), "2026-12-21")
        self.assertEqual(L.initial_start("2027-01-05", 24), "2026-12-24")

    def test_iso_date(self):
        self.assertEqual(L.iso_date("2026-12-15T10:00:00"), "2026-12-15")
        self.assertEqual(L.iso_date("2026-02-30"), "")
        self.assertEqual(L.iso_date(None), "")
        self.assertEqual(L.iso_date("15-12-2026"), "")


class CleanTests(unittest.TestCase):
    def test_clean_item(self):
        x = L.clean_item({"name": " Rent ", "amount": "12,5", "kind": "nope", "manual": 1, "category": "", "x": 1}, "ann")
        self.assertEqual(x["name"], "Rent")
        self.assertEqual(x["amount"], 12.5)
        self.assertEqual(x["kind"], "variable")
        self.assertTrue(x["manual"])
        self.assertNotIn("category", x)
        self.assertNotIn("x", x)
        self.assertEqual(x["person"], "ann")
        self.assertTrue(x["id"])

    def test_bad_amounts(self):
        self.assertEqual(L.clean_item({"amount": "abc"})["amount"], 0.0)
        self.assertEqual(L.clean_item({"amount": float("nan")})["amount"], 0.0)

    def test_clean_wish_link(self):
        self.assertEqual(L.clean_wish({"link": "javascript:alert(1)"})["link"], "")
        self.assertEqual(L.clean_wish({"link": "https://example.com"})["link"], "https://example.com")
        self.assertEqual(L.clean_wish({"priority": 9})["priority"], 5)

    def test_normalize_drops_bad_periods(self):
        data = L.normalize({"archive": [{"person": "ann", "start": "x", "end": "2026-01-01"}], "people": [{}]})
        self.assertEqual(data["archive"], [])
        self.assertEqual(data["people"], [])

    def test_slug(self):
        self.assertEqual(L.slug("Ann-Marie "), "ann_marie")
        self.assertEqual(L.slug("!!"), "person")


class GenerateTests(unittest.TestCase):
    rec = [
        {"id": "r1", "person": "ann", "name": "Rent", "amount": 900, "kind": "fixed", "day": 1},
        {"id": "r2", "person": "ann", "name": "Salary", "amount": 3000, "kind": "income", "day": 0},
        {"id": "r3", "person": "ann", "name": "Phone", "amount": 20, "kind": "fixed", "day": 31},
    ]

    def test_period_across_month(self):
        recurring = [L.clean_recurring(r) for r in self.rec]
        out = L.generate(recurring, "2026-11-21", "2026-11-21", "2026-12-21", set())
        self.assertEqual(
            [(x["name"], x["date"]) for x in out],
            [("Salary", "2026-11-21"), ("Phone", "2026-11-30"), ("Rent", "2026-12-01")],
        )
        self.assertEqual(out[0]["ref"], "r2@2026-11-21")
        self.assertIsNone(out[0]["id"])
        self.assertFalse(out[0]["paid"])
        self.assertNotIn("day", out[0])

    def test_known_refs_are_skipped(self):
        recurring = [L.clean_recurring(r) for r in self.rec]
        out = L.generate(recurring, "2026-11-21", "2026-11-21", "2026-12-21", {"r1@2026-12-01"})
        self.assertNotIn("Rent", [x["name"] for x in out])

    def test_from_and_until(self):
        recurring = [L.clean_recurring({**self.rec[0], "from": "2026-12-02"}), L.clean_recurring({**self.rec[2], "until": "2026-11-29"})]
        self.assertEqual(L.generate(recurring, "2026-11-21", "2026-11-21", "2026-12-21", set()), [])

    def test_lower_bound_skips_start_items(self):
        # The begin day changed: only what falls after the old end is added, not the items at the start.
        recurring = [L.clean_recurring(r) for r in self.rec]
        out = L.generate(recurring, "2026-11-21", "2026-12-21", "2027-01-21", set())
        self.assertEqual([(x["name"], x["date"]) for x in out], [("Phone", "2026-12-31"), ("Rent", "2027-01-01")])


class PeriodTests(unittest.TestCase):
    def make(self):
        return data_with(
            person(),
            items=[
                {"id": "a", "person": "ann", "name": "Shop", "date": "2026-12-01", "amount": 30, "kind": "variable", "paid": True},
                {"id": "b", "person": "ann", "name": "Later", "date": "2027-01-05", "amount": 10, "kind": "variable"},
                {"id": "c", "person": "ann", "name": "No date", "amount": 5, "kind": "variable"},
            ],
            recurring=[
                {"id": "r1", "person": "ann", "name": "Rent", "amount": 900, "kind": "fixed", "day": 1},
                {"id": "r2", "person": "ann", "name": "Salary", "amount": 3000, "kind": "income", "day": 0},
            ],
        )

    def test_current_items(self):
        data = self.make()
        self.assertEqual({x["id"] for x in L.current_items(data, data["people"][0])}, {"a", "c"})

    def test_start_period_archives_and_generates(self):
        data = self.make()
        L.start_period(data, "ann", "2026-12-21")
        p = data["people"][0]
        self.assertEqual((p["start"], p["next_start"]), ("2026-12-21", "2027-01-21"))
        self.assertEqual(len(data["archive"]), 1)
        period = data["archive"][0]
        self.assertEqual((period["start"], period["end"]), ("2026-11-21", "2026-12-21"))
        self.assertEqual({x["id"] for x in period["items"]}, {"a", "c"})
        names = sorted((x["name"], x["date"]) for x in data["items"])
        self.assertEqual(names, [("Later", "2027-01-05"), ("Rent", "2027-01-01"), ("Salary", "2026-12-21")])
        self.assertTrue(all(x["id"] and x["person"] == "ann" for x in data["items"]))

    def test_start_period_twice_adds_nothing_twice(self):
        data = self.make()
        L.start_period(data, "ann", "2026-12-21")
        before = len(data["items"])
        L.start_period(data, "ann", None)
        self.assertEqual(len(data["items"]), before)

    def test_start_before_running_period_fails(self):
        data = self.make()
        with self.assertRaises(ValueError):
            L.start_period(data, "ann", "2026-11-01")

    def test_set_begin_day_moves_end_and_adds(self):
        data = self.make()
        L.set_begin_day(data, "ann", 25)
        p = data["people"][0]
        self.assertEqual((p["start"], p["next_start"]), ("2026-11-21", "2026-12-25"))
        self.assertEqual(data["archive"], [])
        # Nothing of the recurring items falls between 21 and 25 December.
        self.assertEqual(len(data["items"]), 3)

    def test_roll_over_catches_up(self):
        data = self.make()
        changed = L.roll_over(data, "2027-02-22")
        self.assertEqual(changed, ["ann", "ann", "ann"])
        p = data["people"][0]
        self.assertEqual((p["start"], p["next_start"]), ("2027-02-21", "2027-03-21"))
        self.assertEqual(len(data["archive"]), 3)
        self.assertEqual(L.roll_over(data, "2027-02-22"), [])

    def test_forecast(self):
        data = self.make()
        out = L.forecast(data, data["people"][0], 2)
        self.assertEqual([(f["start"], f["end"]) for f in out], [("2026-12-21", "2027-01-21"), ("2027-01-21", "2027-02-21")])
        self.assertEqual(
            [(x["name"], x["date"]) for x in out[0]["items"]],
            [("Salary", "2026-12-21"), ("Rent", "2027-01-01"), ("Later", "2027-01-05")],
        )
        self.assertEqual([(x["name"], x["date"]) for x in out[1]["items"]], [("Salary", "2027-01-21"), ("Rent", "2027-02-01")])
        # The forecast does not change the data.
        self.assertEqual(len(data["items"]), 3)

    def test_forecast_skips_planned_occurrence(self):
        data = self.make()
        data["items"].append(L.clean_item({"person": "ann", "name": "Rent", "date": "2027-01-03", "amount": 950, "kind": "fixed", "ref": "r1@2027-01-01"}))
        rent = [x for x in L.forecast(data, data["people"][0], 1)[0]["items"] if x["name"] == "Rent"]
        self.assertEqual([(x["amount"], x["date"]) for x in rent], [(950, "2027-01-03")])


class TotalsTests(unittest.TestCase):
    def test_totals(self):
        t = L.totals(
            [
                {"amount": 3000, "kind": "income", "paid": True},
                {"amount": 100, "kind": "income"},
                {"amount": 900, "kind": "fixed", "paid": True},
                {"amount": 50.10, "kind": "fixed"},
                {"amount": 20.20, "kind": "variable"},
                {"amount": 200, "kind": "savings"},
            ]
        )
        self.assertEqual(t["income"], 3100)
        self.assertEqual(t["expected"], 100)
        self.assertEqual(t["to_pay"], 70.3)
        self.assertEqual(t["costs"], 970.3)
        self.assertEqual(t["left"], 1929.7)


class PeopleTests(unittest.TestCase):
    def test_sync_people(self):
        data = data_with(person(), items=[{"person": "ann", "name": "x", "amount": 1}])
        L.sync_people(data, [{"id": "ann", "name": "Anne"}, {"id": "bob", "name": "Bob"}], "2026-12-15", 24)
        self.assertEqual([p["name"] for p in data["people"]], ["Anne", "Bob"])
        bob = L.get_person(data, "bob")
        self.assertEqual((bob["begin_day"], bob["start"], bob["next_start"]), (24, "2026-11-24", "2026-12-24"))
        L.sync_people(data, [{"id": "bob", "name": "Bob"}], "2026-12-15")
        self.assertEqual([p["id"] for p in data["people"]], ["bob"])
        self.assertEqual(data["items"], [])
        self.assertFalse(L.has_data(data, "bob"))


class ReminderTests(unittest.TestCase):
    def test_due_reminders(self):
        data = data_with(
            person(),
            items=[
                {"id": "t", "person": "ann", "name": "Today", "date": "2026-12-15", "amount": 10, "manual": True},
                {"id": "l", "person": "ann", "name": "Late", "date": "2026-12-12", "amount": 10, "manual": True},
                {"id": "p", "person": "ann", "name": "Paid", "date": "2026-12-15", "amount": 10, "manual": True, "paid": True},
                {"id": "d", "person": "ann", "name": "Debit", "date": "2026-12-15", "amount": 10},
                {"id": "z", "person": "ann", "name": "Zero", "date": "2026-12-15", "amount": 0, "manual": True},
            ],
        )
        self.assertEqual([(x["id"], d) for x, d in L.due_reminders(data, "2026-12-15", 3)], [("t", 0), ("l", 3)])
        self.assertEqual([x["id"] for x, _ in L.due_reminders(data, "2026-12-15", 0)], ["t"])


class FindTests(unittest.TestCase):
    def test_find(self):
        data = data_with(person(), items=[{"id": "i", "person": "ann"}], recurring=[{"id": "r", "person": "ann"}])
        data["archive"].append({"id": "p", "person": "ann", "start": "2026-10-21", "end": "2026-11-21", "items": [L.clean_item({"id": "a"}, "ann")]})
        data["wishlist"].append(L.clean_wish({"id": "w"}))
        self.assertEqual(L.find(data, "i")[0], "item")
        where, item, period = L.find(data, "a")
        self.assertEqual((where, period["id"]), ("archive", "p"))
        self.assertEqual(L.find(data, "r")[0], "recurring")
        self.assertEqual(L.find(data, "w")[0], "wish")
        self.assertIsNone(L.find(data, "nope"))


class ImportTests(unittest.TestCase):
    def test_item(self):
        todo = {
            "uid": "u1",
            "summary": "Insurance",
            "due": "2026-12-01",
            "status": "completed",
            "description": json.dumps({"bedrag": 120.5, "soort": "vast", "categorie": "Zorg", "zelf": True, "vast_id": "v1@2026-12-01"}),
        }
        x = L.from_old_item(todo, "ann")
        self.assertEqual(
            (x["id"], x["name"], x["date"], x["amount"], x["kind"], x["paid"], x["category"], x["manual"], x["ref"]),
            ("u1", "Insurance", "2026-12-01", 120.5, "fixed", True, "Zorg", True, "v1@2026-12-01"),
        )

    def test_bad_description(self):
        x = L.from_old_item({"uid": "u", "summary": "X", "description": "not json"}, "ann")
        self.assertEqual((x["amount"], x["kind"]), (0.0, "variable"))

    def test_recurring_keeps_id(self):
        todo = {"uid": "v1", "summary": "Rent", "description": json.dumps({"bedrag": 900, "soort": "vast", "dag": 1, "vanaf": "2026-01-01", "tot": ""})}
        r = L.from_old_recurring(todo, "ann")
        self.assertEqual((r["id"], r["day"], r["from"], r["kind"]), ("v1", 1, "2026-01-01", "fixed"))
        self.assertNotIn("until", r)

    def test_period(self):
        desc = {"persoon": "ann", "start": "2026-10-21", "eind": "2026-11-21", "posten": [{"naam": "Shop", "datum": "2026-11-01", "ok": True, "bedrag": 12, "soort": "los"}, "bad"]}
        p = L.from_old_period({"uid": "x", "summary": "Ann 2026-10-21", "description": json.dumps(desc)})
        self.assertEqual((p["person"], p["start"], p["end"], len(p["items"])), ("ann", "2026-10-21", "2026-11-21", 1))
        self.assertTrue(p["items"][0]["paid"])
        self.assertIsNone(L.from_old_period({"description": "{}"}))

    def test_wish(self):
        w = L.from_old_wish({"uid": "w", "summary": "Lamp", "status": "completed", "description": json.dumps({"bedrag": 40, "prio": 2, "link": "https://x.nl"})})
        self.assertEqual((w["id"], w["amount"], w["priority"], w["link"], w["bought"]), ("w", 40, 2, "https://x.nl", True))


if __name__ == "__main__":
    unittest.main(verbosity=1)
