"""The PagerDuty integration for Home Assistant."""

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_API_KEY, CONF_NAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation, discovery
from homeassistant.helpers.typing import ConfigType
from pagerduty import RestApiV2Client

from .const import (
    CONF_API_BASE_URL,
    CONF_IGNORED_TEAM_IDS,
    DEFAULT_API_BASE_URL,
    DOMAIN,
)
from .coordinator import PagerDutyDataUpdateCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.SENSOR, Platform.CALENDAR]
CONFIG_SCHEMA = config_validation.config_entry_only_config_schema(DOMAIN)


def create_client(api_key: str, api_base_url: str | None) -> RestApiV2Client:
    """Create a PagerDuty REST API client.

    Building the client does blocking I/O, so call this from an executor.
    """
    return RestApiV2Client(api_key, base_url=api_base_url or DEFAULT_API_BASE_URL)


def parse_team_ids(value: str | list[str] | None) -> set[str]:
    """Turn the comma-separated team ID option into a set of team IDs."""
    if not value:
        return set()
    if isinstance(value, str):
        value = value.split(",")
    return {team_id.strip() for team_id in value if team_id.strip()}


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the PagerDuty integration."""
    # Loaded here and not per config entry, because a single notify action
    # serves all accounts.
    hass.async_create_task(
        discovery.async_load_platform(
            hass, Platform.NOTIFY, DOMAIN, {CONF_NAME: DOMAIN}, config
        )
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up PagerDuty from a config entry."""
    api_key = entry.data[CONF_API_KEY]
    api_base_url = entry.data.get(CONF_API_BASE_URL) or DEFAULT_API_BASE_URL
    ignored_team_ids = parse_team_ids(entry.data.get(CONF_IGNORED_TEAM_IDS))

    _LOGGER.debug("Ignored team IDs: %s", ignored_team_ids)
    _LOGGER.debug("API base URL: %s", api_base_url)

    session = await hass.async_add_executor_job(
        create_client, api_key, api_base_url
    )
    coordinator = PagerDutyDataUpdateCoordinator(
        hass, entry, session, ignored_team_ids
    )

    # Raises ConfigEntryNotReady when PagerDuty cannot be reached, so Home
    # Assistant retries the setup instead of loading without data.
    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = coordinator

    # Entries created by older versions do not have a unique ID yet.
    user_id = coordinator.data["user_id"]
    if (
        user_id
        and entry.unique_id is None
        and not hass.config_entries.async_entry_for_domain_unique_id(
            DOMAIN, user_id
        )
    ):
        hass.config_entries.async_update_entry(entry, unique_id=user_id)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a PagerDuty config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(
        entry, PLATFORMS
    )
    if unload_ok:
        await hass.async_add_executor_job(entry.runtime_data.session.close)
    return unload_ok
