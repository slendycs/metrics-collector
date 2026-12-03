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
