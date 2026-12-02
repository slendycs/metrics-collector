from enum import StrEnum

from pydantic import BaseModel, Field


class WorkerStatus(StrEnum):
    """Состояние воркера в представлении диспетчера"""

    IDLE = 'IDLE'
    BUSY = 'BUSY'
    UNAVAILABLE = 'UNAVAILABLE'


class WorkerRegistration(BaseModel):
    """Регистрация воркера в диспетчере"""

    worker_id: int = Field(ge=1)
    url: str
    priority: int = Field(ge=1)


class WorkerStatusUpdate(BaseModel):
    """Сообщение воркера об освобождении после обработки заявки"""

    worker_id: int = Field(ge=1)
    task_id: int
    status: WorkerStatus = WorkerStatus.IDLE
    t_service: float = Field(default=0.0, ge=0.0)
