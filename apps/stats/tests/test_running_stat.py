import allure
import pytest

from stats.running_stat import RunningStat


class TestRunningStat:
    @pytest.mark.unit
    @allure.title("Пустая статистика имеет нулевые count, mean и variance [UNIT]")
    def test_empty_stat_has_zero_values(self):
        with allure.step("Создать пустую RunningStat"):
            stat = RunningStat()

        with allure.step("Проверить нулевые агрегаты и count"):
            assert stat.count == 0
            assert stat.mean == 0.0
            assert stat.variance == 0.0

    @pytest.mark.unit
    @allure.title("Одно наблюдение даёт mean, равное значению, и variance 0 [UNIT]")
    def test_single_value_gives_mean_and_zero_variance(self):
        with allure.step("Добавить одно наблюдение"):
            stat = RunningStat()
            stat.add(7.5)

        with allure.step("Проверить count, mean и variance"):
            assert stat.count == 1
            assert stat.mean == pytest.approx(7.5)
            assert stat.variance == pytest.approx(0.0)

    @pytest.mark.unit
    @allure.title("Среднее вычисляется методом Уэлфорда [UNIT]")
    def test_mean_is_computed_welford_style(self):
        with allure.step("Добавить наблюдения 2, 4 и 6"):
            stat = RunningStat()
            for value in (2.0, 4.0, 6.0):
                stat.add(value)

        with allure.step("Проверить count и среднее"):
            assert stat.count == 3
            assert stat.mean == pytest.approx(4.0)

    @pytest.mark.unit
    @allure.title("Выборочная дисперсия вычисляется как m2/n [UNIT]")
    def test_variance_divides_m2_by_count(self):
        with allure.step("Добавить наблюдения 2, 4 и 6"):
            stat = RunningStat()
            for value in (2.0, 4.0, 6.0):
                stat.add(value)

        with allure.step("Проверить дисперсию 8/3"):
            assert stat.variance == pytest.approx(8.0 / 3.0)

    @pytest.mark.unit
    @allure.title("Дисперсия не зависит от порядка наблюдений [UNIT]")
    def test_variance_matches_direct_formula(self):
        with allure.step("Добавить наблюдения 1, 2, 3 и 4"):
            stat = RunningStat()
            for value in (1.0, 2.0, 3.0, 4.0):
                stat.add(value)

        with allure.step("Проверить mean=2.5 и variance=1.25"):
            assert stat.mean == pytest.approx(2.5)
            assert stat.variance == pytest.approx(1.25)

    @pytest.mark.unit
    @allure.title("clear обнуляет накопленные значения [UNIT]")
    def test_clear_resets_state(self):
        with allure.step("Добавить наблюдения и вызвать clear"):
            stat = RunningStat()
            stat.add(1.0)
            stat.add(3.0)
            stat.clear()

        with allure.step("Проверить пустое состояние"):
            assert stat.count == 0
            assert stat.mean == 0.0
            assert stat.variance == 0.0
