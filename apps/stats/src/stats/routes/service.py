from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

service_router = APIRouter(tags=['Service endpoints'])

_UI_FILE = Path(__file__).resolve().parent.parent / 'static' / 'index.html'


@service_router.get('/health', status_code=200)
async def health() -> int:
    return 200


@service_router.get('/', response_class=HTMLResponse, include_in_schema=False)
@service_router.get('/ui', response_class=HTMLResponse, include_in_schema=False)
async def ui() -> HTMLResponse:
    """Веб-интерфейс: настройка модели, режимы и визуализация пути заявки"""
    return HTMLResponse(_UI_FILE.read_text(encoding='utf-8'))