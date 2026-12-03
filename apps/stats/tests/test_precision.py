import allure
import pytest

from stats.precision import PrecisionChecker


class TestPrecision:
    @pytest.mark.unit
    @allure.title("PrecisionChecker по умолчанию использует t=1.643 и delta=0.1 [UNIT]")
    def test_defaults_are_exposed(self):
        with allure.step("Создать PrecisionChecker без аргументов"):
            checker = PrecisionChecker()

        with allure.step("Проверить свойства confidence и delta"):
            assert checker.confidence == pytest.approx(1.643)
            assert checker.delta == pytest.approx(0.1)

    @pytest.mark.unit
    @allure.title("required_n считает формулу N = t^2*(1-p)/(p*delta^2) [UNIT]")
    def test_required_n_formula(self):
        with allure.step("Создать PrecisionChecker с параметрами по умолчанию"):
            checker = PrecisionChecker()

        with allure.step("Вычислить required_n для p=0.5"):
            result = checker.required_n(0.5)

        with allure.step("Проверить округление вверх до 270"):
            assert result == 270

    @pytest.mark.unit
    @allure.title("required_n учитывает кастомные confidence и delta [UNIT]")
    def test_required_n_uses_custom_parameters(self):
        with allure.step("Создать PrecisionChecker с t=2.0 и delta=0.1"):
            checker = PrecisionChecker(confidence=2.0, delta=0.1)

        with allure.step("Вычислить required_n для p=0.5"):
            result = checker.required_n(0.5)

        with allure.step("Проверить результат формулы ceil(4*0.5/(0.5*0.01))"):
            assert result == 400

    @pytest.mark.unit
    @allure.title("required_n возвращает None при p<=0 [UNIT]")
    @pytest.mark.parametrize(
        "p",
        [
            pytest.param(0.0, id="zero"),
            pytest.param(-0.5, id="negative"),
        ],
    )
    def test_required_n_is_none_for_non_positive_p(self, p):
        with allure.step(f"Создать PrecisionChecker и вычислить required_n для p={p}"):
            result = PrecisionChecker().required_n(p)

        with allure.step("Проверить отсутствие необходимого числа"):
            assert result is None

    @pytest.mark.unit
    @allure.title("required_n равен 0 при p=1 [UNIT]")
    def test_required_n_is_zero_when_no_rejects(self):
        with allure.step("Вычислить required_n для p=1"):
            result = PrecisionChecker().required_n(1.0)

        with allure.step("Проверить нулевое необходимое число"):
            assert result == 0

    @pytest.mark.unit
    @allure.title("is_precise считает сходимость по правилу 10% [UNIT]")
    @pytest.mark.parametrize(
        ("previous", "current", "expected"),
        [
            pytest.param(0.1, 0.095, True, id="within-ten-percent"),
            pytest.param(0.1, 0.09, False, id="exactly-ten-percent"),
            pytest.param(0.4, 0.36, False, id="beyond-ten-percent"),
            pytest.param(0.4, 0.38, True, id="clearly-within"),
        ],
    )
    def test_is_precise_threshold(self, previous, current, expected):
        with allure.step(
            f"Проверить is_precise({previous}, {current}) == {expected}"
        ):
            assert PrecisionChecker().is_precise(previous, current) is expected

    @pytest.mark.unit
    @allure.title("is_precise возвращает True при previous<=0 [UNIT]")
    @pytest.mark.parametrize(
        "previous",
        [
            pytest.param(0.0, id="zero"),
            pytest.param(-0.3, id="negative"),
        ],
    )
    def test_is_precise_true_for_non_positive_previous(self, previous):
        with allure.step(f"Проверить is_precise({previous}, 0.5)"):
            assert PrecisionChecker().is_precise(previous, 0.5) is True
