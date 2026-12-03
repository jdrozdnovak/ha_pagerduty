"""Shared entity helpers for the PagerDuty integration."""

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo

from .const import DOMAIN


def pagerduty_device_info(coordinator) -> DeviceInfo:
    """Return the device that groups all entities of one PagerDuty user."""
    unique_device_name = (
        f"PagerDuty_{coordinator.data.get('user_id', 'default_user_id')}"
    )
    return DeviceInfo(
        identifiers={(DOMAIN, unique_device_name)},
        name=unique_device_name,
        manufacturer="PagerDuty Inc.",
        entry_type=DeviceEntryType.SERVICE,
    )
