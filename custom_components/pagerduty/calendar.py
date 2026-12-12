"""On-call calendar for the PagerDuty integration."""

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.util import dt as dt_util
from .entity import pagerduty_device_info


class PagerDutyCalendarData:
    """Class to handle the fetching and processing of PagerDuty events."""

    def __init__(self, coordinator, user_id):
        """Initialize the data object."""
        self.coordinator = coordinator
        self.user_id = user_id
        self.events = []

    async def fetch_all_events(self):
        """Build events from the rendered on-call shifts."""
        self.events.clear()
        seen_shifts = set()
        for on_call in self.coordinator.data.get("on_calls", []):
            schedule = on_call.get("schedule") or {}
            schedule_id = schedule.get("id")
            user = on_call.get("user") or {}
            if not schedule_id or not user or user.get("id") != self.user_id:
                continue

            start = self._parse_datetime(on_call.get("start"))
            end = self._parse_datetime(on_call.get("end"))
            if start is None or end is None:
                continue
            # A schedule can appear at multiple escalation levels or policies.
            shift = (schedule_id, start, end)
            if shift in seen_shifts:
                continue
            seen_shifts.add(shift)
            self.events.append(
                CalendarEvent(
                    summary=schedule.get("summary", "On-call"),
                    start=start,
                    end=end,
                    location=user.get("summary", ""),
                    description=f"Schedule ID: {schedule_id}",
                    uid=f"{schedule_id}-oncall-{start.isoformat()}-{end.isoformat()}",
                )
            )
        return self.events

    @staticmethod
    def _parse_datetime(date_str):
        """Parse datetime string to a datetime object."""
        if not date_str:
            return None
        return dt_util.parse_datetime(date_str)


async def async_setup_entry(hass, config_entry, async_add_entities):
    """Set up the calendar entry."""
    coordinator = config_entry.runtime_data
    user_id = coordinator.data.get("user_id", "")
    async_add_entities([PagerDutyCalendar(coordinator, user_id)], True)


class PagerDutyCalendar(CalendarEntity):
    """Representation of a PagerDuty calendar."""

    def __init__(self, coordinator, user_id):
        """Initialize the PagerDuty calendar."""
        self.coordinator = coordinator
        self.user_id = user_id
        self._attr_name = "PagerDuty On-Call Schedule"
        self._attr_unique_id = f"pd_oncall_calendar_{self.user_id}"
        self.calendar_data = PagerDutyCalendarData(
            self.coordinator, self.user_id
        )
        self._events = []
        self._attr_device_info = pagerduty_device_info(coordinator)

    async def async_get_events(self, hass, start_date, end_date):
        """Return events between start_date and end_date."""
        all_events = await self.calendar_data.fetch_all_events()
        return [
            event
            for event in all_events
            if event.start <= end_date and event.end >= start_date
        ]

    async def async_update(self):
        """Fetch new events and update."""
        await self.calendar_data.fetch_all_events()
        self._events = self.calendar_data.events

    @property
    def event(self):
        """Return the next upcoming event."""
        now = dt_util.now()
        upcoming_events = [e for e in self._events if e.end > now]
        if upcoming_events:
            return sorted(upcoming_events, key=lambda e: e.start)[0]
        return None
