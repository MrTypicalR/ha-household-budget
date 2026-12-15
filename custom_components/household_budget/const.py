"""Constants of the Household Budget integration."""

from __future__ import annotations

DOMAIN = "household_budget"
STORAGE_VERSION = 1
SAVE_DELAY = 2

CONF_PEOPLE = "people"
CONF_BEGIN_DAY = "begin_day"
CONF_NOTIFY = "notify"
CONF_NOTIFY_TIME = "notify_time"
CONF_REMINDER_DAYS = "reminder_days"
CONF_OPEN_PATH = "open_path"
CONF_DEVICES = "devices"

DEFAULT_NAME = "Budget"
DEFAULT_NOTIFY_TIME = "09:00:00"
DEFAULT_REMINDER_DAYS = 3
ROLL_OVER_TIME = (0, 5, 0)

# Button in the push message; the item id follows.
ACTION_PREFIX = "HOUSEHOLD_BUDGET_PAID_"
EVENT_NOTIFICATION_ACTION = "mobile_app_notification_action"

FRONTEND_URL_BASE = "/household_budget_static"
CARD_FILENAME = "household-budget-card.js"

SERVICE_START_NEW_PERIOD = "start_new_period"
SERVICE_ADD_ITEM = "add_item"
SERVICE_MARK_PAID = "mark_paid"
SERVICE_IMPORT_TODO_LISTS = "import_todo_lists"
