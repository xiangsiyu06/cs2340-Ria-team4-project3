import logging
from functools import wraps
from time import perf_counter

from django.db import DatabaseError
from django.utils import timezone

from .models import QueryLog

logger = logging.getLogger(__name__)


def record_chat_query(view):
    """Record latency and outcome at the chat endpoint, including service errors."""
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        requested_at = timezone.now()
        started = perf_counter()
        try:
            response = view(request, *args, **kwargs)
        except Exception:
            if request.method == 'POST':
                _save_log(requested_at, started, 500)
            raise

        status = response.status_code
        # Invalid requests and unsupported methods are not chatbot queries.
        if request.method == 'POST' and (200 <= status < 300 or status >= 500):
            _save_log(requested_at, started, status)
        return response

    return wrapped


def _save_log(requested_at, started, status):
    try:
        QueryLog.objects.create(
            requested_at=requested_at,
            duration_ms=round((perf_counter() - started) * 1000),
            status_code=status,
        )
    except DatabaseError:
        # A problem writing telemetry should not interrupt the student's reply.
        logger.exception('Could not save the chatbot query log')
