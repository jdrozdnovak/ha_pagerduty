"""Sensors for the PagerDuty integration."""

import logging
from collections import defaultdict
from homeassistant.components.sensor import SensorEntity
from homeassistant.const import Platform
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from .const import DOMAIN
from .entity import pagerduty_device_info

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass, entry, async_add_entities):
    """Set up PagerDuty sensors from a config entry."""
    coordinator = entry.runtime_data
    user_id = coordinator.data.get("user_id", "")

    sensor_descriptions = [
        {
            "key": "total_incidents",
            "name": "PagerDuty Total Incidents",
            "value_fn": lambda data: len(data.get("incidents", [])),
            "unique_id": f"pagerduty_total_incidents{user_id}",
            "attribute_fn": lambda data: calculate_attributes(data, None),
            "native_unit_of_measurement": "incidents",
            "state_class": "measurement",
        },
        {
            "key": "assigned_incidents",
            "name": "PagerDuty Assigned Incidents",
            "value_fn": lambda data: sum(
                1
                for incident in data.get("incidents", [])
                for assignee in incident.get("assignments", [])
                if assignee.get("assignee", {}).get("id") == user_id
            ),
            "unique_id": f"pagerduty_assigned_{user_id}",
            "attribute_fn": lambda data: calculate_assigned_incidents_attributes(
                data, user_id
            ),
            "native_unit_of_measurement": "incidents",
            "state_class": "measurement",
        },
    ]

    services_data = coordinator.data.get("services", [])
    for service in services_data:
        service_id = service["id"]
        service_name = service["summary"]
        team_name = service.get("team_name")
        team_id = service.get("team_id")
        service_key = f"{team_id}_{service_id}" if team_id else service_id
        unique_id = f"pagerduty_{service_key}"
        if entry.unique_id:
            # Users on the same team have the same services, so the ID has to
            # contain the user as well.
            old_unique_id = unique_id
            unique_id = f"pagerduty_{entry.unique_id}_{service_key}"
            migrate_unique_id(hass, entry, old_unique_id, unique_id)
        if team_name:
            _LOGGER.debug("User is part of team, using team_name")
            sensor_name = f"PD-{team_name}-{service_name}"
        else:
            _LOGGER.debug("Skipping team name")
            sensor_name = f"PD-{service_name}"
        sensor_descriptions.append(
            {
                "key": f"service_{service_id}",
                "name": sensor_name,
                "value_fn": lambda data, service_id=service_id: sum(
                    1
                    for incident in data.get("incidents", [])
                    if incident["service"]["id"] == service_id
                ),
                "unique_id": unique_id,
                "attribute_fn": lambda data, service_id=service_id: calculate_attributes(
                    data, service_id
                ),
                "native_unit_of_measurement": "incidents",
                "state_class": "measurement",
            }
        )

    sensors = [
        PagerDutySensor(coordinator, desc) for desc in sensor_descriptions
    ]
    _LOGGER.debug("PagerDuty sensors created: %s", sensors)
    # The coordinator already holds fresh data, no extra update is needed.
    async_add_entities(sensors)


def migrate_unique_id(hass, entry, old_unique_id, new_unique_id):
    """Move a sensor of an older version to its new unique ID.

    This keeps its entity ID, history and settings.
    """
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id(
        Platform.SENSOR, DOMAIN, old_unique_id
    )
    if (
        entity_id
        and registry.async_get(entity_id).config_entry_id == entry.entry_id
        and not registry.async_get_entity_id(
            Platform.SENSOR, DOMAIN, new_unique_id
        )
    ):
        registry.async_update_entity(entity_id, new_unique_id=new_unique_id)


def calculate_attributes(data, service_id):
    """Calculate attributes for a sensor."""

    urgency_counts = defaultdict(int)
    status_counts = defaultdict(int)
    for incident in data.get("incidents", []):
        if service_id is None or incident["service"]["id"] == service_id:
            urgency = incident.get("urgency", "unknown")
            status = incident.get("status", "unknown")
            urgency_counts[urgency] += 1
            status_counts[status] += 1
    return {
        "urgency_low": urgency_counts["low"],
        "urgency_high": urgency_counts["high"],
        "status_triggered": status_counts["triggered"],
        "status_acknowledged": status_counts["acknowledged"],
    }


def calculate_assigned_incidents_attributes(data, user_id):
    """Calculate attributes for assigned incidents."""
    assigned_incidents = []
    for incident in data.get("incidents", []):
        for assignee in incident.get("assignments", []):
            if assignee.get("assignee", {}).get("id") == user_id:
                incident_to_add = {
                    "impacted_service": incident["service"].get(
                        "summary", "Unknown"
                    )
                    if "service" in incident
                    else "Unknown",
                    "title": incident.get("title", "Unknown"),
                    "description": incident.get("description", "Unknown"),
                    "status": incident.get("status", "Unknown"),
                    "urgency": incident.get("urgency", "Unknown"),
                }
                assigned_incidents.append(incident_to_add)
    return {"assigned_incidents": assigned_incidents}


class PagerDutySensor(CoordinatorEntity, SensorEntity):
    """Generic sensor for PagerDuty incidents."""

    def __init__(self, coordinator, description):
        """Initialize the sensor."""
        super().__init__(coordinator)
        self._attr_name = description["name"]
        self._value_fn = description["value_fn"]
        self._attr_unique_id = description["unique_id"]
        self._attribute_fn = description["attribute_fn"]
        self._native_unit_of_measurement = description.get(
            "native_unit_of_measurement"
        )
        self._state_class = description.get("state_class")
        self._attr_device_info = pagerduty_device_info(coordinator)
        _LOGGER.debug("Initialized PagerDuty sensor: %s", self._attr_name)

    @property
    def native_value(self):
        """Return the state of the sensor."""
        value = self._value_fn(self.coordinator.data)
        _LOGGER.debug("Sensor '%s' native value: %s", self._attr_name, value)
        return value

    @property
    def extra_state_attributes(self):
        """Return additional state attributes."""
        attributes = self._attribute_fn(self.coordinator.data)
        _LOGGER.debug(
            "Sensor '%s' extra state attributes: %s",
            self._attr_name,
            attributes,
        )
        return attributes

    @property
    def native_unit_of_measurement(self):
        """Return the unit of measurement."""
        return self._native_unit_of_measurement

    @property
    def state_class(self):
        """Return the state class of the sensor."""
        return self._state_class
