"""Keeps the budget: storage, new periods at night, reminders with a Paid button, and the changes from the card."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, time
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util, slugify

from . import logic
from .const import (
    ACTION_PREFIX,
    CONF_BEGIN_DAY,
    CONF_DEVICES,
    CONF_NOTIFY,
    CONF_NOTIFY_TIME,
    CONF_OPEN_PATH,
    CONF_PEOPLE,
    CONF_REMINDER_DAYS,
    DEFAULT_NOTIFY_TIME,
    DEFAULT_REMINDER_DAYS,
    DOMAIN,
    EVENT_NOTIFICATION_ACTION,
    ROLL_OVER_TIME,
    SAVE_DELAY,
    STORAGE_VERSION,
)

_LOGGER = logging.getLogger(__name__)

type BudgetConfigEntry = ConfigEntry[BudgetManager]


def _error(key: str, **placeholders: str) -> ServiceValidationError:
    return ServiceValidationError(
        translation_domain=DOMAIN, translation_key=key, translation_placeholders=placeholders or None
    )


def get_manager(hass: HomeAssistant, entry_id: str | None = None) -> BudgetManager:
    """The manager of a loaded entry; the only one when no entry_id is given."""
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED and entry_id in (None, entry.entry_id):
            return entry.runtime_data
    raise _error("not_loaded")


def configured_people(entry: ConfigEntry) -> list[dict[str, str]]:
    """The people of an entry: from the options once they were changed there, else from the setup."""
    return list(entry.options.get(CONF_PEOPLE) or entry.data.get(CONF_PEOPLE) or [])


class BudgetManager:
    """The budget of one household."""

    def __init__(self, hass: HomeAssistant, entry: BudgetConfigEntry) -> None:
        """Prepare; async_setup loads the data."""
        self.hass = hass
        self.entry = entry
        self.data: dict[str, Any] = logic.empty()
        self.closed = False
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}", private=True, atomic_writes=True
        )
        self._listeners: list[Callable[[], None]] = []
        self._unsubs: list[CALLBACK_TYPE] = []

    # ---- life cycle ----
    @staticmethod
    def today() -> str:
        """Today in the time zone of Home Assistant."""
        return dt_util.now().date().isoformat()

    async def async_setup(self) -> None:
        """Load the data, start the periods that are due and plan the nightly check and the reminders."""
        self.data = logic.normalize(await self._store.async_load())
        logic.sync_people(
            self.data, configured_people(self.entry), self.today(), int(self.entry.data.get(CONF_BEGIN_DAY, 1))
        )
        logic.roll_over(self.data, self.today())
        await self._store.async_save(self.data)

        hour, minute, second = ROLL_OVER_TIME
        self._unsubs.append(
            async_track_time_change(self.hass, self._async_nightly, hour=hour, minute=minute, second=second)
        )
        if self.entry.options.get(CONF_NOTIFY):
            at = dt_util.parse_time(str(self.entry.options.get(CONF_NOTIFY_TIME) or DEFAULT_NOTIFY_TIME)) or time(9)
            self._unsubs.append(
                async_track_time_change(
                    self.hass, self._async_remind, hour=at.hour, minute=at.minute, second=at.second
                )
            )
        self._unsubs.append(self.hass.bus.async_listen(EVENT_NOTIFICATION_ACTION, self._async_notification_action))

    async def async_unload(self) -> None:
        """Stop the timers, save and tell the cards to subscribe again."""
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        self.closed = True
        await self._store.async_save(self.data)
        for listener in list(self._listeners):
            listener()
        self._listeners.clear()

    @callback
    def async_add_listener(self, listener: Callable[[], None]) -> CALLBACK_TYPE:
        """Call listener after every change; returns the function that stops it."""
        self._listeners.append(listener)

        @callback
        def remove() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return remove

    @callback
    def _changed(self) -> None:
        self._store.async_delay_save(lambda: self.data, SAVE_DELAY)
        for listener in list(self._listeners):
            listener()

    async def _async_nightly(self, now: datetime) -> None:
        if logic.roll_over(self.data, self.today()):
            self._changed()

    # ---- what the card and the sensors read ----
    def snapshot(self) -> dict[str, Any]:
        """Everything the card needs, including the forecast of the coming periods."""
        if self.closed:
            return {"reload": True}
        return {
            "title": self.entry.title,
            "today": self.today(),
            "currency": self.hass.config.currency,
            "people": self.data["people"],
            "items": self.data["items"],
            "recurring": self.data["recurring"],
            "archive": self.data["archive"],
            "wishlist": self.data["wishlist"],
            "forecast": {p["id"]: logic.forecast(self.data, p) for p in self.data["people"]},
            "categories": logic.categories(self.data),
        }

    def person_values(self, person_id: str) -> dict[str, Any] | None:
        """Totals of the running period of a person, with its dates."""
        try:
            person = logic.get_person(self.data, person_id)
        except KeyError:
            return None
        values: dict[str, Any] = logic.totals(logic.current_items(self.data, person))
        weeks = max(logic.days_between(person["start"], person["next_start"]), 1) / 7
        values["left_per_week"] = round(values["left"] / weeks, 2)
        values["start"] = person["start"]
        values["next_start"] = person["next_start"]
        return values

    def household_values(self) -> dict[str, Any]:
        """Totals of the running periods of everyone; payments between the people do not count."""
        items = [
            x for p in self.data["people"] for x in logic.current_items(self.data, p) if not x.get("mutual")
        ]
        values: dict[str, Any] = logic.totals(items)
        values["wishlist"] = round(sum(w["amount"] for w in self.data["wishlist"] if not w["bought"]), 2)
        return values

    # ---- changes ----
    def _person(self, person_id: Any) -> dict[str, Any]:
        try:
            return logic.get_person(self.data, str(person_id or ""))
        except KeyError as err:
            raise _error("unknown_person", person=str(person_id)) from err

    @callback
    def save_item(self, raw: dict[str, Any], period_id: str | None = None) -> str:
        """Add or change an item, also one in an earlier period. Returns its id."""
        if not str(raw.get("name") or "").strip():
            raise _error("name_required")
        found = logic.find(self.data, str(raw["id"])) if raw.get("id") else None
        if found and found[0] in ("item", "archive"):
            item = found[1]
            new = logic.clean_item({**raw, "id": item["id"]}, item["person"])
            item.clear()
            item.update(new)
        elif found:
            raise _error("unknown_item", item=str(raw["id"]))
        elif period_id:
            period = next((p for p in self.data["archive"] if p["id"] == period_id), None)
            if period is None:
                raise _error("unknown_period")
            new = logic.clean_item({**raw, "id": None}, period["person"])
            period["items"].append(new)
        else:
            person = self._person(raw.get("person"))
            new = logic.clean_item({**raw, "id": None}, person["id"])
            self.data["items"].append(new)
        self._changed()
        return new["id"]

    @callback
    def save_recurring(self, raw: dict[str, Any]) -> str:
        """Add or change a recurring item. It counts from the next period that is made."""
        if not str(raw.get("name") or "").strip():
            raise _error("name_required")
        found = logic.find(self.data, str(raw["id"])) if raw.get("id") else None
        if found and found[0] == "recurring":
            rec = found[1]
            new = logic.clean_recurring({**raw, "id": rec["id"]}, rec["person"])
            rec.clear()
            rec.update(new)
        elif found:
            raise _error("unknown_item", item=str(raw["id"]))
        else:
            person = self._person(raw.get("person"))
            new = logic.clean_recurring({**raw, "id": None}, person["id"])
            self.data["recurring"].append(new)
        self._changed()
        return new["id"]

    @callback
    def save_wish(self, raw: dict[str, Any]) -> str:
        """Add or change a wish."""
        if not str(raw.get("name") or "").strip():
            raise _error("name_required")
        found = logic.find(self.data, str(raw["id"])) if raw.get("id") else None
        if found and found[0] == "wish":
            wish = found[1]
            new = logic.clean_wish({**raw, "id": wish["id"]})
            wish.clear()
            wish.update(new)
        elif found:
            raise _error("unknown_item", item=str(raw["id"]))
        else:
            new = logic.clean_wish({**raw, "id": None})
            self.data["wishlist"].append(new)
        self._changed()
        return new["id"]

    @callback
    def delete(self, item_id: str) -> None:
        """Remove an item, an item of an earlier period, a recurring item or a wish."""
        found = logic.find(self.data, item_id)
        if found is None:
            raise _error("unknown_item", item=item_id)
        where, thing, period = found
        if where == "archive" and period is not None:
            period["items"] = [x for x in period["items"] if x is not thing]
        else:
            key = {"item": "items", "recurring": "recurring", "wish": "wishlist"}[where]
            self.data[key] = [x for x in self.data[key] if x is not thing]
        self._changed()

    @callback
    def set_paid(self, ids: list[str], paid: bool) -> int:
        """Tick items (paid or received) or wishes (bought) on or off. Returns how many were found."""
        count = 0
        for item_id in ids:
            found = logic.find(self.data, item_id)
            if found is None or found[0] == "recurring":
                continue
            found[1]["bought" if found[0] == "wish" else "paid"] = bool(paid)
            count += 1
        if not count:
            raise _error("unknown_item", item=", ".join(ids))
        self._changed()
        return count

    @callback
    def set_begin_day(self, person_id: str, day: int) -> None:
        """Change the begin day of a person; the end of the running period moves with it."""
        self._person(person_id)
        logic.set_begin_day(self.data, person_id, day)
        self._changed()

    @callback
    def start_period(self, person_id: str, start: str | None) -> None:
        """Start a new period now (or on start) for a person."""
        self._person(person_id)
        try:
            logic.start_period(self.data, person_id, start or self.today())
        except ValueError as err:
            raise _error("start_before_period") from err
        self._changed()

    # ---- reminders ----
    def notify_services(self, person_id: str) -> list[str]:
        """The notify services (mobile_app_...) of the phones chosen for a person."""
        registry = dr.async_get(self.hass)
        services: list[str] = []
        for device_id in (self.entry.options.get(CONF_DEVICES) or {}).get(person_id) or []:
            device = registry.async_get(device_id)
            if device is None:
                continue
            # Since Home Assistant 2026.12 a device has one config entry; older versions only know the set.
            entry_ids = [device.config_entry_id] if getattr(device, "config_entry_id", None) else device.config_entries
            for entry_id in entry_ids:
                entry = self.hass.config_entries.async_get_entry(entry_id)
                if entry is None or entry.domain != "mobile_app":
                    continue
                service = f"mobile_app_{slugify(str(entry.data.get('device_name') or device.name or ''))}"
                if not self.hass.services.has_service("notify", service):
                    _LOGGER.warning("The phone %s has no notify service %s", device.name, service)
                elif service not in services:
                    services.append(service)
        return services

    async def _async_remind(self, now: datetime) -> None:
        days = int(self.entry.options.get(CONF_REMINDER_DAYS, DEFAULT_REMINDER_DAYS))
        for item, late in logic.due_reminders(self.data, self.today(), days):
            await self.async_send_reminder(item, late)

    async def async_send_reminder(self, item: dict[str, Any], late: int) -> None:
        """Send one reminder to the phones of the person. There is no amount in it: pushes travel via outside servers."""
        if late:
            message = f"{item['name']} was due {late} {'day' if late == 1 else 'days'} ago and is not marked as paid yet."
        else:
            message = f"{item['name']} is due today and is not collected automatically."
        data: dict[str, Any] = {
            "tag": f"{DOMAIN}_{item['id']}",
            "group": "budget",
            "actions": [{"action": f"{ACTION_PREFIX}{item['id']}", "title": "Paid"}],
        }
        if path := str(self.entry.options.get(CONF_OPEN_PATH) or "").strip():
            data["url"] = path
        for service in self.notify_services(item["person"]):
            try:
                await self.hass.services.async_call(
                    "notify", service, {"title": "Budget", "message": message, "data": data}, blocking=True
                )
            except HomeAssistantError as err:
                _LOGGER.warning("Could not send the budget reminder with notify.%s: %s", service, err)

    @callback
    def _async_notification_action(self, event: Event) -> None:
        action = str(event.data.get("action") or "")
        if not action.startswith(ACTION_PREFIX):
            return
        found = logic.find(self.data, action[len(ACTION_PREFIX) :])
        if found and found[0] == "item" and not found[1]["paid"]:
            found[1]["paid"] = True
            self._changed()

    # ---- import ----
    async def async_import(
        self,
        person_id: str,
        items_list: str,
        recurring_list: str,
        archive_list: str | None = None,
        wishlist_list: str | None = None,
        begin_day: int | None = None,
        period_start: str | None = None,
        next_period: str | None = None,
        replace: bool = False,
    ) -> dict[str, int]:
        """Copy the budget of a person from the to-do lists of the earlier budget card. The lists stay as they are."""
        person = self._person(person_id)
        if not replace and logic.has_data(self.data, person_id):
            raise _error("person_has_data", person=person["name"])
        if wishlist_list and not replace and self.data["wishlist"]:
            raise _error("wishlist_has_data")
        lists = [e for e in (items_list, recurring_list, archive_list, wishlist_list) if e]
        response = await self.hass.services.async_call(
            "todo",
            "get_items",
            {"status": ["needs_action", "completed"]},
            target={"entity_id": lists},
            blocking=True,
            return_response=True,
        )
        response = response or {}

        def todos(entity: str | None) -> list[dict[str, Any]]:
            return list((response.get(entity) or {}).get("items") or []) if entity else []

        items = [logic.from_old_item(t, person_id) for t in todos(items_list)]
        recurring = [logic.from_old_recurring(t, person_id) for t in todos(recurring_list)]
        periods = [p for p in map(logic.from_old_period, todos(archive_list)) if p and p["person"] == person_id]
        for key in ("items", "recurring", "archive"):
            self.data[key] = [x for x in self.data[key] if x["person"] != person_id]
        self.data["items"] += items
        self.data["recurring"] += recurring
        self.data["archive"] += sorted(periods, key=lambda p: p["start"])
        wishes = [logic.from_old_wish(t) for t in todos(wishlist_list)]
        if wishlist_list:
            self.data["wishlist"] = wishes
        if begin_day:
            person["begin_day"] = min(max(int(begin_day), 1), logic.MAX_BEGIN_DAY)
        if logic.iso_date(period_start):
            person["start"] = logic.iso_date(period_start)
        if logic.iso_date(next_period):
            person["next_start"] = logic.iso_date(next_period)
        if person["next_start"] <= person["start"]:
            person["next_start"] = logic.next_start(person["start"], person["begin_day"])
        logic.roll_over(self.data, self.today())
        self._changed()
        return {"items": len(items), "recurring": len(recurring), "periods": len(periods), "wishes": len(wishes)}
