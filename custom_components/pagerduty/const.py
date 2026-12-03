"""Constants for the PagerDuty integration."""

DOMAIN = "pagerduty"

CONF_API_KEY = "api_key"
CONF_API_BASE_URL = "api_base_url"
CONF_API_SERVER = "api_server"
CONF_IGNORED_TEAM_IDS = "ignored_team_ids"

DEFAULT_API_SERVER = "US"
API_BASE_URLS = {
    "US": "https://api.pagerduty.com",
    "EU": "https://api.eu.pagerduty.com",
}
DEFAULT_API_BASE_URL = API_BASE_URLS[DEFAULT_API_SERVER]

REQUIRED_ROLES = [
    "abilities.read",
    "oncalls.read",
    "schedules.read",
    "services.read",
]
