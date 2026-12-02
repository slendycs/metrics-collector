from collections import deque
from unittest.mock import patch

import allure
import pytest

from worker.enums import AnomalyMode


class TestAnomalyDetector:
    @pytest.mark.unit
    @pytest.mark.parametrize(
        ("probability", "random_value", "is_anomaly"),
        [
            pytest.param(0.5, 0.0, True, id="below-threshold"),
            pytest.param(0.5, 0.4999, True, id="just-below-threshold"),
            pytest.param(0.5, 0.5, False, id="equal-threshold"),
            pytest.param(0.0, 0.0, False, id="zero-probability"),
            pytest.param(1.0, 0.999, True, id="almost-one"),
        ],
    )
    @allure.title(
        "Вероятностный режим сравнивает random с probability={probability} [UNIT]"
    )
    def test_probabilistic_boundaries(
        self, detector_factory, metrics_factory, probability, random_value, is_anomaly
    ):
        with allure.step(f"Создать детектор с probability={probability}"):
            detector = detector_factory(
                mode=AnomalyMode.PROBABILISTIC, probability=probability
            )
            metrics = metrics_factory(cpu_load=80.0, ram_load=40.0)

        with allure.step(f"Проверить метрики при random.random()={random_value}"):
            with patch(
                "worker.anomaly.random.random", return_value=random_value
            ) as random_mock:
                metric = detector.check("agent-1", metrics)

        with allure.step("Проверить вызов random.random и результат проверки"):
            random_mock.assert_called_once_with()
            assert (metric is not None) is is_anomaly
            if is_anomaly:
                assert metric == "cpu_load"

    @pytest.mark.unit
    @pytest.mark.parametrize(
        ("cpu_load", "ram_load", "expected"),
        [
            pytest.param(80.0, 40.0, "cpu_load", id="cpu-higher"),
            pytest.param(10.0, 90.0, "ram_load", id="ram-higher"),
            pytest.param(50.0, 50.0, "cpu_load", id="equal-prefers-cpu"),
        ],
    )
    @allure.title(
        "Вероятностный режим возвращает {expected} по максимальной нагрузке [UNIT]"
    )
    def test_probabilistic_returns_max_metric(
        self, detector_factory, metrics_factory, cpu_load, ram_load, expected
    ):
        with allure.step("Создать детектор со срабатывающей вероятностью"):
            detector = detector_factory(
                mode=AnomalyMode.PROBABILISTIC, probability=1.0
            )
            metrics = metrics_factory(cpu_load=cpu_load, ram_load=ram_load)

        with allure.step("Проверить метрики"):
            with patch("worker.anomaly.random.random", return_value=0.0):
                metric = detector.check("agent-1", metrics)

        with allure.step("Проверить выбранную метрику"):
            assert metric == expected

    @pytest.mark.unit
    @allure.title("Абсолютный порог CPU срабатывает и возвращает cpu_load [UNIT]")
    def test_threshold_cpu_absolute(self, detector_factory, metrics_factory):
        with allure.step("Создать пороговый детектор и метрики выше порога CPU"):
            detector = detector_factory(
                mode=AnomalyMode.THRESHOLD,
                cpu_threshold=90.0,
                ram_threshold=90.0,
            )
            metrics = metrics_factory(cpu_load=95.0, ram_load=10.0)

        with allure.step("Проверить метрики"):
            metric = detector.check("agent-1", metrics)

        with allure.step("Проверить аномальную метрику"):
            assert metric == "cpu_load"

    @pytest.mark.unit
    @allure.title("Абсолютный порог RAM срабатывает и возвращает ram_load [UNIT]")
    def test_threshold_ram_absolute(self, detector_factory, metrics_factory):
        with allure.step("Создать пороговый детектор и метрики выше порога RAM"):
            detector = detector_factory(
                mode=AnomalyMode.THRESHOLD,
                cpu_threshold=90.0,
                ram_threshold=90.0,
            )
            metrics = metrics_factory(cpu_load=10.0, ram_load=95.0)

        with allure.step("Проверить метрики"):
            metric = detector.check("agent-1", metrics)

        with allure.step("Проверить аномальную метрику"):
            assert metric == "ram_load"

    @pytest.mark.unit
    @pytest.mark.parametrize(
        ("cpu_load", "expected"),
        [
            pytest.param(90.0, "cpu_load", id="exactly-threshold"),
            pytest.param(89.9, None, id="just-below-threshold"),
        ],
    )
    @allure.title("Абсолютный порог сравнивается по >= для cpu_load={cpu_load} [UNIT]")
    def test_threshold_absolute_boundary(
        self, detector_factory, metrics_factory, cpu_load, expected
    ):
        with allure.step("Создать детектор с порогом CPU=90"):
            detector = detector_factory(
                mode=AnomalyMode.THRESHOLD,
                cpu_threshold=90.0,
                ram_threshold=90.0,
            )
            metrics = metrics_factory(cpu_load=cpu_load, ram_load=0.0)

        with allure.step("Проверить метрики на границе порога"):
            metric = detector.check("agent-1", metrics)

        with allure.step("Проверить результат проверки порога"):
            assert metric == expected

    @pytest.mark.unit
    @pytest.mark.parametrize(
        ("cpu_load", "ram_load", "expected"),
        [
            pytest.param(95.0, 99.0, "ram_load", id="ram-higher"),
            pytest.param(99.0, 95.0, "cpu_load", id="cpu-higher"),
        ],
    )
    @allure.title(
        "При двух сработавших порогах возвращается {expected} [UNIT]"
    )
    def test_threshold_returns_max_triggered(
        self, detector_factory, metrics_factory, cpu_load, ram_load, expected
    ):
        with allure.step("Создать метрики выше обоих порогов"):
            detector = detector_factory(
                mode=AnomalyMode.THRESHOLD,
                cpu_threshold=90.0,
                ram_threshold=90.0,
            )
            metrics = metrics_factory(cpu_load=cpu_load, ram_load=ram_load)

        with allure.step("Проверить метрики"):
            metric = detector.check("agent-1", metrics)

        with allure.step("Проверить метрику с максимальным значением"):
            assert metric == expected

    @pytest.mark.unit
    @allure.title("z-score не срабатывает при нехватке min_samples [UNIT]")
    def test_is_anomaly_requires_min_samples(self, detector_factory):
        with allure.step("Создать детектор с min_samples=5 и высоким порогом"):
            detector = detector_factory(
                mode=AnomalyMode.THRESHOLD,
                cpu_threshold=1000.0,
                sigma=1.0,
                min_samples=5,
            )
            samples = deque([1.0, 2.0, 3.0, 4.0])

        with allure.step("Проверить значение при четырёх накопленных образцах"):
            result = detector._is_anomaly("cpu_load", 500.0, samples)

        with allure.step("Проверить, что аномалия не обнаружена"):
            assert result is False

    @pytest.mark.unit
    @allure.title("z-score срабатывает при превышении mean+sigma*std [UNIT]")
    def test_is_anomaly_z_score(self, detector_factory):
        with allure.step("Создать детектор и накопленные образцы"):
            detector = detector_factory(
                mode=AnomalyMode.THRESHOLD,
                cpu_threshold=1000.0,
                sigma=1.0,
                min_samples=5,
            )
            samples = deque([10.0, 10.0, 10.0, 10.0, 11.0])

        with allure.step("Проверить значение выше mean+sigma*std"):
            result = detector._is_anomaly("cpu_load", 50.0, samples)

        with allure.step("Проверить, что аномалия обнаружена"):
            assert result is True

    @pytest.mark.unit
    @allure.title("z-score не срабатывает при нулевом разбросе истории [UNIT]")
    def test_is_anomaly_zero_deviation(self, detector_factory):
        with allure.step("Создать детектор и одинаковые образцы"):
            detector = detector_factory(
                mode=AnomalyMode.THRESHOLD,
                cpu_threshold=1000.0,
                sigma=1.0,
                min_samples=5,
            )
            samples = deque([10.0, 10.0, 10.0, 10.0, 10.0])

        with allure.step("Проверить значение при нулевой стандартной девиации"):
            result = detector._is_anomaly("cpu_load", 50.0, samples)

        with allure.step("Проверить, что аномалия не обнаружена"):
            assert result is False

    @pytest.mark.unit
    @allure.title("z-score не срабатывает для значения в пределах mean+sigma*std [UNIT]")
    def test_is_anomaly_within_z_score(self, detector_factory):
        with allure.step("Создать детектор и накопленные образцы"):
            detector = detector_factory(
                mode=AnomalyMode.THRESHOLD,
                cpu_threshold=1000.0,
                sigma=1.0,
                min_samples=5,
            )
            samples = deque([10.0, 10.0, 10.0, 10.0, 11.0])

        with allure.step("Проверить значение ниже mean+sigma*std"):
            result = detector._is_anomaly("cpu_load", 10.3, samples)

        with allure.step("Проверить, что аномалия не обнаружена"):
            assert result is False

    @pytest.mark.unit
    @allure.title("Текущее значение не влияет на собственную проверку [UNIT]")
    def test_current_value_not_in_own_check(self, detector_factory, metrics_factory):
        with allure.step("Создать детектор с min_samples=2 и высоким порогом"):
            detector = detector_factory(
                mode=AnomalyMode.THRESHOLD,
                cpu_threshold=100.0,
                ram_threshold=100.0,
                sigma=1.0,
                window=10,
                min_samples=2,
            )

        with allure.step("Накопить историю значениями 0 и 10"):
            detector.check("agent-1", metrics_factory(cpu_load=0.0, ram_load=0.0))
            detector.check("agent-1", metrics_factory(cpu_load=10.0, ram_load=0.0))

        with allure.step("Проверить значение 11, аномальное только относительно истории"):
            metric = detector.check(
                "agent-1", metrics_factory(cpu_load=11.0, ram_load=0.0)
            )

        with allure.step("Проверить, что текущее значение не попало в свою выборку"):
            assert metric == "cpu_load"

    @pytest.mark.unit
    @allure.title("Окно истории ограничено последними window значениями [UNIT]")
    def test_window_limits_history(self, detector_factory, metrics_factory):
        with allure.step("Создать детектор с window=2 и недостижимым порогом"):
            detector = detector_factory(
                mode=AnomalyMode.THRESHOLD,
                cpu_threshold=1000.0,
                ram_threshold=1000.0,
                window=2,
                min_samples=10,
            )

        with allure.step("Проверить три значения подряд"):
            for value in (1.0, 2.0, 3.0):
                detector.check(
                    "agent-1", metrics_factory(cpu_load=value, ram_load=0.0)
                )

        with allure.step("Проверить, что история хранит только два последних значения"):
            assert list(detector._history["agent-1"]["cpu_load"]) == [2.0, 3.0]

    @pytest.mark.unit
    @allure.title("История метрик ведётся раздельно по источникам [UNIT]")
    def test_history_separated_by_source(self, detector_factory, metrics_factory):
        with allure.step("Создать детектор и проверить два разных источника"):
            detector = detector_factory(mode=AnomalyMode.THRESHOLD)
            detector.check("agent-1", metrics_factory(cpu_load=5.0, ram_load=1.0))
            detector.check("agent-2", metrics_factory(cpu_load=7.0, ram_load=2.0))

        with allure.step("Проверить раздельные истории CPU"):
            assert list(detector._history["agent-1"]["cpu_load"]) == [5.0]
            assert list(detector._history["agent-2"]["cpu_load"]) == [7.0]

        with allure.step("Проверить раздельные истории RAM"):
            assert list(detector._history["agent-1"]["ram_load"]) == [1.0]
            assert list(detector._history["agent-2"]["ram_load"]) == [2.0]
