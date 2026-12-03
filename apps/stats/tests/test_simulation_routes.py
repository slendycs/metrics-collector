from unittest.mock import patch

import allure
import pytest


def _search_payload(**overrides) -> dict:
    """Тело запроса автоподбора с одной быстрой комбинацией."""
    payload = {
        "sources": [
            {
                "name": "src",
                "source_type": "test",
                "interval_min": 1.0,
                "interval_max": 2.0,
            }
        ],
        "buffer_capacities": [5],
        "worker_counts": [1],
        "mean_service_times": [1.5],
        "max_bids": 100,
    }
    payload.update(overrides)
    return payload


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

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("POST /simulation/search подбирает конфигурацию без configure [INTEGRATION]")
    async def test_search_without_configure(self, client):
        with allure.step("Отправить POST /simulation/search на свежем приложении"):
            response = await client.post(
                "/simulation/search", json=_search_payload()
            )

        with allure.step("Проверить код и структуру ответа"):
            assert response.status_code == 200
            body = response.json()
            assert body["evaluated"] == 1
            assert len(body["candidates"]) == 1
            candidate = body["candidates"][0]
            assert candidate["worker_count"] == 1
            assert candidate["buffer_capacity"] == 5
            assert candidate["mean_service_time"] == pytest.approx(1.5)
            assert "best" in body

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("POST /simulation/search отклоняет пустой список sources [INTEGRATION]")
    async def test_search_rejects_empty_sources(self, client):
        with allure.step("Отправить запрос без источников"):
            response = await client.post(
                "/simulation/search", json=_search_payload(sources=[])
            )

        with allure.step("Проверить код 422"):
            assert response.status_code == 422

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("POST /simulation/search отклоняет перевёрнутый интервал источника [INTEGRATION]")
    async def test_search_rejects_inverted_source_interval(self, client):
        with allure.step("Отправить источник с interval_min > interval_max"):
            sources = [
                {
                    "name": "src",
                    "source_type": "test",
                    "interval_min": 3.0,
                    "interval_max": 1.0,
                }
            ]
            response = await client.post(
                "/simulation/search", json=_search_payload(sources=sources)
            )

        with allure.step("Проверить код 422"):
            assert response.status_code == 422

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title("POST /simulation/search отклоняет max_bids<100 [INTEGRATION]")
    async def test_search_rejects_small_max_bids(self, client):
        with allure.step("Отправить запрос с max_bids=99"):
            response = await client.post(
                "/simulation/search", json=_search_payload(max_bids=99)
            )

        with allure.step("Проверить код 422"):
            assert response.status_code == 422

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title(
        "lifespan создаёт независимые сборщики реального прогона и модели [INTEGRATION]"
    )
    async def test_lifespan_separates_collectors(self, app):
        with allure.step("Сравнить сборщики из состояния приложения"):
            assert app.state.collector is not app.state.simulation.collector

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title(
        "Календари и сводки реального прогона и модели не пересекаются [INTEGRATION]"
    )
    async def test_real_and_simulation_reports_isolated(
        self, client, intake_payload, simulation_config
    ):
        with allure.step("Записать реальное событие постановки"):
            response = await client.post("/intake/take", json=intake_payload)
            assert response.status_code == 200

        with allure.step("Настроить модель и выполнить два шага"):
            await client.post(
                "/simulation/configure",
                json=simulation_config.model_dump(mode="json"),
            )
            with patch(
                "stats.simulation.random.uniform", return_value=1.0
            ), patch(
                "stats.simulation.random.expovariate", return_value=100.0
            ):
                await client.post("/simulation/steps", json={"count": 2})

        with allure.step("Проверить календарь реального прогона"):
            real_timeline = (await client.get("/timeline")).json()
            assert real_timeline
            assert {event["source_name"] for event in real_timeline} == {
                "agent-1"
            }

        with allure.step("Проверить календарь модели"):
            sim_timeline = (await client.get("/simulation/timeline")).json()
            assert sim_timeline
            assert {event["source_name"] for event in sim_timeline} == {"src"}

        with allure.step("Проверить независимость сводок"):
            real_summary = (await client.get("/summary")).json()
            sim_summary = (await client.get("/simulation/summary")).json()
            assert real_summary["generated"] == 1
            assert [source["name"] for source in real_summary["sources"]] == [
                "agent-1"
            ]
            assert sim_summary["generated"] == 2
            assert [source["name"] for source in sim_summary["sources"]] == [
                "src"
            ]

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title(
        "POST /simulation/run возвращает сводку модели, а не реального прогона [INTEGRATION]"
    )
    async def test_run_returns_model_summary_not_real(
        self, client, simulation_config
    ):
        with allure.step("Настроить модель без реальных событий"):
            await client.post(
                "/simulation/configure",
                json=simulation_config.model_dump(mode="json"),
            )

        with allure.step("Запустить прогон модели до 4 заявок"):
            with patch(
                "stats.simulation.random.uniform", return_value=1.0
            ), patch(
                "stats.simulation.random.expovariate", return_value=0.5
            ):
                response = await client.post(
                    "/simulation/run", json={"max_bids": 4}
                )

        with allure.step("Проверить сводку модели в ответе"):
            assert response.status_code == 200
            summary = response.json()["summary"]
            assert summary["generated"] == 4
            assert [source["name"] for source in summary["sources"]] == ["src"]

        with allure.step("Проверить пустой реальный прогон и непустую модель"):
            real_summary = (await client.get("/summary")).json()
            sim_summary = (await client.get("/simulation/summary")).json()
            assert real_summary["generated"] == 0
            assert sim_summary["generated"] == 4

    @pytest.mark.integration
    @pytest.mark.asyncio
    @allure.title(
        "GET /simulation/precision считает точность по модели, а не по реалу [INTEGRATION]"
    )
    async def test_simulation_precision_reflects_model(self, client):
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
                    {"worker_id": 1, "priority": 1, "mean_service_time": 100.0}
                ],
                "buffer_capacity": 1,
            }
            await client.post("/simulation/configure", json=config)

        with allure.step("Запустить прогон модели до 5 заявок"):
            with patch(
                "stats.simulation.random.uniform", return_value=1.0
            ), patch(
                "stats.simulation.random.expovariate", return_value=100.0
            ):
                await client.post("/simulation/run", json={"max_bids": 5})

        with allure.step("Проверить точность модели"):
            response = await client.get("/simulation/precision")
            assert response.status_code == 200
            body = response.json()
            assert body["n_current"] == 5
            assert body["p_current"] > 0.0

        with allure.step("Проверить, что реальная точность осталась пустой"):
            real = (await client.get("/precision")).json()
            assert real["n_current"] == 0
