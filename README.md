# Household Budget for Home Assistant

<img src="custom_components/household_budget/brand/icon.png" alt="Household Budget icon" width="96" align="right">

A household budget in Home Assistant: what comes in, what goes out and what is left, per person and together.
Every person has their own period that starts on a day of their choice (usually when the salary comes in). Fixed
items come back every period by themselves; variable costs are added in a few taps on the dashboard card.

Nothing is linked to a bank. You tick items off yourself, or with the Paid button in a reminder.

## Features

- **Periods per person.** A new period starts by itself at 00:05 on the begin day. A period lasts at least 20 days.
  The items of the old period go to the earlier periods, and the recurring items of the new one are added. Changing
  the begin day moves the end of the running period.
- **Recurring items** on a day of the month, or at the start of the period, with an optional from and until date.
- **Forecast** of the coming twelve periods, from the recurring items and what is already planned.
- **Reminders** for items you pay yourself (no direct debit): a push message on the day itself and, if it is still
  open, again some days later. The message has a **Paid** button and never contains an amount. In the options you
  turn reminders on or off, choose the time, and pick the phones of each person (Home Assistant Companion app).
- **Sensors** per person (Left, Left per week, To pay, Income, Fixed costs, Variable costs, Savings, Period start,
  Next period) and for the household (Left, To pay, Income, Costs, Savings, Wishlist). Payments between the people
  (marked "mutual") do not count in the household totals.
- **Wishlist** shared by the household.
- **Dashboard card** `custom:household-budget-card`, loaded by the integration itself. A page per person and one
  for everyone together. The card texts are in Dutch.
- **Actions**: `household_budget.add_item`, `household_budget.mark_paid`, `household_budget.start_new_period`,
  and `household_budget.import_todo_lists` to copy a budget from the to-do lists of the earlier budget card.

The data is stored in Home Assistant only (`.storage/household_budget.<entry id>`), and is part of its backups.
Diagnostics contain counts and dates, no names or amounts.

## Installation

With the Home Assistant Marketplace: add this repository as a custom repository (category Integration),
download Household Budget and restart Home Assistant. The repository is private, so the Marketplace needs access
to it.

By hand: copy `custom_components/household_budget` to the `custom_components` folder of your Home Assistant
configuration and restart.

Then go to **Settings > Devices & services > Add integration > Household Budget**, enter the names of the people
and the begin day.

## The card

```yaml
type: custom:household-budget-card
```

Options:

| Option     | Meaning                                                                 |
| ---------- | ----------------------------------------------------------------------- |
| `person`   | Show only the page of this person (their id, such as `ann`), or `together`. |
| `entry_id` | Only needed if there is more than one budget, which is not possible now. |

Without `person`, the card opens on the page of the person whose user name starts with their name, and shows tabs.

## Moving over from the earlier budget card

The earlier budget card kept everything in local to-do lists, with JSON in the description of each item. Copy one
person at a time; the lists are only read, never changed:

```yaml
action: household_budget.import_todo_lists
data:
  person: ann
  items_list: todo.budget_ann
  recurring_list: todo.budget_ann_vaste_posten
  archive_list: todo.budget_archief
  wishlist_list: todo.budget_wensenlijst   # only for the first person: the wishlist is shared
  begin_day: 21
  period_start: "2026-11-21"
  next_period: "2026-12-21"
```

Ids are kept, so recurring items are not added twice. After checking the result, turn off the old automations and
remove the old card and lists.

## Development

- `logic.py` holds all budget arithmetic without Home Assistant; `python tests/test_logic.py` tests it.
- `tests/test_integration.py` runs in a real Home Assistant with `pytest-homeassistant-custom-component`
  (Linux; see the GitHub workflow).
- `tests/card-preview.html` shows the card with made-up data and a fake websocket. Serve the repository with a web
  server and open `/tests/card-preview.html`.

## License

[MIT](LICENSE)
