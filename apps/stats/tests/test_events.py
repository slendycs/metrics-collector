import allure
import pytest

from models import ServerTypes
from stats.events import EventLog
from stats.models import EventKind, TimelineEvent


def _make_event(bid_id: int) -> TimelineEvent:
    """Собирает простое событие календаря для проверок EventLog."""
    return TimelineEvent(
        at=float(bid_id),
        kind=EventKind.STORED,
        source_name="agent-1",
        source_type=ServerTypes.TEST,
        bid_id=bid_id,
    )


class TestEventLog:
    @pytest.mark.unit
    @allure.title("append добавляет события, а len отражает их число [UNIT]")
    def test_append_and_length(self):
        with allure.step("Добавить два события"):
            log = EventLog()
            log.append(_make_event(1))
            log.append(_make_event(2))

        with allure.step("Проверить длину и порядок событий"):
            assert len(log) == 2
            assert [event.bid_id for event in log.all()] == [1, 2]

    @pytest.mark.unit
    @allure.title("all возвращает копию списка событий [UNIT]")
    def test_all_returns_copy(self):
        with allure.step("Добавить событие и получить список"):
            log = EventLog()
            log.append(_make_event(1))
            snapshot = log.all()

        with allure.step("Изменить полученный список"):
            snapshot.clear()

        with allure.step("Проверить, что внутренний журнал не изменился"):
            assert len(log) == 1
            assert len(log.all()) == 1

    @pytest.mark.unit
    @allure.title("clear очищает журнал событий [UNIT]")
    def test_clear_empties_log(self):
        with allure.step("Добавить события и вызвать clear"):
            log = EventLog()
            log.append(_make_event(1))
            log.clear()

        with allure.step("Проверить пустой журнал"):
            assert len(log) == 0
            assert log.all() == []
