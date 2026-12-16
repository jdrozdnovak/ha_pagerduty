"""On-call calendars for the PagerDuty integration.

The combined calendar shows all on-call shifts for the user. In addition, one
per-schedule calendar entity is created for each schedule the user is on-call
for, so automations can react to "I'm on-call for schedule X" without having
to match attributes on the combined entity. Per-schedule entities are
disabled by default; users enable only the ones they need.
"""

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .entity import pagerduty_device_info


def _parse_datetime(date_str):
    if not date_str:
        return None
    return dt_util.parse_datetime(date_str)


def _schedule_shifts(data, user_id, schedule_id):
    """Yield the user's rendered shifts for a single schedule."""
    for on_call in data.get("on_calls", []):
        user = on_call.get("user") or {}
        if not user or user.get("id") != user_id:
            continue
        schedule = on_call.get("schedule") or {}
        if schedule.get("id") != schedule_id:
            continue
        yield schedule, on_call


def _user_schedules(data, user_id):
    """Map schedule_id to schedule_name for each schedule the user is on."""
    seen: dict[str, str | None] = {}
    for on_call in data.get("on_calls", []):
        user = on_call.get("user") or {}
        if not user or user.get("id") != user_id:
            continue
        schedule = on_call.get("schedule") or {}
        schedule_id = schedule.get("id")
        if not schedule_id or schedule_id in seen:
            continue
        seen[schedule_id] = schedule.get("summary")
    return seen


def _rotation_unique_id(user_id, schedule_id):
    return f"pd_oncall_{user_id}_{schedule_id}"


class PagerDutyCalendar(CalendarEntity):
    """The combined on-call calendar for a user."""

    def __init__(self, coordinator, user_id):
        self.coordinator = coordinator
        self.user_id = user_id
        self._attr_name = "PagerDuty On-Call Schedule"
        self._attr_unique_id = f"pd_oncall_calendar_{user_id}"
        self._attr_device_info = pagerduty_device_info(coordinator)
        self._events = []

    def _build_events(self):
        """Build one event per schedule and shift window."""
        events = []
        seen_shifts = set()
        for on_call in self.coordinator.data.get("on_calls", []):
            schedule = on_call.get("schedule") or {}
            schedule_id = schedule.get("id")
            user = on_call.get("user") or {}
            if not schedule_id or not user or user.get("id") != self.user_id:
                continue
            start = _parse_datetime(on_call.get("start"))
            end = _parse_datetime(on_call.get("end"))
            if start is None or end is None:
                continue
            shift = (schedule_id, start, end)
            if shift in seen_shifts:
                continue
            seen_shifts.add(shift)
            events.append(
                CalendarEvent(
                    summary=schedule.get("summary", "On-call"),
                    start=start,
                    end=end,
                    location=user.get("summary", ""),
                    description=f"Schedule ID: {schedule_id}",
                    uid=(
                        f"{schedule_id}-oncall-"
                        f"{start.isoformat()}-{end.isoformat()}"
                    ),
                )
            )
        return events

    async def async_get_events(self, hass, start_date, end_date):
        """Return events that overlap the requested range."""
        return [
            event
            for event in self._build_events()
            if event.start < end_date and event.end > start_date
        ]

    async def async_update(self):
        """Refresh the events used by the calendar state."""
        self._events = self._build_events()

    @property
    def event(self):
        """Return the current or next upcoming event."""
        now = dt_util.now()
        return min(
            (event for event in self._events if event.end > now),
            key=lambda event: event.start,
            default=None,
        )


class PagerDutyScheduleCalendar(CoordinatorEntity, CalendarEntity):
    """One calendar entity for a single on-call schedule."""

    _attr_entity_registry_enabled_default = False

    def __init__(self, coordinator, user_id, schedule_id, schedule_name):
        super().__init__(coordinator)
        self.user_id = user_id
        self.schedule_id = schedule_id
        self._attr_name = f"PagerDuty {schedule_name or schedule_id}"
        self._attr_unique_id = _rotation_unique_id(user_id, schedule_id)
        self._attr_device_info = pagerduty_device_info(coordinator)

    def _build_events(self):
        events: list[CalendarEvent] = []
        seen_shifts = set()
        for schedule, on_call in _schedule_shifts(
            self.coordinator.data, self.user_id, self.schedule_id
        ):
            start = _parse_datetime(on_call.get("start"))
            end = _parse_datetime(on_call.get("end"))
            if start is None or end is None:
                continue
            shift = (start, end)
            if shift in seen_shifts:
                continue
            seen_shifts.add(shift)
            user_summary = on_call["user"].get("summary", "")
            events.append(
                CalendarEvent(
                    summary=schedule.get("summary", "On-call"),
                    start=start,
                    end=end,
                    location=user_summary,
                    description=f"Schedule ID: {self.schedule_id}",
                    uid=(
                        f"{self.schedule_id}-oncall-"
                        f"{start.isoformat()}-{end.isoformat()}"
                    ),
                )
            )
        return events

    async def async_get_events(self, hass, start_date, end_date):
        return [
            e
            for e in self._build_events()
            if e.start < end_date and e.end > start_date
        ]

    @property
    def event(self):
        now = dt_util.now()
        events = self._build_events()
        active = [e for e in events if e.start <= now < e.end]
        if active:
            return sorted(active, key=lambda e: e.start)[0]
        upcoming = [e for e in events if e.end > now]
        if upcoming:
            return sorted(upcoming, key=lambda e: e.start)[0]
        return None

    @property
    def extra_state_attributes(self):
        return {"schedule_id": self.schedule_id}


def _registered_schedule_ids(hass, config_entry, user_id):
    """Return schedule IDs that already have a calendar entity registered.

    Without this, a rotation with no shift in the next 14 days would show up
    as unavailable after a restart, because the live data would not list it.
    """
    registry = er.async_get(hass)
    prefix = f"pd_oncall_{user_id}_"
    schedule_ids: set[str] = set()
    for entry in er.async_entries_for_config_entry(registry, config_entry.entry_id):
        if entry.domain != "calendar" or not entry.unique_id.startswith(prefix):
            continue
        schedule_ids.add(entry.unique_id[len(prefix):])
    return schedule_ids


async def async_setup_entry(hass, config_entry, async_add_entities):
    """Set up the combined calendar and discover per-schedule calendars."""
    coordinator = config_entry.runtime_data
    user_id = coordinator.data.get("user_id", "")
    async_add_entities([PagerDutyCalendar(coordinator, user_id)], True)
    known: set[str] = set()

    previously_known = _registered_schedule_ids(hass, config_entry, user_id)
    if previously_known:
        current_names = _user_schedules(coordinator.data, user_id)
        restored = [
            PagerDutyScheduleCalendar(
                coordinator,
                user_id,
                schedule_id,
                current_names.get(schedule_id),
            )
            for schedule_id in previously_known
        ]
        known.update(previously_known)
        async_add_entities(restored)

    def _discover_and_add():
        new_entities = []
        for schedule_id, schedule_name in _user_schedules(
            coordinator.data, user_id
        ).items():
            if schedule_id in known:
                continue
            known.add(schedule_id)
            new_entities.append(
                PagerDutyScheduleCalendar(
                    coordinator, user_id, schedule_id, schedule_name
                )
            )
        if new_entities:
            async_add_entities(new_entities)

    _discover_and_add()
    config_entry.async_on_unload(
        coordinator.async_add_listener(_discover_and_add)
    )
