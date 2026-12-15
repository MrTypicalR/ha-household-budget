"""Sensors: the running period of each person, and the household together."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN
from .manager import BudgetConfigEntry, BudgetManager

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class BudgetSensorDescription(SensorEntityDescription):
    """A sensor and where its value comes from."""

    value_fn: Callable[[dict[str, Any]], Any]


def _money(key: str, field: str) -> BudgetSensorDescription:
    return BudgetSensorDescription(
        key=key,
        translation_key=key,
        device_class=SensorDeviceClass.MONETARY,
        suggested_display_precision=2,
        value_fn=lambda v: v[field],
    )


def _date(key: str, field: str) -> BudgetSensorDescription:
    return BudgetSensorDescription(
        key=key,
        translation_key=key,
        device_class=SensorDeviceClass.DATE,
        value_fn=lambda v: date.fromisoformat(v[field]) if v.get(field) else None,
    )


PERSON_SENSORS: tuple[BudgetSensorDescription, ...] = (
    _money("left", "left"),
    _money("left_per_week", "left_per_week"),
    _money("to_pay", "to_pay"),
    _money("income", "income"),
    _money("fixed_costs", "fixed"),
    _money("variable_costs", "variable"),
    _money("savings", "savings"),
    _date("period_start", "start"),
    _date("next_period", "next_start"),
)

HOUSEHOLD_SENSORS: tuple[BudgetSensorDescription, ...] = (
    _money("left", "left"),
    _money("to_pay", "to_pay"),
    _money("income", "income"),
    _money("costs", "costs"),
    _money("savings", "savings"),
    _money("wishlist", "wishlist"),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: BudgetConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """One device per person and one for the household."""
    manager = entry.runtime_data
    entities: list[BudgetSensor] = [BudgetSensor(manager, d, None) for d in HOUSEHOLD_SENSORS]
    for person in manager.data["people"]:
        entities += [BudgetSensor(manager, d, person) for d in PERSON_SENSORS]
    async_add_entities(entities)


class BudgetSensor(SensorEntity):
    """A number of the running budget period."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    entity_description: BudgetSensorDescription

    def __init__(
        self, manager: BudgetManager, description: BudgetSensorDescription, person: dict[str, Any] | None
    ) -> None:
        """Bind the sensor to a person, or to the household when person is None."""
        self.entity_description = description
        self._manager = manager
        self._person_id = person["id"] if person else None
        entry = manager.entry
        owner = self._person_id or "household"
        self._attr_unique_id = f"{entry.entry_id}_{owner}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry.entry_id}_{owner}")},
            name=f"{entry.title} {person['name']}" if person else entry.title,
            entry_type=DeviceEntryType.SERVICE,
            manufacturer="Household Budget",
            model="Person" if person else "Household",
        )
        if description.device_class == SensorDeviceClass.MONETARY:
            self._attr_native_unit_of_measurement = manager.hass.config.currency

    def _values(self) -> dict[str, Any] | None:
        if self._person_id is None:
            return self._manager.household_values()
        return self._manager.person_values(self._person_id)

    @property
    def available(self) -> bool:
        """Unavailable when the person is gone."""
        return self._values() is not None

    @property
    def native_value(self) -> Any:
        """The value from the budget."""
        values = self._values()
        return None if values is None else self.entity_description.value_fn(values)

    async def async_added_to_hass(self) -> None:
        """Update after every change in the budget."""
        self.async_on_remove(self._manager.async_add_listener(self.async_write_ha_state))
