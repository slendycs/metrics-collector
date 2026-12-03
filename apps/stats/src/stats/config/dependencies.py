from typing import TYPE_CHECKING

from fastapi import Request

from .config import settings

if TYPE_CHECKING:
    from stats.collector import StatsCollector
    from stats.simulation import Simulation


def get_collector(request: Request) -> 'StatsCollector':
    """FastAPI-зависимость: отдаёт сборщик статистики из lifespan"""
    return request.app.state.collector


def get_simulation(request: Request) -> 'Simulation':
    """FastAPI-зависимость: отдаёт текущую симуляцию из lifespan"""
    return request.app.state.simulation


def create_collector() -> 'StatsCollector':
    """Создаёт сборщик статистики с параметрами точности из настроек"""
    from stats.collector import StatsCollector

    return StatsCollector(
        confidence=settings.precision_confidence,
        delta=settings.precision_delta,
    )


def create_simulation(collector: 'StatsCollector') -> 'Simulation':
    """Создаёт симуляцию без конфигурации (настраивается через API)"""
    from stats.simulation import Simulation

    return Simulation(config=None, collector=collector)
