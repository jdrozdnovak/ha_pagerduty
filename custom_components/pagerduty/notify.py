"""Notify platform for the PagerDuty integration."""

import logging
from pagerduty import EventsApiV2Client, Error
from homeassistant.components.notify import BaseNotificationService
from .const import API_BASE_URLS, DOMAIN

_LOGGER = logging.getLogger(__name__)


async def async_get_service(hass, config, discovery_info=None):
    """Get the PagerDuty notification service."""
    if discovery_info is None:
        return None

    return PagerDutyNotificationService()


class PagerDutyNotificationService(BaseNotificationService):
    """Trigger PagerDuty incidents from the notify action.

    One action serves all configured accounts, the service ID decides which
    of them is used.
    """

    async def async_send_message(self, message="", **kwargs):
        """Send a message to PagerDuty."""
        service_id = (kwargs.get("data") or {}).get("service_id")
        if not service_id:
            _LOGGER.error(
                "Service ID not provided for PagerDuty notification."
            )
            return

        # Start with the accounts that list the service. The others are still
        # worth a try, because the service may belong to an ignored team.
        entries = sorted(
            self.hass.config_entries.async_loaded_entries(DOMAIN),
            key=lambda entry: not any(
                service["id"] == service_id
                for service in entry.runtime_data.data["services"]
            ),
        )
        await self.hass.async_add_executor_job(
            self._trigger, entries, service_id, message
        )

    def _trigger(self, entries, service_id, message):
        """Trigger an incident with the first account that has the service."""
        errors = []
        for entry in entries:
            session = entry.runtime_data.session
            try:
                integration_key = get_integration_key(session, service_id)
            except Error as e:
                errors.append(f"{entry.title}: {e}")
                continue
            if integration_key:
                break
            errors.append(f"{entry.title}: the service has no integration key")
        else:
            reason = "; ".join(errors) or "no PagerDuty account is loaded"
            _LOGGER.error(
                f"Failed to retrieve PagerDuty integration key for service_id: {service_id}: {reason}"
            )
            return

        events_api_base_url = (
            "https://events.pagerduty.com"
            if session.url == API_BASE_URLS["US"]
            else "https://events.eu.pagerduty.com"
        )
        event_session = EventsApiV2Client(integration_key)
        event_session.url = events_api_base_url

        source = "Home Assistant"

        try:
            event_session.trigger(message, source)
            _LOGGER.debug("Sent notification to PagerDuty")
        except Error as e:
            _LOGGER.error(f"Failed to send notification to PagerDuty: {e}")


def get_integration_key(session, service_id):
    """Retrieve or create integration key for the given service."""
    _LOGGER.debug(f"Retrieving integrations for service ID: {service_id}")
    service_details = session.rget(f"/services/{service_id}")
    _LOGGER.debug(f"Service details received: {service_details}")
    integrations = service_details.get("integrations", [])
    _LOGGER.debug(f"Integrations in service: {integrations}")

    for integration in integrations:
        if "events_api_v2_inbound_integration" in integration["type"]:
            integration_id = integration["id"]
            integration_details = session.rget(
                f"/services/{service_id}/integrations/{integration_id}"
            )
            _LOGGER.debug(f"Integration details: {integration_details}")
            return integration_details.get("integration_key")

    new_integration = {
        "type": "events_api_v2_inbound_integration",
        "name": "Home Assistant Integration",
    }
    created_integration = session.rpost(
        f"/services/{service_id}/integrations", json=new_integration
    )
    _LOGGER.debug(f"Created new integration: {created_integration}")
    return created_integration.get("integration_key")
