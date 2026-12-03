from unittest.mock import patch

import allure
import pytest


class TestSimulationRoutes:
    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("POST /simulation/step без конфигурации отдаёт 409 [INTEGRATION]")
    async def test_step_without_config_returns_409(self, client):
        with allure.step("Отправить POST /simulation/step на свежем приложении"):
            response = await client.post("/simulation/step")

        with allure.step("Проверить код 409"):
            assert response.status_code == 409

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("POST /simulation/run без конфигурации отдаёт 409 [INTEGRATION]")
    async def test_run_without_config_returns_409(self, client):
        with allure.step("Отправить POST /simulation/run с пустым телом"):
            response = await client.post("/simulation/run", json={})

        with allure.step("Проверить код 409"):
            assert response.status_code == 409

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("GET /simulation/state без конфигурации сообщает configured=False [INTEGRATION]")
    async def test_state_without_config(self, client):
        with allure.step("Запросить GET /simulation/state"):
            response = await client.get("/simulation/state")

        with allure.step("Проверить пустое состояние"):
            assert response.status_code == 200
            body = response.json()
            assert body["configured"] is False
            assert body["buffer_capacity"] == 0
            assert body["workers"] == []

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("POST /simulation/configure настраивает модель и возвращает состояние [INTEGRATION]")
    async def test_configure_returns_state(self, client, simulation_config):
        with allure.step("Отправить POST /simulation/configure"):
            response = await client.post(
                "/simulation/configure",
                json=simulation_config.model_dump(mode="json"),
            )

        with allure.step("Проверить настроенное состояние"):
            assert response.status_code == 200
            body = response.json()
            assert body["configured"] is True
            assert body["buffer_capacity"] == 2
            assert [worker["worker_id"] for worker in body["workers"]] == [1]

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("POST /simulation/step после configure обрабатывает событие [INTEGRATION]")
    async def test_step_after_configure(self, client, simulation_config):
        with allure.step("Настроить модель"):
            await client.post(
                "/simulation/configure",
                json=simulation_config.model_dump(mode="json"),
            )

        with allure.step("Выполнить один шаг с фиксированной задержкой"):
            with patch(
                "stats.simulation.random.uniform", return_value=1.0
            ), patch(
                "stats.simulation.random.expovariate", return_value=5.0
            ):
                response = await client.post("/simulation/step")

        with allure.step("Проверить событие и рост счётчика"):
            assert response.status_code == 200
            body = response.json()
            assert body["event"] is not None
            assert body["state"]["generated"] == 1

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("POST /simulation/run выполняет прогон до max_bids [INTEGRATION]")
    async def test_run_after_configure(self, client, simulation_config):
        with allure.step("Настроить модель"):
            await client.post(
                "/simulation/configure",
                json=simulation_config.model_dump(mode="json"),
            )

        with allure.step("Запустить прогон до 4 заявок"):
            with patch(
                "stats.simulation.random.uniform", return_value=1.0
            ), patch(
                "stats.simulation.random.expovariate", return_value=0.5
            ):
                response = await client.post(
                    "/simulation/run", json={"max_bids": 4}
                )

        with allure.step("Проверить сводку прогона"):
            assert response.status_code == 200
            body = response.json()
            assert body["summary"]["generated"] == 4
            assert body["iterations"] == []

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("POST /simulation/run с until_precision возвращает итерации [INTEGRATION]")
    async def test_run_until_precision(self, client):
        with allure.step("Настроить узкий буфер, дающий отказы"):
            config = {
                "sources": [
                    {
                        "name": "src",
                        "source_type": "test",
                        "interval_min": 1.0,
                        "interval_max": 2.0,
                    }
                ],
                "workers": [
                    {"worker_id": 1, "priority": 1, "mean_service_time": 10.0}
                ],
                "buffer_capacity": 1,
            }
            await client.post("/simulation/configure", json=config)

        with allure.step("Запустить подбор точности"):
            with patch(
                "stats.simulation.random.uniform", return_value=1.0
            ), patch(
                "stats.simulation.random.expovariate", return_value=10.0
            ):
                response = await client.post(
                    "/simulation/run",
                    json={"until_precision": True, "max_iterations": 5},
                )

        with allure.step("Проверить непустой список итераций"):
            assert response.status_code == 200
            body = response.json()
            assert body["iterations"]
            assert body["iterations"][0]["n"] == 100
            assert body["iterations"][0]["p"] > 0

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("POST /simulation/reset пересоздаёт модель [INTEGRATION]")
    async def test_reset_rebuilds_state(self, client, simulation_config):
        with allure.step("Настроить модель и выполнить шаг"):
            await client.post(
                "/simulation/configure",
                json=simulation_config.model_dump(mode="json"),
            )
            with patch(
                "stats.simulation.random.uniform", return_value=1.0
            ), patch(
                "stats.simulation.random.expovariate", return_value=5.0
            ):
                await client.post("/simulation/step")

        with allure.step("Отправить POST /simulation/reset"):
            response = await client.post("/simulation/reset")

        with allure.step("Проверить сброшенное состояние"):
            assert response.status_code == 200
            state = (await client.get("/simulation/state")).json()
            assert state["generated"] == 0
            assert state["buffer"] == []

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("POST /simulation/steps без конфигурации отдаёт 409 [INTEGRATION]")
    async def test_steps_without_config_returns_409(self, client):
        with allure.step("Отправить POST /simulation/steps на свежем приложении"):
            response = await client.post(
                "/simulation/steps", json={"count": 1}
            )

        with allure.step("Проверить код 409"):
            assert response.status_code == 409

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("POST /simulation/steps выполняет один шаг и возвращает состояние [INTEGRATION]")
    async def test_steps_single_step(self, client, simulation_config):
        with allure.step("Настроить модель"):
            await client.post(
                "/simulation/configure",
                json=simulation_config.model_dump(mode="json"),
            )

        with allure.step("Выполнить один шаг под фиксированными задержками"):
            with patch(
                "stats.simulation.random.uniform", return_value=1.0
            ), patch(
                "stats.simulation.random.expovariate", return_value=5.0
            ):
                response = await client.post(
                    "/simulation/steps", json={"count": 1}
                )

        with allure.step("Проверить события и состояние"):
            assert response.status_code == 200
            body = response.json()
            assert len(body["events"]) >= 1
            assert body["state"]["generated"] == 1
            assert body["state"]["last_event"] is not None

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("POST /simulation/steps выполняет несколько шагов за запрос [INTEGRATION]")
    async def test_steps_multiple_steps(self, client, simulation_config):
        with allure.step("Настроить модель"):
            await client.post(
                "/simulation/configure",
                json=simulation_config.model_dump(mode="json"),
            )

        with allure.step("Выполнить пять шагов с медленным обслуживанием"):
            with patch(
                "stats.simulation.random.uniform", return_value=1.0
            ), patch(
                "stats.simulation.random.expovariate", return_value=100.0
            ):
                response = await client.post(
                    "/simulation/steps", json={"count": 5}
                )

        with allure.step("Проверить, что события покрывают все шаги"):
            assert response.status_code == 200
            body = response.json()
            assert len(body["events"]) >= 5
            assert body["state"]["generated"] == 5
            assert body["state"]["buffer_slots"]

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("POST /simulation/steps прекращает шаги после завершения модели [INTEGRATION]")
    async def test_steps_stops_when_finished(self, client, simulation_config):
        with allure.step("Настроить модель и завершить прогон"):
            await client.post(
                "/simulation/configure",
                json=simulation_config.model_dump(mode="json"),
            )
            with patch(
                "stats.simulation.random.uniform", return_value=1.0
            ), patch(
                "stats.simulation.random.expovariate", return_value=0.5
            ):
                await client.post("/simulation/run", json={"max_bids": 2})

        with allure.step("Запросить заведомо больше шагов, чем осталось"):
            response = await client.post(
                "/simulation/steps", json={"count": 100}
            )

        with allure.step("Проверить отсутствие новых событий и finished"):
            assert response.status_code == 200
            body = response.json()
            assert body["events"] == []
            assert body["state"]["finished"] is True

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("POST /simulation/steps отклоняет count={count} вне 1..100000 [INTEGRATION]")
    @pytest.mark.parametrize(
        "count",
        [
            pytest.param(0, id="zero"),
            pytest.param(-1, id="negative"),
            pytest.param(100001, id="too-big"),
        ],
    )
    async def test_steps_rejects_invalid_count(self, client, count):
        with allure.step(f"Отправить POST /simulation/steps с count={count}"):
            response = await client.post(
                "/simulation/steps", json={"count": count}
            )

        with allure.step("Проверить код 422"):
            assert response.status_code == 422
