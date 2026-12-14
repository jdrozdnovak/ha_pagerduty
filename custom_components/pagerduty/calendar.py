"""On-call calendars for the PagerDuty integration.

The combined calendar shows all on-call shifts for the user.
One calendar entity is created per on-call rotation the user participates in,
where a rotation is identified by the tuple (schedule_id, policy_id, level).
Overlapping rotations therefore show up as independent entities with their
own on/off state, so automations can react to, say, "I just became on-call
for Production P0 L2" without string-matching attributes.
"""

from dataclasses import dataclass

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .entity import pagerduty_device_info


@dataclass(frozen=True)
class Rotation:
    """Identifies one on-call rotation for a user."""

    schedule_id: str
    policy_id: str
    level: int

    @property
    def unique_id_suffix(self) -> str:
        return f"{self.schedule_id}_{self.policy_id}_l{self.level}"


def _format_summary(schedule_name, policy_name, level):
    """Compose a human-readable event summary."""
    parts = [schedule_name or "On-call"]
    if policy_name:
        label = policy_name
        if level is not None:
            label = f"{label} L{level}"
        parts.append(label)
    elif level is not None:
        parts.append(f"L{level}")
    return " · ".join(parts)


def _format_description(schedule_id, user_summary, policy, level):
    """Compose the event description with structured on-call context."""
    lines = []
    if user_summary:
        lines.append(f"On-call: {user_summary}")
    if policy:
        lines.append(
            f"Escalation policy: {policy.get('summary', '?')} ({policy.get('id', '?')})"
        )
    if level is not None:
        lines.append(f"Escalation level: {level}")
    if schedule_id:
        lines.append(f"Schedule ID: {schedule_id}")
    return "\n".join(lines)


def _parse_datetime(date_str):
    if not date_str:
        return None
    return dt_util.parse_datetime(date_str)


def _rotation_shifts(data, user_id):
    """Yield the user's rendered shifts with their rotation identity."""
    for on_call in data.get("on_calls", []):
        user = on_call.get("user") or {}
        if not user or user.get("id") != user_id:
            continue
        schedule = on_call.get("schedule") or {}
        policy = on_call.get("escalation_policy") or {}
        level = on_call.get("escalation_level")
        if not schedule.get("id") or not policy.get("id") or level is None:
            # Without a stable identity the rotation can't own an entity.
            continue
        yield (
            Rotation(schedule["id"], policy["id"], int(level)),
            policy,
            schedule,
            on_call,
        )


def _build_events_for_rotation(data, user_id, rotation):
    """Produce CalendarEvents belonging to a single rotation."""
    schedule_id = rotation.schedule_id
    level = rotation.level
    events: list[CalendarEvent] = []
    seen_shifts = set()

    for shift_rotation, policy, schedule, on_call in _rotation_shifts(data, user_id):
        if shift_rotation != rotation:
            continue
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
                summary=_format_summary(
                    schedule.get("summary"), policy.get("summary"), level
                ),
                start=start,
                end=end,
                location=user_summary,
                description=_format_description(
                    schedule_id, user_summary, policy, level
                ),
                uid=(
                    f"{rotation.unique_id_suffix}-oncall-"
                    f"{start.isoformat()}-{end.isoformat()}"
                ),
            )
        )
    return events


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


class PagerDutyRotationCalendar(CoordinatorEntity, CalendarEntity):
    """One calendar entity for a single on-call rotation."""

    def __init__(self, coordinator, user_id, rotation, schedule_name, policy_name):
        super().__init__(coordinator)
        self.user_id = user_id
        self.rotation = rotation
        name_parts = [schedule_name or rotation.schedule_id]
        if policy_name:
            name_parts.append(policy_name)
        name_parts.append(f"L{rotation.level}")
        self._attr_name = f"PagerDuty {' '.join(name_parts)}"
        self._attr_unique_id = (
            f"pd_oncall_{user_id}_{rotation.unique_id_suffix}"
        )
        self._attr_device_info = pagerduty_device_info(coordinator)

    def _events(self):
        return _build_events_for_rotation(
            self.coordinator.data, self.user_id, self.rotation
        )

    async def async_get_events(self, hass, start_date, end_date):
        return [
            e
            for e in self._events()
            if e.start < end_date and e.end > start_date
        ]

    @property
    def event(self):
        now = dt_util.now()
        events = self._events()
        active = [e for e in events if e.start <= now < e.end]
        if active:
            return sorted(active, key=lambda e: e.start)[0]
        upcoming = [e for e in events if e.end > now]
        if upcoming:
            return sorted(upcoming, key=lambda e: e.start)[0]
        return None

    @property
    def extra_state_attributes(self):
        return {
            "schedule_id": self.rotation.schedule_id,
            "escalation_policy_id": self.rotation.policy_id,
            "escalation_level": self.rotation.level,
        }


async def async_setup_entry(hass, config_entry, async_add_entities):
    """Set up the combined calendar and discover rotation calendars."""
    coordinator = config_entry.runtime_data
    user_id = coordinator.data.get("user_id", "")
    async_add_entities([PagerDutyCalendar(coordinator, user_id)], True)
    known: set[Rotation] = set()

    def _discover_and_add():
        new_entities = []
        for rotation, policy, schedule, _ in _rotation_shifts(
            coordinator.data, user_id
        ):
            if rotation in known:
                continue
            known.add(rotation)
            new_entities.append(
                PagerDutyRotationCalendar(
                    coordinator,
                    user_id,
                    rotation,
                    schedule.get("summary"),
                    policy.get("summary"),
                )
            )
        if new_entities:
            async_add_entities(new_entities)

    _discover_and_add()
    config_entry.async_on_unload(
        coordinator.async_add_listener(_discover_and_add)
    )
