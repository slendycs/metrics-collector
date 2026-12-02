from typing import TYPE_CHECKING

from fastapi import Request

from buffer import Buffer, create_buffer as build_buffer

from .config import settings

if TYPE_CHECKING:
    from dispatcher.manager import WorkerManager


def create_buffer() -> Buffer:
    """Создаёт буфер указанного в конфигурации типа

    Returns:
        Buffer: Объект для работы с буфером

    Raises:
        ValueError: Если тип буфера не поддерживается или не задан redis_url
    """
    return build_buffer(
        settings.buffer_type,
        settings.buffer_capacity,
        settings.redis_url,
    )


def get_buffer(request: Request) -> Buffer:
    """FastAPI-зависимость: отдаёт буфер, созданный в lifespan"""
    return request.app.state.buffer


def get_manager(request: Request) -> 'WorkerManager':
    """FastAPI-зависимость: отдаёт менеджер воркеров, созданный в lifespan"""
    return request.app.state.manager
