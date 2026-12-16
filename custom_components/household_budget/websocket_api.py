"""Websocket commands for the dashboard card: one subscription with all data, and the changes."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError

from .const import DOMAIN
from .logic import MAX_BEGIN_DAY
from .manager import BudgetManager, get_manager

type Handler = Callable[[BudgetManager, dict[str, Any]], Any]


@callback
def async_register_websocket(hass: HomeAssistant) -> None:
    """Register the commands once."""
    for command in (ws_subscribe, *_COMMANDS):
        websocket_api.async_register_command(hass, command)


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/subscribe", vol.Optional("entry_id"): str})
@callback
def ws_subscribe(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Send all data now and after every change. After a reload the card gets {"reload": true} and subscribes again."""
    try:
        manager = get_manager(hass, msg.get("entry_id"))
    except HomeAssistantError as err:
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, str(err))
        return

    @callback
    def forward() -> None:
        connection.send_message(websocket_api.event_message(msg["id"], manager.snapshot()))

    connection.subscriptions[msg["id"]] = manager.async_add_listener(forward)
    connection.send_result(msg["id"])
    forward()


def _command(name: str, schema: dict[Any, Any], handler: Handler) -> Callable[..., None]:
    @websocket_api.websocket_command(
        {vol.Required("type"): f"{DOMAIN}/{name}", vol.Optional("entry_id"): str, **schema}
    )
    @callback
    def command(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
        try:
            result = handler(get_manager(hass, msg.get("entry_id")), msg)
        except HomeAssistantError as err:
            connection.send_error(msg["id"], websocket_api.ERR_HOME_ASSISTANT_ERROR, str(err))
            return
        connection.send_result(msg["id"], result)

    return command


_COMMANDS = (
    _command(
        "save_item",
        {vol.Required("item"): dict, vol.Optional("period_id"): str},
        lambda m, msg: {"id": m.save_item(msg["item"], msg.get("period_id"))},
    ),
    _command("save_recurring", {vol.Required("item"): dict}, lambda m, msg: {"id": m.save_recurring(msg["item"])}),
    _command("save_wish", {vol.Required("wish"): dict}, lambda m, msg: {"id": m.save_wish(msg["wish"])}),
    # Not "id": that is the number of the websocket message itself.
    _command("delete", {vol.Required("item_id"): str}, lambda m, msg: m.delete(msg["item_id"])),
    _command(
        "set_paid",
        {vol.Required("ids"): [str], vol.Required("paid"): bool},
        lambda m, msg: {"count": m.set_paid(msg["ids"], msg["paid"])},
    ),
    _command(
        "set_begin_day",
        {vol.Required("person"): str, vol.Required("day"): vol.All(int, vol.Range(min=1, max=MAX_BEGIN_DAY))},
        lambda m, msg: m.set_begin_day(msg["person"], msg["day"]),
    ),
    _command(
        "start_period",
        {vol.Required("person"): str, vol.Optional("start"): str},
        lambda m, msg: m.start_period(msg["person"], msg.get("start")),
    ),
)
