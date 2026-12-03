from .models import TimelineEvent


class EventLog:
    """Календарь событий системы (ОД1/ОД3)"""

    def __init__(self) -> None:
        self._events: list[TimelineEvent] = []

    def append(self, event: TimelineEvent) -> None:
        self._events.append(event)

    def all(self) -> list[TimelineEvent]:
        return list(self._events)

    def clear(self) -> None:
        self._events.clear()

    def __len__(self) -> int:
        return len(self._events)
