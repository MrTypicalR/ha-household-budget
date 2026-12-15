"""Actions of Household Budget, for automations and scripts."""

from __future__ import annotations

import voluptuous as vol

from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse, callback
from homeassistant.helpers import config_validation as cv

from .const import (
    DOMAIN,
    SERVICE_ADD_ITEM,
    SERVICE_IMPORT_TODO_LISTS,
    SERVICE_MARK_PAID,
    SERVICE_START_NEW_PERIOD,
)
from .logic import KINDS, MAX_BEGIN_DAY
from .manager import get_manager

SCHEMA_START_NEW_PERIOD = vol.Schema({vol.Required("person"): cv.string, vol.Optional("start"): cv.date})
SCHEMA_ADD_ITEM = vol.Schema(
    {
        vol.Required("person"): cv.string,
        vol.Required("name"): cv.string,
        vol.Required("amount"): vol.Coerce(float),
        vol.Optional("kind", default="variable"): vol.In(KINDS),
        vol.Optional("date"): cv.date,
        vol.Optional("paid", default=False): cv.boolean,
        vol.Optional("category"): cv.string,
        vol.Optional("manual", default=False): cv.boolean,
    }
)
SCHEMA_MARK_PAID = vol.Schema({vol.Required("item_id"): cv.string, vol.Optional("paid", default=True): cv.boolean})
SCHEMA_IMPORT = vol.Schema(
    {
        vol.Required("person"): cv.string,
        vol.Required("items_list"): cv.entity_id,
        vol.Required("recurring_list"): cv.entity_id,
        vol.Optional("archive_list"): cv.entity_id,
        vol.Optional("wishlist_list"): cv.entity_id,
        vol.Optional("begin_day"): vol.All(vol.Coerce(int), vol.Range(min=1, max=MAX_BEGIN_DAY)),
        vol.Optional("period_start"): cv.date,
        vol.Optional("next_period"): cv.date,
        vol.Optional("replace", default=False): cv.boolean,
    }
)


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the actions."""

    async def start_new_period(call: ServiceCall) -> None:
        start = call.data.get("start")
        get_manager(hass).start_period(call.data["person"], start.isoformat() if start else None)

    async def add_item(call: ServiceCall) -> ServiceResponse:
        raw = dict(call.data)
        if raw.get("date"):
            raw["date"] = raw["date"].isoformat()
        else:
            raw["date"] = get_manager(hass).today()
        return {"id": get_manager(hass).save_item(raw)}

    async def mark_paid(call: ServiceCall) -> None:
        get_manager(hass).set_paid([call.data["item_id"]], call.data["paid"])

    async def import_todo_lists(call: ServiceCall) -> ServiceResponse:
        data = call.data
        return await get_manager(hass).async_import(
            data["person"],
            data["items_list"],
            data["recurring_list"],
            data.get("archive_list"),
            data.get("wishlist_list"),
            data.get("begin_day"),
            data["period_start"].isoformat() if data.get("period_start") else None,
            data["next_period"].isoformat() if data.get("next_period") else None,
            data["replace"],
        )

    hass.services.async_register(DOMAIN, SERVICE_START_NEW_PERIOD, start_new_period, SCHEMA_START_NEW_PERIOD)
    hass.services.async_register(
        DOMAIN, SERVICE_ADD_ITEM, add_item, SCHEMA_ADD_ITEM, supports_response=SupportsResponse.OPTIONAL
    )
    hass.services.async_register(DOMAIN, SERVICE_MARK_PAID, mark_paid, SCHEMA_MARK_PAID)
    hass.services.async_register(
        DOMAIN,
        SERVICE_IMPORT_TODO_LISTS,
        import_todo_lists,
        SCHEMA_IMPORT,
        supports_response=SupportsResponse.OPTIONAL,
    )
