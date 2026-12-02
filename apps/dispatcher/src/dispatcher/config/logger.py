import logging
import logging.config

from .config import settings


log_format = '[%(asctime)s][%(levelname)s]: %(message)s'

logging_config = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'default': {'format': log_format},
        'access': {'format': log_format},
    },
    'handlers': {
        'default': {
            'class': 'logging.StreamHandler',
            'formatter': 'default',
            'stream': 'ext://sys.stdout',
        },
    },
    'root': {
        'handlers': ['default'],
        'level': settings.log_level,
    },
    'loggers': {
        'uvicorn': {
            'handlers': ['default'],
            'level': settings.log_level,
            'propagate': False,
        },
        'uvicorn.error': {
            'handlers': ['default'],
            'level': settings.log_level,
            'propagate': False,
        },
        'uvicorn.access': {
            'handlers': ['default'],
            'level': settings.log_level,
            'propagate': False,
        },
    },
}

logging.config.dictConfig(logging_config)
logger = logging.getLogger('dispatcher')
