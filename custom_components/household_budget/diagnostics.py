"""Diagnostics: counts and dates only. Names and amounts stay out, as they are private."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from .const import CONF_DEVICES
from .manager import BudgetConfigEntry


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: BudgetConfigEntry) -> dict[str, Any]:
    """What is set up, without names or amounts."""
    data = entry.runtime_data.data
    options = {k: v for k, v in entry.options.items() if k not in (CONF_DEVICES, "people")}
    people = []
    for number, person in enumerate(data["people"], 1):
        pid = person["id"]
        people.append(
            {
                "person": number,
                "begin_day": person["begin_day"],
                "start": person["start"],
                "next_start": person["next_start"],
                "items": sum(x["person"] == pid for x in data["items"]),
                "recurring": sum(x["person"] == pid for x in data["recurring"]),
                "earlier_periods": sum(x["person"] == pid for x in data["archive"]),
                "phones": len((entry.options.get(CONF_DEVICES) or {}).get(pid) or []),
            }
        )
    return {"options": options, "people": people, "wishes": len(data["wishlist"])}
