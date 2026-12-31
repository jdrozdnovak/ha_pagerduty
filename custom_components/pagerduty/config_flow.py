"""Config flow for the PagerDuty integration."""

import voluptuous as vol
import logging
from homeassistant import config_entries
from homeassistant.const import CONF_API_KEY
from .const import (
    API_BASE_URLS,
    CONF_API_BASE_URL,
    CONF_API_SERVER,
    CONF_IGNORED_TEAM_IDS,
    DEFAULT_API_SERVER,
    DOMAIN,
    REQUIRED_ROLES,
)
from .coordinator import fetch_user
from pagerduty import RestApiV2Client, Error

_LOGGER = logging.getLogger(__name__)


class PagerDutyConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for PagerDuty integration."""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        """Handle the initial step."""
        errors = {}

        if user_input is not None:
            api_key = user_input[CONF_API_KEY]
            self._async_abort_entries_match({CONF_API_KEY: api_key})

            api_base_url = self._get_api_url(
                user_input.get(CONF_API_SERVER, DEFAULT_API_SERVER)
            )

            user, error = await self.hass.async_add_executor_job(
                self._test_api_key, api_key, api_base_url
            )
            if error is None:
                if user is not None:
                    # The entities belong to the user, so a second key of the
                    # same user would only add duplicates.
                    await self.async_set_unique_id(user["id"])
                    self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=self._get_title(user),
                    data={**user_input, CONF_API_BASE_URL: api_base_url},
                )
            errors["base"] = error

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(
                    {
                        vol.Required(CONF_API_KEY): str,
                        vol.Optional(CONF_IGNORED_TEAM_IDS, default=""): str,
                        vol.Optional(
                            CONF_API_SERVER, default=DEFAULT_API_SERVER
                        ): vol.In(list(API_BASE_URLS)),
                    }
                ),
                user_input,
            ),
            errors=errors,
        )

    @staticmethod
    def _get_api_url(api_server):
        """Return the API base URL based on the server choice."""
        return API_BASE_URLS.get(api_server, API_BASE_URLS[DEFAULT_API_SERVER])

    @staticmethod
    def _get_title(user):
        """Name the entry after its user and account: "Alex Smith (acme)".

        The user alone is not enough, a work and a personal account usually
        carry the same name.
        """
        if user is None:
            return "PagerDuty"
        # html_url looks like https://acme.pagerduty.com/users/PABC123
        html_url = user.get("html_url") or ""
        subdomain = html_url.removeprefix("https://").split(".")[0]
        return f"{user['name']} ({subdomain})" if subdomain else user["name"]

    @staticmethod
    def _test_api_key(api_key, api_base_url):
        """Test the API key. Return its user and an error key, if any."""
        try:
            with RestApiV2Client(api_key, base_url=api_base_url) as session:
                abilities = session.rget("/abilities")
                user = fetch_user(session)
            _LOGGER.debug(f"Available roles: {abilities}")
        except Error as e:
            _LOGGER.error(f"Failed to access PagerDuty API: {e}")
            status = getattr(e.response, "status_code", None)
            if status in (401, 403):
                return None, "invalid_api_key"
            return None, "cannot_connect"
        return user, None

    def _validate_user_roles(self, abilities):
        """Check if user has the required roles based on abilities."""
        # for future role check discovery
        processed_abilities = set()

        for ability in abilities:
            base_ability = ability.replace(".read", "")
            processed_abilities.add(base_ability)

        return any(role in processed_abilities for role in REQUIRED_ROLES)
