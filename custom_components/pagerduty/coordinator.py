"""Data update coordinator for the PagerDuty integration."""

import logging
from homeassistant.util import dt as dt_util
from datetime import timedelta
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)
from pagerduty import Error, HttpError
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)
SCAN_INTERVAL = timedelta(seconds=30)


def fetch_user(session):
    """Return the user whose data the API key shows, or None if unknown.

    A personal key belongs to a user. An account-level key does not, so the
    account owner is used instead.
    """
    try:
        return session.rget("/users/me", params={"include[]": "teams"})
    except HttpError as e:
        # PagerDuty answers 400 to account-level keys. After any other error
        # the key may be personal, and the owner is then someone else.
        if e.response.status_code != 400:
            raise

    users = session.rget("/users", params={"include[]": "teams"})
    owners = [u for u in users if u["role"] == "owner"]
    if not owners:
        _LOGGER.error("Could not find an owner for the account")
        return None
    if len(owners) > 1:
        _LOGGER.warning("Multiple owners found; using the first encountered")
    return owners[0]


class PagerDutyDataUpdateCoordinator(DataUpdateCoordinator):
    """Class to manage fetching PagerDuty data."""

    def __init__(self, hass, config_entry, session, ignored_team_ids):
        """Initialize."""
        self.session = session
        self.ignored_team_ids = set(ignored_team_ids)
        self.teams = {}
        self._on_calls_failed = False
        _LOGGER.debug(f"Ignored teams: {ignored_team_ids}")

        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL,
        )

    async def _async_update_data(self):
        """Fetch data from the PagerDuty API."""
        try:
            user = await self.hass.async_add_executor_job(
                fetch_user, self.session
            )
            _LOGGER.debug(f"Fetched user: {user}")

            if user is None:
                user_id = None
                _LOGGER.debug("No user data available, account key may be in use")
                # Retrieve all teams in the account
                self.teams = await self.hass.async_add_executor_job(self.fetch_teams)
            else:
                user_id = user.get("id")
                _LOGGER.debug(f"User ID: {user_id}")
                # Use teams associated with this user
                self.teams = {
                    team["id"]: team["name"] for team in user.get("teams", [])
                }

            team_ids = list(self.teams.keys())
            active_team_ids = [
                team_id
                for team_id in team_ids
                if team_id not in self.ignored_team_ids
            ]

            if team_ids and not active_team_ids:
                # Every team is ignored. Do not fall back to listing all
                # services of the account, that would include the ignored ones.
                services = []
            else:
                services = await self.hass.async_add_executor_job(
                    self.fetch_services, active_team_ids
                )
            _LOGGER.debug(f"Filtered services: {services[:2]}")

            service_ids = [service["id"] for service in services]
            _LOGGER.debug(f"Service IDs: {service_ids}")

            incidents = await self.hass.async_add_executor_job(
                self.fetch_incidents, service_ids
            )
            _LOGGER.debug(f"Fetched incidents. Sample: {incidents[:2]}")

            try:
                on_calls = await self.hass.async_add_executor_job(
                    self.fetch_on_calls, user_id
                )
            except Error as e:
                # The calendar must not take the incident sensors down with
                # it. Keep the shifts of the last successful update.
                if not self._on_calls_failed:
                    _LOGGER.warning(
                        "Could not fetch on-call shifts, the calendar keeps "
                        "the last ones fetched: %s",
                        e,
                    )
                    self._on_calls_failed = True
                on_calls = self.data.get("on_calls", []) if self.data else []
            else:
                if self._on_calls_failed:
                    _LOGGER.info("Fetching on-call shifts works again")
                    self._on_calls_failed = False

            return {
                "user_id": user_id,
                "services": services,
                "incidents": incidents,
                "on_calls": on_calls,
            }
        except Exception as e:
            # The coordinator logs the failure, once, when it starts failing.
            raise UpdateFailed(f"Error communicating with API: {e}") from e

    def fetch_teams(self):
        """Fetch team data."""
        teams = self.session.list_all("teams")
        return {team["id"]: team["name"] for team in teams}

    def fetch_on_calls(self, user_id):
        """Fetch all pages of rendered shifts overlapping the 14-day window.

        The window starts at local midnight so it includes earlier shifts today.
        """
        today = dt_util.now().replace(hour=0, minute=0, second=0, microsecond=0)
        until = today + timedelta(days=14)

        on_call_params = {
            "time_zone": str(today.tzinfo),
            "since": today.isoformat(),
            "until": until.isoformat(),
        }
        if user_id:
            on_call_params["user_ids[]"] = user_id

        return self.session.list_all("oncalls", params=on_call_params)

    def fetch_services(self, team_ids):
        """Fetch services for given team IDs, or all services without them."""
        params = {"include[]": "teams"}
        if team_ids:
            params["team_ids[]"] = team_ids

        all_services = self.session.list_all("services", params=params)
        for service in all_services:
            teams = service.get("teams") or []
            if teams:
                first_team = teams[0]
                service["team_name"] = first_team.get("name", "Unknown")
                service["team_id"] = first_team.get("id", "Unknown")
            else:
                # A service does not have to belong to a team.
                service["team_name"] = None
                service["team_id"] = None

        return all_services

    def fetch_incidents(self, service_ids):
        """Fetch incidents for given service IDs."""
        all_incidents = []
        all_incidents = self.session.list_all(
            "incidents",
            params={
                "service_ids[]": service_ids,
                "statuses[]": ["acknowledged", "triggered"],
                "include[]": "users",
            },
        )
        return all_incidents
