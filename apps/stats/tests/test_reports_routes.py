import allure
import pytest

from models import ServerTypes
from stats.collector import StatsCollector
from stats.config import get_collector


class TestReportsRoutes:
    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("GET /summary пустого сборщика возвращает нулевую сводку [INTEGRATION]")
    async def test_summary_empty(self, app, client, collector: StatsCollector):
        with allure.step("Подменить сборщик статистики"):
            app.dependency_overrides[get_collector] = lambda: collector

        with allure.step("Запросить GET /summary через ASGI"):
            response = await client.get("/summary")

        with allure.step("Проверить пустую сводку"):
            assert response.status_code == 200
            body = response.json()
            assert body["generated"] == 0
            assert body["rejected"] == 0
            assert body["sources"] == []
            assert body["workers"] == []

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("GET /precision пустого сборщика возвращает n_required=None [INTEGRATION]")
    async def test_precision_empty(self, app, client, collector: StatsCollector):
        with allure.step("Подменить сборщик статистики"):
            app.dependency_overrides[get_collector] = lambda: collector

        with allure.step("Запросить GET /precision через ASGI"):
            response = await client.get("/precision")

        with allure.step("Проверить поля ответа"):
            assert response.status_code == 200
            body = response.json()
            assert body["n_current"] == 0
            assert body["p_current"] == pytest.approx(0.0)
            assert body["n_required"] is None
            assert body["confidence"] == pytest.approx(1.643)
            assert body["delta"] == pytest.approx(0.1)

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("GET /summary отражает накопленную статистику источников [INTEGRATION]")
    async def test_summary_reflects_records(
        self, app, client, collector: StatsCollector
    ):
        with allure.step("Подменить сборщик и заполнить статистику"):
            app.dependency_overrides[get_collector] = lambda: collector
            collector.record_intake(
                1, 1, "agent-1", ServerTypes.TEST, True, 0, at=0.0
            )
            collector.record_intake(
                2, 2, "agent-1", ServerTypes.TEST, False, None, at=1.0
            )

        with allure.step("Запросить GET /summary через ASGI"):
            response = await client.get("/summary")

        with allure.step("Проверить агрегаты источника"):
            assert response.status_code == 200
            body = response.json()
            assert body["generated"] == 2
            assert body["rejected"] == 1
            assert body["p_reject"] == pytest.approx(0.5)
            assert body["sources"][0]["name"] == "agent-1"

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("GET /precision считает n_required по текущему p [INTEGRATION]")
    async def test_precision_reflects_rejects(
        self, app, client, collector: StatsCollector
    ):
        with allure.step("Подменить сборщик и записать две заявки"):
            app.dependency_overrides[get_collector] = lambda: collector
            collector.record_intake(
                1, 1, "agent-1", ServerTypes.TEST, True, 0, at=0.0
            )
            collector.record_intake(
                2, 2, "agent-1", ServerTypes.TEST, False, None, at=1.0
            )

        with allure.step("Запросить GET /precision через ASGI"):
            response = await client.get("/precision")

        with allure.step("Проверить n_current, p_current и n_required"):
            assert response.status_code == 200
            body = response.json()
            assert body["n_current"] == 2
            assert body["p_current"] == pytest.approx(0.5)
            assert body["n_required"] == 270

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("POST /reset очищает накопленную статистику [INTEGRATION]")
    async def test_reset_clears_collector(
        self, app, client, collector: StatsCollector
    ):
        with allure.step("Подменить сборщик и записать заявку"):
            app.dependency_overrides[get_collector] = lambda: collector
            collector.record_intake(
                1, 1, "agent-1", ServerTypes.TEST, True, 0, at=0.0
            )

        with allure.step("Отправить POST /reset через ASGI"):
            response = await client.post("/reset")

        with allure.step("Проверить очищенный сборщик"):
            assert response.status_code == 200
            assert collector.generated == 0
            assert collector.timeline() == []
