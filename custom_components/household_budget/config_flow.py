"""Setting up Household Budget, and its options: reminders per person and the people themselves."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigEntryState, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    BooleanSelector,
    DeviceSelector,
    DeviceSelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TimeSelector,
)

from . import logic
from .const import (
    CONF_BEGIN_DAY,
    CONF_DEVICES,
    CONF_NOTIFY,
    CONF_NOTIFY_TIME,
    CONF_OPEN_PATH,
    CONF_PEOPLE,
    CONF_REMINDER_DAYS,
    DEFAULT_NAME,
    DEFAULT_NOTIFY_TIME,
    DEFAULT_REMINDER_DAYS,
    DOMAIN,
)
from .manager import configured_people


def parse_people(names: Any, current: list[dict[str, str]] | None = None) -> tuple[list[dict[str, str]], str | None]:
    """People from the names that were typed. Known names keep their id. Returns (people, error key)."""
    if isinstance(names, str):
        names = [names]
    by_name = {p["name"].casefold(): p["id"] for p in current or []}
    people: list[dict[str, str]] = []
    for raw in names or []:
        name = str(raw).strip()
        if not name:
            continue
        person_id = by_name.get(name.casefold()) or logic.slug(name)
        if any(p["id"] == person_id for p in people):
            return [], "duplicate_people"
        people.append({"id": person_id, "name": name})
    if not people:
        return [], "no_people"
    return people, None


class BudgetConfigFlow(ConfigFlow, domain=DOMAIN):
    """One budget per Home Assistant."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for a name, the people and the day their period begins."""
        errors: dict[str, str] = {}
        if user_input is not None:
            people, error = parse_people(user_input.get(CONF_PEOPLE))
            if error:
                errors[CONF_PEOPLE] = error
            else:
                return self.async_create_entry(
                    title=str(user_input.get(CONF_NAME) or "").strip() or DEFAULT_NAME,
                    data={CONF_PEOPLE: people, CONF_BEGIN_DAY: int(user_input[CONF_BEGIN_DAY])},
                )
        schema = vol.Schema(
            {
                vol.Required(CONF_NAME, default=DEFAULT_NAME): TextSelector(),
                vol.Required(CONF_PEOPLE): TextSelector(TextSelectorConfig(multiple=True)),
                vol.Required(CONF_BEGIN_DAY, default=1): NumberSelector(
                    NumberSelectorConfig(min=1, max=logic.MAX_BEGIN_DAY, step=1, mode=NumberSelectorMode.BOX)
                ),
            }
        )
        return self.async_show_form(
            step_id="user", data_schema=self.add_suggested_values_to_schema(schema, user_input or {}), errors=errors
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """The options of the budget."""
        return BudgetOptionsFlow()


class BudgetOptionsFlow(OptionsFlow):
    """Reminders (on or off, when, and to which phones per person) and the people."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Choose what to change."""
        return self.async_show_menu(step_id="init", menu_options=["notifications", "people"])

    async def async_step_notifications(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Reminders for items you pay yourself. The phone fields carry the names of the people."""
        people = configured_people(self.config_entry)
        options = dict(self.config_entry.options)
        if user_input is not None:
            devices = {p["id"]: list(user_input.get(p["name"]) or []) for p in people}
            options.update(
                {
                    CONF_NOTIFY: bool(user_input.get(CONF_NOTIFY)),
                    CONF_NOTIFY_TIME: str(user_input.get(CONF_NOTIFY_TIME) or DEFAULT_NOTIFY_TIME),
                    CONF_REMINDER_DAYS: int(user_input.get(CONF_REMINDER_DAYS, DEFAULT_REMINDER_DAYS)),
                    CONF_OPEN_PATH: str(user_input.get(CONF_OPEN_PATH) or "").strip(),
                    CONF_DEVICES: devices,
                }
            )
            return self.async_create_entry(data=options)

        fields: dict[Any, Any] = {
            vol.Required(CONF_NOTIFY, default=False): BooleanSelector(),
            vol.Required(CONF_NOTIFY_TIME, default=DEFAULT_NOTIFY_TIME): TimeSelector(),
            vol.Required(CONF_REMINDER_DAYS, default=DEFAULT_REMINDER_DAYS): NumberSelector(
                NumberSelectorConfig(min=0, max=14, step=1, mode=NumberSelectorMode.BOX)
            ),
            vol.Optional(CONF_OPEN_PATH): TextSelector(),
        }
        for person in people:
            fields[vol.Optional(person["name"])] = DeviceSelector(
                DeviceSelectorConfig(integration="mobile_app", multiple=True)
            )
        chosen = options.get(CONF_DEVICES) or {}
        suggested = {**options, **{p["name"]: chosen.get(p["id"], []) for p in people}}
        return self.async_show_form(
            step_id="notifications",
            data_schema=self.add_suggested_values_to_schema(vol.Schema(fields), suggested),
        )

    async def async_step_people(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Add or remove people. Someone with items, recurring items or earlier periods cannot be removed."""
        current = configured_people(self.config_entry)
        errors: dict[str, str] = {}
        if user_input is not None:
            people, error = parse_people(user_input.get(CONF_PEOPLE), current)
            if not error:
                removed = {p["id"] for p in current} - {p["id"] for p in people}
                if removed:
                    if self.config_entry.state is not ConfigEntryState.LOADED:
                        error = "not_loaded"
                    elif any(logic.has_data(self.config_entry.runtime_data.data, pid) for pid in removed):
                        error = "person_has_data"
            if error:
                errors[CONF_PEOPLE] = error
            else:
                return self.async_create_entry(data={**self.config_entry.options, CONF_PEOPLE: people})
        schema = vol.Schema({vol.Required(CONF_PEOPLE): TextSelector(TextSelectorConfig(multiple=True))})
        return self.async_show_form(
            step_id="people",
            data_schema=self.add_suggested_values_to_schema(schema, {CONF_PEOPLE: [p["name"] for p in current]}),
            errors=errors,
        )
