import allure
import pytest
from pydantic import ValidationError

from models import LogLevel
from worker.config.config import Settings
from worker.enums import AnomalyMode, ServiceMode


def _make_settings(**overrides) -> Settings:
    values = {
        "worker_id": 1,
        "priority": 1,
        "mean_service_time": 1.0,
        "dispatcher_url": "http://dispatcher.test",
        "worker_url": "http://worker.test",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)  # type: ignore


class TestWorkerConfig:
    @pytest.mark.unit
    @allure.title("Значения по умолчанию для режимов и аномалий [UNIT]")
    def test_defaults(self):
        with allure.step("Создать настройки с обязательными полями"):
            settings = _make_settings()

        with allure.step("Проверить режимы обслуживания и аномалий"):
            assert settings.service_mode is ServiceMode.EMULATED
            assert settings.anomaly_mode is AnomalyMode.PROBABILISTIC
            assert settings.anomaly_prob == 0.05
            assert settings.anomaly_cpu_threshold == 90.0
            assert settings.anomaly_ram_threshold == 90.0
            assert settings.anomaly_sigma == 3.0
            assert settings.anomaly_window == 20
            assert settings.anomaly_min_samples == 5

        with allure.step("Проверить пустые внешние адреса и токены"):
            assert settings.db_url == ""
            assert settings.influx_token == ""
            assert settings.pagerduty_url == ""
            assert settings.pagerduty_routing_key == ""

        with allure.step("Проверить значения по умолчанию InfluxDB и PagerDuty"):
            assert settings.influx_org == ""
            assert settings.influx_bucket == "metrics"
            assert settings.pagerduty_source == "metrics-collector"

        with allure.step("Проверить уровень логирования и параметры uvicorn"):
            assert settings.log_level is LogLevel.INFO
            assert settings.uvicorn_host == "0.0.0.0"
            assert settings.uvicorn_port == 8002

        with allure.step("Проверить интервал повторной регистрации"):
            assert settings.register_interval == 10.0

    @pytest.mark.unit
    @allure.title("Настройки принимают корректные значения всех полей [UNIT]")
    def test_accepts_valid_values(self):
        with allure.step("Создать настройки с нестандартными значениями"):
            settings = _make_settings(
                worker_id=5,
                priority=3,
                mean_service_time=2.5,
                service_mode="real",
                anomaly_mode="threshold",
                anomaly_prob=0.5,
                anomaly_cpu_threshold=80.0,
                anomaly_ram_threshold=85.0,
                anomaly_sigma=2.0,
                anomaly_window=10,
                anomaly_min_samples=3,
                dispatcher_url="http://dispatcher.env.test",
                worker_url="http://worker.env.test",
                db_url="http://db.test",
                influx_token="tok",
                influx_org="metrics-org",
                influx_bucket="custom",
                pagerduty_url="http://pager.test/v2/enqueue",
                pagerduty_routing_key="rk",
                pagerduty_source="custom-src",
                log_level="DEBUG",
                register_interval=2.5,
            )

        with allure.step("Проверить сохранённые режимы и параметры аномалий"):
            assert settings.service_mode is ServiceMode.REAL
            assert settings.anomaly_mode is AnomalyMode.THRESHOLD
            assert settings.anomaly_prob == 0.5
            assert settings.anomaly_cpu_threshold == 80.0
            assert settings.anomaly_ram_threshold == 85.0
            assert settings.anomaly_sigma == 2.0
            assert settings.anomaly_window == 10
            assert settings.anomaly_min_samples == 3

        with allure.step("Проверить внешние адреса и параметры клиентов"):
            assert settings.worker_id == 5
            assert settings.priority == 3
            assert settings.mean_service_time == 2.5
            assert settings.db_url == "http://db.test"
            assert settings.influx_token == "tok"
            assert settings.influx_org == "metrics-org"
            assert settings.influx_bucket == "custom"
            assert settings.pagerduty_url == "http://pager.test/v2/enqueue"
            assert settings.pagerduty_routing_key == "rk"
            assert settings.pagerduty_source == "custom-src"
            assert settings.log_level is LogLevel.DEBUG
            assert settings.register_interval == 2.5

    @pytest.mark.unit
    @allure.title("anomaly_prob больше не обязателен [UNIT]")
    def test_anomaly_prob_is_optional(self):
        with allure.step("Создать настройки без anomaly_prob"):
            settings = _make_settings()

        with allure.step("Проверить значение по умолчанию"):
            assert settings.anomaly_prob == 0.05

    @pytest.mark.unit
    @pytest.mark.parametrize(
        ("field", "value"),
        [
            pytest.param("service_mode", "emulated", id="emulated"),
            pytest.param("service_mode", "hybrid", id="hybrid"),
            pytest.param("service_mode", "real", id="real"),
            pytest.param("anomaly_mode", "probabilistic", id="probabilistic"),
            pytest.param("anomaly_mode", "threshold", id="threshold"),
        ],
    )
    @allure.title("Настройки принимают {field}={value} [UNIT]")
    def test_accepts_modes(self, field, value):
        with allure.step(f"Создать настройки с {field}={value}"):
            settings = _make_settings(**{field: value})

        with allure.step("Проверить сохранённое значение режима"):
            assert getattr(settings, field) == value

    @pytest.mark.unit
    @pytest.mark.parametrize(
        ("field", "value"),
        [
            pytest.param("service_mode", "fast", id="service-mode"),
            pytest.param("anomaly_mode", "random", id="anomaly-mode"),
        ],
    )
    @allure.title("Настройки отклоняют {field}={value} [UNIT]")
    def test_rejects_invalid_modes(self, field, value):
        with allure.step(f"Попытаться создать настройки с {field}={value}"):
            with pytest.raises(ValidationError):
                _make_settings(**{field: value})

    @pytest.mark.unit
    @pytest.mark.parametrize(
        "value",
        [pytest.param(1, id="min"), pytest.param(100, id="large")],
    )
    @allure.title("Настройки принимают граничные worker_id и priority {value} [UNIT]")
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
        [pytest.param(0.0, id="min"), pytest.param(1.0, id="max")],
    )
    def test_accepts_boundary_anomaly_prob(self, value):
        with allure.step(f"Создать настройки с anomaly_prob={value}"):
            settings = _make_settings(anomaly_prob=value)

        with allure.step("Проверить сохранённое значение"):
            assert settings.anomaly_prob == value

    @pytest.mark.unit
    @pytest.mark.parametrize(
        "value", [pytest.param(0, id="zero"), pytest.param(-1, id="negative")]
    )
    @allure.title("Настройки отклоняют worker_id={value} [UNIT]")
    def test_rejects_non_positive_worker_id(self, value):
        with allure.step(f"Попытаться создать настройки с worker_id={value}"):
            with pytest.raises(ValidationError):
                _make_settings(worker_id=value)

    @pytest.mark.unit
    @pytest.mark.parametrize(
        "value", [pytest.param(0, id="zero"), pytest.param(-1, id="negative")]
    )
    @allure.title("Настройки отклоняют priority={value} [UNIT]")
    def test_rejects_non_positive_priority(self, value):
        with allure.step(f"Попытаться создать настройки с priority={value}"):
            with pytest.raises(ValidationError):
                _make_settings(priority=value)

    @pytest.mark.unit
    @pytest.mark.parametrize(
        "value", [pytest.param(0, id="zero"), pytest.param(-1.0, id="negative")]
    )
    @allure.title("Настройки отклоняют mean_service_time={value} [UNIT]")
    def test_rejects_non_positive_mean_service_time(self, value):
        with allure.step(f"Попытаться создать настройки с mean_service_time={value}"):
            with pytest.raises(ValidationError):
                _make_settings(mean_service_time=value)

    @pytest.mark.unit
    @pytest.mark.parametrize(
        "value",
        [pytest.param(-0.1, id="below-zero"), pytest.param(1.1, id="above-one")],
    )
    @allure.title("Настройки отклоняют anomaly_prob={value} [UNIT]")
    def test_rejects_out_of_range_anomaly_prob(self, value):
        with allure.step(f"Попытаться создать настройки с anomaly_prob={value}"):
            with pytest.raises(ValidationError):
                _make_settings(anomaly_prob=value)

    @pytest.mark.unit
    @pytest.mark.parametrize(
        "value",
        [
            pytest.param(0, id="zero"),
            pytest.param(-1.0, id="negative"),
        ],
    )
    @allure.title("Настройки отклоняют anomaly_sigma={value} [UNIT]")
    def test_rejects_non_positive_sigma(self, value):
        with allure.step(f"Попытаться создать настройки с anomaly_sigma={value}"):
            with pytest.raises(ValidationError):
                _make_settings(anomaly_sigma=value)

    @pytest.mark.unit
    @pytest.mark.parametrize(
        "value", [pytest.param(0, id="zero"), pytest.param(-1, id="negative")]
    )
    @allure.title("Настройки отклоняют anomaly_window={value} [UNIT]")
    def test_rejects_invalid_window(self, value):
        with allure.step(f"Попытаться создать настройки с anomaly_window={value}"):
            with pytest.raises(ValidationError):
                _make_settings(anomaly_window=value)

    @pytest.mark.unit
    @pytest.mark.parametrize(
        "value", [pytest.param(0, id="zero"), pytest.param(-1, id="negative")]
    )
    @allure.title("Настройки отклоняют anomaly_min_samples={value} [UNIT]")
    def test_rejects_invalid_min_samples(self, value):
        with allure.step(f"Попытаться создать настройки с anomaly_min_samples={value}"):
            with pytest.raises(ValidationError):
                _make_settings(anomaly_min_samples=value)

    @pytest.mark.unit
    @pytest.mark.parametrize(
        "field",
        [
            pytest.param("anomaly_cpu_threshold", id="cpu"),
            pytest.param("anomaly_ram_threshold", id="ram"),
        ],
    )
    @allure.title("Настройки отклоняют отрицательный порог {field} [UNIT]")
    def test_rejects_negative_threshold(self, field):
        with allure.step(f"Попытаться создать настройки с {field}=-1"):
            with pytest.raises(ValidationError):
                _make_settings(**{field: -1.0})

    @pytest.mark.unit
    @pytest.mark.parametrize(
        "port", [pytest.param(1, id="min"), pytest.param(65535, id="max")]
    )
    @allure.title("Настройки принимают граничный порт uvicorn {port} [UNIT]")
    def test_accepts_boundary_uvicorn_port(self, port):
        with allure.step(f"Создать настройки с портом {port}"):
            settings = _make_settings(uvicorn_port=port)

        with allure.step("Проверить сохранённый порт"):
            assert settings.uvicorn_port == port

    @pytest.mark.unit
    @pytest.mark.parametrize(
        "port", [pytest.param(0, id="zero"), pytest.param(65536, id="too-large")]
    )
    @allure.title("Настройки отклоняют недопустимый порт uvicorn {port} [UNIT]")
    def test_rejects_invalid_uvicorn_port(self, port):
        with allure.step(f"Попытаться создать настройки с портом {port}"):
            with pytest.raises(ValidationError):
                _make_settings(uvicorn_port=port)

    @pytest.mark.unit
    @allure.title("Настройки принимают положительный register_interval {value} [UNIT]")
    @pytest.mark.parametrize(
        "value",
        [pytest.param(0.1, id="small"), pytest.param(60.0, id="large")],
    )
    def test_accepts_positive_register_interval(self, value):
        with allure.step(f"Создать настройки с register_interval={value}"):
            settings = _make_settings(register_interval=value)

        with allure.step("Проверить сохранённый интервал"):
            assert settings.register_interval == value

    @pytest.mark.unit
    @allure.title("Настройки отклоняют register_interval={value} [UNIT]")
    @pytest.mark.parametrize(
        "value", [pytest.param(0, id="zero"), pytest.param(-1.0, id="negative")]
    )
    def test_rejects_non_positive_register_interval(self, value):
        with allure.step(f"Попытаться создать настройки с register_interval={value}"):
            with pytest.raises(ValidationError):
                _make_settings(register_interval=value)

    @pytest.mark.unit
    @pytest.mark.parametrize(
        "field",
        [
            pytest.param("worker_id", id="worker-id"),
            pytest.param("priority", id="priority"),
            pytest.param("mean_service_time", id="mean-service-time"),
            pytest.param("dispatcher_url", id="dispatcher-url"),
            pytest.param("worker_url", id="worker-url"),
        ],
    )
    @allure.title("Настройки требуют обязательное поле {field} [UNIT]")
    def test_requires_mandatory_fields(self, monkeypatch, field):
        with allure.step("Убрать одноимённую переменную окружения"):
            monkeypatch.delenv(field.upper(), raising=False)

        with allure.step(f"Создать настройки без поля {field}"):
            values = {
                "worker_id": 1,
                "priority": 1,
                "mean_service_time": 1.0,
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
            monkeypatch.setenv("SERVICE_MODE", "hybrid")
            monkeypatch.setenv("ANOMALY_MODE", "threshold")
            monkeypatch.setenv("ANOMALY_PROB", "0.25")
            monkeypatch.setenv("DISPATCHER_URL", "http://dispatcher.env.test")
            monkeypatch.setenv("WORKER_URL", "http://worker.env.test")
            monkeypatch.setenv("DB_URL", "http://db.env.test")
            monkeypatch.setenv("PAGERDUTY_URL", "http://pager.env.test")
            monkeypatch.setenv("LOG_LEVEL", "WARNING")
            monkeypatch.setenv("REGISTER_INTERVAL", "3.5")

        with allure.step("Создать настройки без .env файла"):
            settings = Settings(_env_file=None)  # type: ignore

        with allure.step("Проверить значения из окружения"):
            assert settings.worker_id == 7
            assert settings.priority == 2
            assert settings.mean_service_time == 3.5
            assert settings.service_mode is ServiceMode.HYBRID
            assert settings.anomaly_mode is AnomalyMode.THRESHOLD
            assert settings.anomaly_prob == 0.25
            assert settings.dispatcher_url == "http://dispatcher.env.test"
            assert settings.worker_url == "http://worker.env.test"
            assert settings.db_url == "http://db.env.test"
            assert settings.pagerduty_url == "http://pager.env.test"
            assert settings.log_level is LogLevel.WARNING
            assert settings.register_interval == 3.5

    @pytest.mark.integration
    @allure.title("Настройки читаются из реального .env файла [INTEGRATION]")
    def test_reads_settings_from_real_env_file(self, monkeypatch, tmp_path):
        with allure.step("Очистить одноимённые переменные окружения"):
            for name in (
                "WORKER_ID",
                "PRIORITY",
                "MEAN_SERVICE_TIME",
                "SERVICE_MODE",
                "ANOMALY_MODE",
                "ANOMALY_PROB",
                "DISPATCHER_URL",
                "WORKER_URL",
                "DB_URL",
                "PAGERDUTY_URL",
                "LOG_LEVEL",
                "REGISTER_INTERVAL",
            ):
                monkeypatch.delenv(name, raising=False)

        with allure.step("Записать временный .env файл"):
            env_file = tmp_path / ".env"
            env_file.write_text(
                "WORKER_ID=4\n"
                "PRIORITY=2\n"
                "MEAN_SERVICE_TIME=2\n"
                "SERVICE_MODE=real\n"
                "ANOMALY_MODE=threshold\n"
                "ANOMALY_PROB=0.1\n"
                "DISPATCHER_URL=http://dispatcher.file.test\n"
                "WORKER_URL=http://worker.file.test\n"
                "DB_URL=http://db.file.test\n"
                "PAGERDUTY_URL=http://pager.file.test\n"
                "LOG_LEVEL=ERROR\n"
                "REGISTER_INTERVAL=7.5\n",
                encoding="utf-8",
            )

        with allure.step("Прочитать настройки из .env файла"):
            settings = Settings(_env_file=env_file)  # type: ignore

        with allure.step("Проверить значения из файла"):
            assert settings.worker_id == 4
            assert settings.priority == 2
            assert settings.mean_service_time == 2.0
            assert settings.service_mode is ServiceMode.REAL
            assert settings.anomaly_mode is AnomalyMode.THRESHOLD
            assert settings.anomaly_prob == 0.1
            assert settings.dispatcher_url == "http://dispatcher.file.test"
            assert settings.worker_url == "http://worker.file.test"
            assert settings.db_url == "http://db.file.test"
            assert settings.pagerduty_url == "http://pager.file.test"
            assert settings.log_level is LogLevel.ERROR
            assert settings.register_interval == 7.5
