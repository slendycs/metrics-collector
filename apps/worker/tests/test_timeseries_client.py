from unittest.mock import AsyncMock, MagicMock, patch

import allure
import httpx
import pytest

from worker.clients.timeseries import TimeSeriesDbClient


def _mock_http_client(response):
    """Собирает мок AsyncClient, поддерживающий async with и post."""
    client = MagicMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=False)
    client.post = AsyncMock(return_value=response)
    return client


def _default_line(bid) -> str:
    """Ожидаемая строка line protocol для метрик заявки по умолчанию."""
    timestamp = int(bid.stats.timestamp.timestamp() * 1_000_000_000)
    return (
        "server_metrics,source=agent-1,source_type=test "
        "cpu_load=12.5,ram_load=43.2,disk_read=1024i,disk_write=512i,"
        f"load_average_1=0.1,load_average_2=0.2,load_average_3=0.3 {timestamp}"
    )


class TestTimeSeriesDbClient:
    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("write при пустом db_url не выполняет HTTP-запрос [UNIT]")
    async def test_write_skips_http_when_url_empty(self, bid_factory):
        with allure.step("Создать клиент с пустым db_url"):
            db = TimeSeriesDbClient("")

        with allure.step("Вызвать write и проверить отсутствие HTTP"):
            with patch("worker.clients.timeseries.AsyncClient") as client_cls:
                await db.write(bid_factory(id=3))

        with allure.step("Проверить, что AsyncClient не создавался"):
            client_cls.assert_not_called()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("write отправляет line protocol в /api/v2/write [UNIT]")
    async def test_write_sends_line_protocol(self, bid_factory):
        with allure.step("Подготовить заявку и успешный ответ"):
            bid = bid_factory(id=8)
            response = MagicMock()
            client = _mock_http_client(response)

        with allure.step("Записать заявку в InfluxDB"):
            with patch(
                "worker.clients.timeseries.AsyncClient", return_value=client
            ) as client_cls:
                db = TimeSeriesDbClient("http://db.test")
                await db.write(bid)

        with allure.step("Проверить создание клиента с таймаутом 5 секунд"):
            client_cls.assert_called_once_with(timeout=5.0)

        with allure.step("Проверить endpoint, параметры, заголовки и тело"):
            client.post.assert_awaited_once_with(
                "http://db.test/api/v2/write",
                params={"org": "", "bucket": "metrics", "precision": "ns"},
                headers={"Content-Type": "text/plain; charset=utf-8"},
                content=_default_line(bid),
            )

        with allure.step("Проверить проверку кода ответа"):
            response.raise_for_status.assert_called_once_with()

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("write добавляет Authorization при заданном token [UNIT]")
    async def test_write_includes_authorization_header(self, bid_factory):
        with allure.step("Подготовить клиент с token"):
            response = MagicMock()
            client = _mock_http_client(response)

        with allure.step("Записать заявку"):
            with patch("worker.clients.timeseries.AsyncClient", return_value=client):
                db = TimeSeriesDbClient("http://db.test", token="secret")
                await db.write(bid_factory(id=1))

        with allure.step("Проверить заголовок авторизации"):
            headers = client.post.call_args.kwargs["headers"]
            assert headers["Authorization"] == "Token secret"

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("write передаёт org и bucket в параметрах запроса [UNIT]")
    async def test_write_passes_org_and_bucket(self, bid_factory):
        with allure.step("Подготовить клиент с org и bucket"):
            response = MagicMock()
            client = _mock_http_client(response)

        with allure.step("Записать заявку"):
            with patch("worker.clients.timeseries.AsyncClient", return_value=client):
                db = TimeSeriesDbClient(
                    "http://db.test", org="metrics-org", bucket="custom-bucket"
                )
                await db.write(bid_factory(id=1))

        with allure.step("Проверить параметры запроса"):
            params = client.post.call_args.kwargs["params"]
            assert params == {
                "org": "metrics-org",
                "bucket": "custom-bucket",
                "precision": "ns",
            }

    @pytest.mark.unit
    @pytest.mark.parametrize(
        ("raw", "escaped"),
        [
            pytest.param("plain", "plain", id="plain"),
            pytest.param("a,b", "a\\,b", id="comma"),
            pytest.param("a=b", "a\\=b", id="equals"),
            pytest.param("a b", "a\\ b", id="space"),
            pytest.param("a\\b", "a\\\\b", id="backslash"),
            pytest.param(
                "a,b c=d\\e", "a\\,b\\ c\\=d\\\\e", id="all-special"
            ),
        ],
    )
    @allure.title("Тег {raw} экранируется в {escaped} [UNIT]")
    def test_escape_tag(self, raw, escaped):
        with allure.step("Экранировать значение тега"):
            result = TimeSeriesDbClient._escape_tag(raw)

        with allure.step("Проверить экранированное значение"):
            assert result == escaped

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("write экранирует source_name в теге [UNIT]")
    async def test_write_escapes_source_name(self, bid_factory):
        with allure.step("Подготовить заявку с именем источника со спецсимволами"):
            response = MagicMock()
            client = _mock_http_client(response)
            bid = bid_factory(id=1, source_name="prod,1=a b")

        with allure.step("Записать заявку"):
            with patch("worker.clients.timeseries.AsyncClient", return_value=client):
                db = TimeSeriesDbClient("http://db.test")
                await db.write(bid)

        with allure.step("Проверить экранирование тега в теле"):
            content = client.post.call_args.kwargs["content"]
            assert "source=prod\\,1\\=a\\ b" in content

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("write пишет timestamp в наносекундах [UNIT]")
    async def test_write_uses_nanosecond_timestamp(self, bid_factory, metrics_factory):
        with allure.step("Подготовить заявку с известной меткой времени"):
            response = MagicMock()
            client = _mock_http_client(response)
            metrics = metrics_factory()
            bid = bid_factory(id=1, stats=metrics)

        with allure.step("Записать заявку"):
            with patch("worker.clients.timeseries.AsyncClient", return_value=client):
                db = TimeSeriesDbClient("http://db.test")
                await db.write(bid)

        with allure.step("Проверить timestamp в наносекундах"):
            content = client.post.call_args.kwargs["content"]
            expected_ns = int(metrics.timestamp.timestamp() * 1_000_000_000)
            assert content.endswith(f" {expected_ns}")

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("write пишет load_average переменной длины [UNIT]")
    async def test_write_variable_load_average(self, bid_factory, metrics_factory):
        with allure.step("Подготовить заявку с одной нагрузкой load_average"):
            response = MagicMock()
            client = _mock_http_client(response)
            bid = bid_factory(id=1, stats=metrics_factory(load_average=[1.5]))

        with allure.step("Записать заявку"):
            with patch("worker.clients.timeseries.AsyncClient", return_value=client):
                db = TimeSeriesDbClient("http://db.test")
                await db.write(bid)

        with allure.step("Проверить поле load_average_1 в теле"):
            content = client.post.call_args.kwargs["content"]
            assert "load_average_1=1.5" in content
            assert "load_average_2" not in content

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("write убирает завершающий слеш из db_url [UNIT]")
    async def test_write_strips_trailing_slash(self, bid_factory):
        with allure.step("Подготовить клиент с завершающим слешем"):
            response = MagicMock()
            client = _mock_http_client(response)

        with allure.step("Записать заявку"):
            with patch("worker.clients.timeseries.AsyncClient", return_value=client):
                db = TimeSeriesDbClient("http://db.test/")
                await db.write(bid_factory(id=1))

        with allure.step("Проверить URL без двойного слеша"):
            assert client.post.call_args.args[0] == "http://db.test/api/v2/write"

    @pytest.mark.unit
    @pytest.mark.asyncio
    @allure.title("write пробрасывает HTTPError от InfluxDB [UNIT]")
    async def test_write_propagates_http_error(self, bid_factory):
        with allure.step("Подготовить ответ, падающий raise_for_status"):
            response = MagicMock()
            response.raise_for_status.side_effect = httpx.HTTPStatusError(
                "500 Server Error",
                request=httpx.Request("POST", "http://db.test/api/v2/write"),
                response=httpx.Response(500),
            )
            client = _mock_http_client(response)

        with allure.step("Вызвать write и ожидать HTTPError"):
            with patch("worker.clients.timeseries.AsyncClient", return_value=client):
                db = TimeSeriesDbClient("http://db.test")
                with pytest.raises(httpx.HTTPError):
                    await db.write(bid_factory(id=1))
