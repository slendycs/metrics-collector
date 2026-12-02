import allure
import pytest
from pydantic import ValidationError

from models import LogLevel
from worker.config.config import Settings


def _make_settings(**overrides) -> Settings:
    values = {
        "worker_id": 1,
        "priority": 1,
        "mean_service_time": 1.0,
        "anomaly_prob": 0.0,
        "dispatcher_url": "http://dispatcher.test",
        "worker_url": "http://worker.test",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)  # type: ignore


class TestWorkerConfig:
    @pytest.mark.unit
    @allure.title("Значения БД, PagerDuty, логгера и uvicorn по умолчанию [UNIT]")
    def test_defaults(self):
        with allure.step("Создать настройки с обязательными полями"):
            settings = _make_settings()

        with allure.step("Проверить пустые внешние адреса"):
            assert settings.db_url == ""
            assert settings.pagerduty_url == ""

        with allure.step("Проверить уровень логирования и параметры uvicorn"):
            assert settings.log_level is LogLevel.INFO
            assert settings.uvicorn_host == "0.0.0.0"
            assert settings.uvicorn_port == 8002

    @pytest.mark.unit
    @allure.title("Настройки принимают корректные обязательные значения [UNIT]")
    def test_accepts_valid_values(self):
        with allure.step("Создать настройки с нестандартными значениями"):
            settings = _make_settings(
                worker_id=5,
                priority=3,
                mean_service_time=2.5,
                anomaly_prob=0.5,
                dispatcher_url="http://dispatcher.env.test",
                worker_url="http://worker.env.test",
                db_url="http://db.test",
                pagerduty_url="http://pager.test",
                log_level="DEBUG",
            )

        with allure.step("Проверить сохранённые значения"):
            assert settings.worker_id == 5
            assert settings.priority == 3
            assert settings.mean_service_time == 2.5
            assert settings.anomaly_prob == 0.5
            assert settings.dispatcher_url == "http://dispatcher.env.test"
            assert settings.worker_url == "http://worker.env.test"
            assert settings.db_url == "http://db.test"
            assert settings.pagerduty_url == "http://pager.test"
            assert settings.log_level is LogLevel.DEBUG

    @pytest.mark.unit
    @allure.title("Настройки принимают граничные worker_id и priority {value} [UNIT]")
    @pytest.mark.parametrize(
        "value",
        [
            pytest.param(1, id="min"),
            pytest.param(100, id="large"),
        ],
    )
    def test_accepts_positive_ids_and_priority(self, value):
        with allure.step(f"Создать настройки с worker_id={value} и priority={value}"):
            settings = _make_settings(worker_id=value, priority=value)

        with allure.step("Проверить сохранённые значения"):
            assert settings.worker_id == value
            assert settings.priority == value

    @pytest.mark.unit
    @allure.title("Настройки принимают граничные anomaly_prob {value} [UNIT]")
    @pytest.mark.parametrize(
        "value",
        [
            pytest.param(0.0, id="min"),
            pytest.param(1.0, id="max"),
        ],
    )
    def test_accepts_boundary_anomaly_prob(self, value):
        with allure.step(f"Создать настройки с anomaly_prob={value}"):
            settings = _make_settings(anomaly_prob=value)

        with allure.step("Проверить сохранённое значение"):
            assert settings.anomaly_prob == value

    @pytest.mark.unit
    @allure.title("Настройки отклоняют worker_id={value} [UNIT]")
    @pytest.mark.parametrize(
        "value",
        [
            pytest.param(0, id="zero"),
            pytest.param(-1, id="negative"),
        ],
    )
    def test_rejects_non_positive_worker_id(self, value):
        with allure.step(f"Попытаться создать настройки с worker_id={value}"):
            with pytest.raises(ValidationError):
                _make_settings(worker_id=value)

    @pytest.mark.unit
    @allure.title("Настройки отклоняют priority={value} [UNIT]")
    @pytest.mark.parametrize(
        "value",
        [
            pytest.param(0, id="zero"),
            pytest.param(-1, id="negative"),
        ],
    )
    def test_rejects_non_positive_priority(self, value):
        with allure.step(f"Попытаться создать настройки с priority={value}"):
            with pytest.raises(ValidationError):
                _make_settings(priority=value)

    @pytest.mark.unit
    @allure.title("Настройки отклоняют mean_service_time={value} [UNIT]")
    @pytest.mark.parametrize(
        "value",
        [
            pytest.param(0, id="zero"),
            pytest.param(-1.0, id="negative"),
        ],
    )
    def test_rejects_non_positive_mean_service_time(self, value):
        with allure.step(f"Попытаться создать настройки с mean_service_time={value}"):
            with pytest.raises(ValidationError):
                _make_settings(mean_service_time=value)

    @pytest.mark.unit
    @allure.title("Настройки отклоняют anomaly_prob={value} [UNIT]")
    @pytest.mark.parametrize(
        "value",
        [
            pytest.param(-0.1, id="below-zero"),
            pytest.param(1.1, id="above-one"),
        ],
    )
    def test_rejects_out_of_range_anomaly_prob(self, value):
        with allure.step(f"Попытаться создать настройки с anomaly_prob={value}"):
            with pytest.raises(ValidationError):
                _make_settings(anomaly_prob=value)

    @pytest.mark.unit
    @allure.title("Настройки принимают граничный порт uvicorn {port} [UNIT]")
    @pytest.mark.parametrize(
        "port",
        [
            pytest.param(1, id="min"),
            pytest.param(65535, id="max"),
        ],
    )
    def test_accepts_boundary_uvicorn_port(self, port):
        with allure.step(f"Создать настройки с портом {port}"):
            settings = _make_settings(uvicorn_port=port)

        with allure.step("Проверить сохранённый порт"):
            assert settings.uvicorn_port == port

    @pytest.mark.unit
    @allure.title("Настройки отклоняют недопустимый порт uvicorn {port} [UNIT]")
    @pytest.mark.parametrize(
        "port",
        [
            pytest.param(0, id="zero"),
            pytest.param(65536, id="too-large"),
        ],
    )
    def test_rejects_invalid_uvicorn_port(self, port):
        with allure.step(f"Попытаться создать настройки с портом {port}"):
            with pytest.raises(ValidationError):
                _make_settings(uvicorn_port=port)

    @pytest.mark.unit
    @allure.title("Настройки требуют обязательные поля [UNIT]")
    @pytest.mark.parametrize(
        "field",
        [
            pytest.param("worker_id", id="worker-id"),
            pytest.param("priority", id="priority"),
            pytest.param("mean_service_time", id="mean-service-time"),
            pytest.param("anomaly_prob", id="anomaly-prob"),
            pytest.param("dispatcher_url", id="dispatcher-url"),
            pytest.param("worker_url", id="worker-url"),
        ],
    )
    def test_requires_mandatory_fields(self, monkeypatch, field):
        with allure.step("Убрать одноимённую переменную окружения"):
            monkeypatch.delenv(field.upper(), raising=False)

        with allure.step(f"Создать настройки без поля {field}"):
            values = {
                "worker_id": 1,
                "priority": 1,
                "mean_service_time": 1.0,
                "anomaly_prob": 0.0,
                "dispatcher_url": "http://dispatcher.test",
                "worker_url": "http://worker.test",
            }
            values.pop(field)
            with pytest.raises(ValidationError):
                Settings(_env_file=None, **values)  # type: ignore

    @pytest.mark.unit
    @allure.title("Настройки читаются из переменных окружения [UNIT]")
    def test_reads_values_from_environment(self, monkeypatch):
        with allure.step("Задать значения через переменные окружения"):
            monkeypatch.setenv("WORKER_ID", "7")
            monkeypatch.setenv("PRIORITY", "2")
            monkeypatch.setenv("MEAN_SERVICE_TIME", "3.5")
            monkeypatch.setenv("ANOMALY_PROB", "0.25")
            monkeypatch.setenv("DISPATCHER_URL", "http://dispatcher.env.test")
            monkeypatch.setenv("WORKER_URL", "http://worker.env.test")
            monkeypatch.setenv("DB_URL", "http://db.env.test")
            monkeypatch.setenv("PAGERDUTY_URL", "http://pager.env.test")
            monkeypatch.setenv("LOG_LEVEL", "WARNING")

        with allure.step("Создать настройки без .env файла"):
            settings = Settings(_env_file=None)  # type: ignore

        with allure.step("Проверить значения из окружения"):
            assert settings.worker_id == 7
            assert settings.priority == 2
            assert settings.mean_service_time == 3.5
            assert settings.anomaly_prob == 0.25
            assert settings.dispatcher_url == "http://dispatcher.env.test"
            assert settings.worker_url == "http://worker.env.test"
            assert settings.db_url == "http://db.env.test"
            assert settings.pagerduty_url == "http://pager.env.test"
            assert settings.log_level is LogLevel.WARNING

    @pytest.mark.integration
    @allure.title("Настройки читаются из реального .env файла [INTEGRATION]")
    def test_reads_settings_from_real_env_file(self, monkeypatch, tmp_path):
        with allure.step("Очистить одноимённые переменные окружения"):
            for name in (
                "WORKER_ID",
                "PRIORITY",
                "MEAN_SERVICE_TIME",
                "ANOMALY_PROB",
                "DISPATCHER_URL",
                "WORKER_URL",
                "DB_URL",
                "PAGERDUTY_URL",
                "LOG_LEVEL",
            ):
                monkeypatch.delenv(name, raising=False)

        with allure.step("Записать временный .env файл"):
            env_file = tmp_path / ".env"
            env_file.write_text(
                "WORKER_ID=4\n"
                "PRIORITY=2\n"
                "MEAN_SERVICE_TIME=2\n"
                "ANOMALY_PROB=0.1\n"
                "DISPATCHER_URL=http://dispatcher.file.test\n"
                "WORKER_URL=http://worker.file.test\n"
                "DB_URL=http://db.file.test\n"
                "PAGERDUTY_URL=http://pager.file.test\n"
                "LOG_LEVEL=ERROR\n",
                encoding="utf-8",
            )

        with allure.step("Прочитать настройки из .env файла"):
            settings = Settings(_env_file=env_file)  # type: ignore

        with allure.step("Проверить значения из файла"):
            assert settings.worker_id == 4
            assert settings.priority == 2
            assert settings.mean_service_time == 2.0
            assert settings.anomaly_prob == 0.1
            assert settings.dispatcher_url == "http://dispatcher.file.test"
            assert settings.worker_url == "http://worker.file.test"
            assert settings.db_url == "http://db.file.test"
            assert settings.pagerduty_url == "http://pager.file.test"
            assert settings.log_level is LogLevel.ERROR
