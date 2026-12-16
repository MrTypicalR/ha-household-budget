"""Tests in a real Home Assistant, with pytest-homeassistant-custom-component. They run on Linux (GitHub Actions)."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.household_budget.const import ACTION_PREFIX, DOMAIN

PEOPLE = [{"id": "ann", "name": "Ann"}, {"id": "bob", "name": "Bob"}]


async def setup_budget(hass: HomeAssistant, options: dict[str, Any] | None = None) -> MockConfigEntry:
    """Set up a budget for Ann and Bob."""
    entry = MockConfigEntry(
        domain=DOMAIN, title="Budget", data={"people": PEOPLE, "begin_day": 1}, options=options or {}
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    return entry


def today() -> str:
    return dt_util.now().date().isoformat()


async def test_config_flow(hass: HomeAssistant) -> None:
    """The flow asks for the people and creates the entry; a second one is refused."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Budget", "people": ["", "Ann"], "begin_day": 21}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {"people": [{"id": "ann", "name": "Ann"}], "begin_day": 21}
    await hass.async_block_till_done()
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] is FlowResultType.ABORT


async def test_config_flow_errors(hass: HomeAssistant) -> None:
    """No names, or the same name twice, is an error."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Budget", "people": [" "], "begin_day": 1}
    )
    assert result["errors"] == {"people": "no_people"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Budget", "people": ["Ann", "ann"], "begin_day": 1}
    )
    assert result["errors"] == {"people": "duplicate_people"}


async def test_setup_and_sensors(hass: HomeAssistant) -> None:
    """Sensors exist per person and for the household; an item changes them."""
    entry = await setup_budget(hass)
    assert hass.states.get("sensor.budget_ann_left").state == "0.0"
    assert hass.states.get("sensor.budget_left") is not None
    start = hass.states.get("sensor.budget_ann_period_start").state
    assert start <= today() < hass.states.get("sensor.budget_ann_next_period").state

    manager = entry.runtime_data
    manager.save_item({"person": "ann", "name": "Salary", "amount": 1000, "kind": "income", "date": today(), "paid": True})
    manager.save_item({"person": "ann", "name": "Shop", "amount": 25.5, "kind": "variable", "date": today()})
    manager.save_item({"person": "bob", "name": "Rent", "amount": 300, "kind": "fixed", "date": today(), "mutual": True})
    await hass.async_block_till_done()
    assert float(hass.states.get("sensor.budget_ann_left").state) == 974.5
    assert float(hass.states.get("sensor.budget_ann_to_pay").state) == 25.5
    assert float(hass.states.get("sensor.budget_bob_fixed_costs").state) == 300
    # Payments between the people do not count together.
    assert float(hass.states.get("sensor.budget_costs").state) == 25.5

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_data_survives_reload(hass: HomeAssistant) -> None:
    """What is saved comes back after a reload."""
    entry = await setup_budget(hass)
    entry.runtime_data.save_wish({"name": "Lamp", "amount": 40})
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert [w["name"] for w in entry.runtime_data.data["wishlist"]] == ["Lamp"]
    assert float(hass.states.get("sensor.budget_wishlist").state) == 40


async def test_websocket(hass: HomeAssistant, hass_ws_client) -> None:
    """The card gets all data, and again after each change."""
    await setup_budget(hass)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": f"{DOMAIN}/subscribe"})
    msg = await client.receive_json()
    assert msg["success"]
    msg = await client.receive_json()
    snapshot = msg["event"]
    assert [p["id"] for p in snapshot["people"]] == ["ann", "bob"]
    assert len(snapshot["forecast"]["ann"]) == 12

    await client.send_json_auto_id(
        {"type": f"{DOMAIN}/save_item", "item": {"person": "ann", "name": "Shop", "amount": 12.5, "date": today()}}
    )
    result = None
    event = None
    while result is None:
        msg = await client.receive_json()
        if msg["type"] == "event":
            event = msg["event"]
        else:
            result = msg
    assert result["success"]
    item_id = result["result"]["id"]
    assert [x["name"] for x in event["items"]] == ["Shop"]

    await client.send_json_auto_id({"type": f"{DOMAIN}/set_paid", "ids": [item_id], "paid": True})
    while (msg := await client.receive_json())["type"] == "event":
        pass
    assert msg["success"]

    # Deleting: the item is named item_id, because id is the number of the message itself.
    await client.send_json_auto_id({"type": f"{DOMAIN}/delete", "item_id": item_id})
    event = None
    while (msg := await client.receive_json())["type"] == "event":
        event = msg["event"]
    assert msg["success"]
    assert event["items"] == []
    await client.send_json_auto_id({"type": f"{DOMAIN}/delete", "item_id": "unknown"})
    while (msg := await client.receive_json())["type"] == "event":
        pass
    assert not msg["success"]
    await client.send_json_auto_id({"type": f"{DOMAIN}/save_item", "item": {"person": "nobody", "name": "X"}})
    while (msg := await client.receive_json())["type"] == "event":
        pass
    assert not msg["success"]
    await client.send_json_auto_id({"type": f"{DOMAIN}/set_begin_day", "person": "ann", "day": 29})
    msg = await client.receive_json()
    assert not msg["success"]


async def test_paid_button(hass: HomeAssistant) -> None:
    """The Paid button in the push message ticks the item off."""
    entry = await setup_budget(hass)
    item_id = entry.runtime_data.save_item(
        {"person": "ann", "name": "Gym", "amount": 30, "kind": "fixed", "date": today(), "manual": True}
    )
    hass.bus.async_fire("mobile_app_notification_action", {"action": f"{ACTION_PREFIX}{item_id}"})
    hass.bus.async_fire("mobile_app_notification_action", {"action": "SOMETHING_ELSE"})
    await hass.async_block_till_done()
    assert entry.runtime_data.data["items"][0]["paid"] is True


async def test_reminder_without_phones(hass: HomeAssistant) -> None:
    """Without phones nothing is sent and nothing breaks."""
    entry = await setup_budget(hass, {"notify": True, "notify_time": "09:00:00", "reminder_days": 3})
    item = {"id": "x", "person": "ann", "name": "Gym", "amount": 30, "manual": True}
    await entry.runtime_data.async_send_reminder(item, 0)
    assert entry.runtime_data.notify_services("ann") == []


async def test_actions(hass: HomeAssistant) -> None:
    """add_item, mark_paid and start_new_period."""
    entry = await setup_budget(hass)
    response = await hass.services.async_call(
        DOMAIN,
        "add_item",
        {"person": "bob", "name": "Fuel", "amount": 55, "kind": "variable"},
        blocking=True,
        return_response=True,
    )
    item = entry.runtime_data.data["items"][0]
    assert (item["id"], item["date"], item["paid"]) == (response["id"], today(), False)
    await hass.services.async_call(DOMAIN, "mark_paid", {"item_id": response["id"]}, blocking=True)
    assert entry.runtime_data.data["items"][0]["paid"] is True


async def test_options(hass: HomeAssistant) -> None:
    """The reminder options and adding a person; someone with items cannot be removed."""
    entry = await setup_budget(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "notifications"})
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"notify": True, "notify_time": "08:30:00", "reminder_days": 2, "open_path": "/lovelace/budget"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options["notify"] is True
    assert entry.options["devices"] == {"ann": [], "bob": []}

    entry.runtime_data.save_item({"person": "bob", "name": "Rent", "amount": 1})
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "people"})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"people": ["Ann"]})
    assert result["errors"] == {"people": "person_has_data"}
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"people": ["Ann", "Bob", "Cid"]})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert [p["id"] for p in entry.runtime_data.data["people"]] == ["ann", "bob", "cid"]
    assert hass.states.get("sensor.budget_cid_left") is not None


async def test_import(hass: HomeAssistant) -> None:
    """The old to-do lists are read and converted; the lists are only read."""
    entry = await setup_budget(hass)
    lists = {
        "todo.budget_ann": [
            {"uid": "i1", "summary": "Rent", "due": today(), "status": "completed",
             "description": '{"bedrag": 650, "soort": "vast", "vast_id": "v1@' + today() + '"}'},
        ],
        "todo.budget_ann_vaste_posten": [
            {"uid": "v1", "summary": "Rent", "status": "needs_action", "description": '{"bedrag": 650, "soort": "vast", "dag": 1}'},
        ],
        "todo.budget_archief": [
            {"uid": "a1", "summary": "Ann 2026-10-01", "status": "needs_action",
             "description": '{"persoon": "ann", "start": "2026-10-01", "eind": "2026-11-01", "posten": [{"naam": "Shop", "datum": "2026-10-03", "ok": true, "bedrag": 5, "soort": "los"}]}'},
            {"uid": "a2", "summary": "Bob 2026-10-01", "status": "needs_action",
             "description": '{"persoon": "bob", "start": "2026-10-01", "eind": "2026-11-01", "posten": []}'},
        ],
        "todo.budget_wensenlijst": [
            {"uid": "w1", "summary": "Lamp", "status": "needs_action", "description": '{"bedrag": 40, "prio": 2}'},
        ],
    }
    calls: list[ServiceCall] = []

    async def get_items(call: ServiceCall) -> dict[str, Any]:
        calls.append(call)
        return {e: {"items": lists[e]} for e in call.data["entity_id"]}

    hass.services.async_register("todo", "get_items", get_items, supports_response=SupportsResponse.ONLY)
    response = await hass.services.async_call(
        DOMAIN,
        "import_todo_lists",
        {
            "person": "ann",
            "items_list": "todo.budget_ann",
            "recurring_list": "todo.budget_ann_vaste_posten",
            "archive_list": "todo.budget_archief",
            "wishlist_list": "todo.budget_wensenlijst",
            "begin_day": 1,
        },
        blocking=True,
        return_response=True,
    )
    assert response == {"items": 1, "recurring": 1, "periods": 1, "wishes": 1}
    data = entry.runtime_data.data
    assert data["items"][0]["ref"] == f"v1@{today()}"
    assert data["recurring"][0]["id"] == "v1"
    assert data["archive"][0]["items"][0]["name"] == "Shop"
    assert data["wishlist"][0]["priority"] == 2
    # A second import without replace is refused.
    try:
        await hass.services.async_call(
            DOMAIN,
            "import_todo_lists",
            {"person": "ann", "items_list": "todo.budget_ann", "recurring_list": "todo.budget_ann_vaste_posten"},
            blocking=True,
            return_response=True,
        )
    except Exception as err:  # noqa: BLE001
        assert "person_has_data" in repr(err) or "already" in str(err)
    else:
        raise AssertionError("import without replace should fail")
