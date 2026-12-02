import redis.asyncio as aioredis

from models import BufferTypes

from .buffer_client import Buffer
from .redis_buffer.redis_client import RedisBuffer


def create_buffer(
    buffer_type: BufferTypes,
    capacity: int,
    redis_url: str | None,
) -> Buffer:
    """Создаёт буфер указанного типа из общих настроек сервисов

    Args:
        buffer_type: Тип буфера
        capacity: Максимальное количество заявок
        redis_url: URL подключения к Redis

    Returns:
        Buffer: Готовый клиент буфера

    Raises:
        ValueError: Тип буфера не поддерживается или для Redis не задан URL
    """
    if buffer_type == BufferTypes.REDIS:
        if redis_url is None:
            raise ValueError('redis_url is required for the Redis buffer')

        redis_client = aioredis.from_url(
            redis_url,
            decode_responses=True,
            socket_timeout=5,
            socket_connect_timeout=5,
            health_check_interval=30,
        )
        return RedisBuffer(redis_client, capacity)

    raise ValueError(f'Unsupported buffer type: {buffer_type}')
