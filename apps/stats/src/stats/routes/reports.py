from fastapi import APIRouter, Depends

from stats.collector import StatsCollector
from stats.config import get_collector
from stats.models import PrecisionResponse, SummaryResponse

reports_router = APIRouter(tags=['Statistics reports'])


@reports_router.get('/summary', response_model=SummaryResponse, status_code=200)
async def summary(
    collector: StatsCollector = Depends(get_collector),
) -> SummaryResponse:
    """Сводная таблица ОР1: источники и приборы"""
    return collector.summary()


@reports_router.get('/precision', response_model=PrecisionResponse, status_code=200)
async def precision(
    collector: StatsCollector = Depends(get_collector),
) -> PrecisionResponse:
    """Оценка необходимого числа реализаций"""
    return collector.precision()


@reports_router.post('/reset', status_code=200)
async def reset(
    collector: StatsCollector = Depends(get_collector),
) -> None:
    """Сбрасывает накопленную статистику живого прогона"""
    collector.reset()
