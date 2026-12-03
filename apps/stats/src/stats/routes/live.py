import httpx
from fastapi import APIRouter, Depends

from stats.collector import StatsCollector
from stats.config import get_collector, logger, settings
from stats.models import LiveStateResponse, LiveWorkersResponse, LiveWorkerState

live_router = APIRouter(tags=['Live diagnostics'])


async def _fetch_workers() -> LiveWorkersResponse:
    """Запрашивает состояние воркеров у ДВ; ошибки не роняют статистику"""
    if not settings.dispatcher_url:
        return LiveWorkersResponse(
            available=False,
            error='DISPATCHER_URL is not configured',
        )

    url = settings.dispatcher_url.rstrip('/') + '/workers'
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            response = await client.get(url)
            response.raise_for_status()
            data = response.json()
        return LiveWorkersResponse(
            available=True,
            workers=[LiveWorkerState(**item) for item in data],
        )
    except (httpx.HTTPError, ValueError, TypeError) as err:
        logger.warning(f'Failed to fetch workers from dispatcher: {err}')
        return LiveWorkersResponse(available=False, error=str(err))


@live_router.get('/live/workers', response_model=LiveWorkersResponse, status_code=200)
async def live_workers() -> LiveWorkersResponse:
    """Диагностика воркеров из ДВ для вкладки «Реальная работа»"""
    return await _fetch_workers()


@live_router.get('/live/state', response_model=LiveStateResponse, status_code=200)
async def live_state(
    collector: StatsCollector = Depends(get_collector),
) -> LiveStateResponse:
    """Снимок реального прогона: сводка, воркеры, оценка занятости буфера"""
    summary = collector.summary()
    served = sum(source.served for source in summary.sources)
    in_system = max(0, summary.generated - summary.rejected - served)
    return LiveStateResponse(
        summary=summary,
        workers=await _fetch_workers(),
        buffer_capacity=settings.default_buffer_capacity,
        in_system=in_system,
        precision=collector.precision(),
    )