from enum import StrEnum


class ServiceMode(StrEnum):
    """Режим обслуживания заявки воркером"""

    EMULATED = 'emulated'  # время обслуживания ~ Exp(ПЗ1), реальная работа — побочный эффект
    HYBRID = 'hybrid'      # реальная работа, но не быстрее выборки Exp(ПЗ1)
    REAL = 'real'          # фактическое время реальной работы


class AnomalyMode(StrEnum):
    """Способ обнаружения аномалии в метриках"""

    PROBABILISTIC = 'probabilistic'  # случайная аномалия с заданной вероятностью
    THRESHOLD = 'threshold'          # порог + z-score по истории метрик
