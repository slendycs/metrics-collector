from fastapi import APIRouter, Depends, HTTPException

from stats.collector import StatsCollector
from stats.config import get_collector, get_simulation
from stats.models import (
    SearchRequest,
    SearchResponse,
    SimulationConfig,
    SimulationRunRequest,
    SimulationRunResponse,
    SimulationState,
    SimulationStepResponse,
    SimulationStepsRequest,
    SimulationStepsResponse,
)
from stats.search import search_configs
from stats.simulation import Simulation

simulation_router = APIRouter(tags=['Simulation modes'])


@simulation_router.post(
    '/simulation/configure',
    response_model=SimulationState,
    status_code=200,
)
async def configure(
    config: SimulationConfig,
    simulation: Simulation = Depends(get_simulation),
) -> SimulationState:
    """Вручную задаёт параметры модели (источники, приборы, буфер)"""
    simulation.configure(config)
    return simulation.state()


@simulation_router.post(
    '/simulation/step',
    response_model=SimulationStepResponse,
    status_code=200,
)
async def step(
    simulation: Simulation = Depends(get_simulation),
) -> SimulationStepResponse:
    """Ручной режим: один шаг — одно особое событие"""
    if not simulation.configured:
        raise HTTPException(409, 'Simulation is not configured')
    return simulation.step()


@simulation_router.post(
    '/simulation/steps',
    response_model=SimulationStepsResponse,
    status_code=200,
)
async def steps(
    request: SimulationStepsRequest,
    simulation: Simulation = Depends(get_simulation),
    collector: StatsCollector = Depends(get_collector),
) -> SimulationStepsResponse:
    """Ручной режим: несколько особых событий за один запрос"""
    if not simulation.configured:
        raise HTTPException(409, 'Simulation is not configured')

    before = len(collector.timeline())
    for _ in range(request.count):
        if simulation.state().finished:
            break
        simulation.step()

    return SimulationStepsResponse(
        events=collector.timeline()[before:],
        state=simulation.state(),
    )


@simulation_router.post(
    '/simulation/run',
    response_model=SimulationRunResponse,
    status_code=200,
)
async def run(
    request: SimulationRunRequest,
    simulation: Simulation = Depends(get_simulation),
    collector: StatsCollector = Depends(get_collector),
) -> SimulationRunResponse:
    """Автоматический режим: прогон модели до лимита или до точности"""
    if not simulation.configured:
        raise HTTPException(409, 'Simulation is not configured')

    if request.until_precision:
        iterations = simulation.run_until_precise(
            max_iterations=request.max_iterations
        )
    else:
        simulation.run(max_bids=request.max_bids, max_time=request.max_time)
        iterations = []

    return SimulationRunResponse(
        summary=collector.summary(),
        iterations=iterations,
    )


@simulation_router.get(
    '/simulation/state',
    response_model=SimulationState,
    status_code=200,
)
async def state(
    simulation: Simulation = Depends(get_simulation),
) -> SimulationState:
    """Текущее состояние системы для пошагового режима"""
    return simulation.state()


@simulation_router.post(
    '/simulation/search',
    response_model=SearchResponse,
    status_code=200,
)
def search(request: SearchRequest) -> SearchResponse:
    """Подбирает конфигурацию под целевые P_отк и K_исп"""
    return search_configs(request)


@simulation_router.post('/simulation/reset', status_code=200)
async def reset(
    simulation: Simulation = Depends(get_simulation),
) -> None:
    """Сбрасывает модель и накопленную статистику"""
    simulation.reset()
