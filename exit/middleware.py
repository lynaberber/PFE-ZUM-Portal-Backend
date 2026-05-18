import threading
import time

from django.conf import settings


class CloseExpiredExitsMiddleware:
    """
    Request-time fallback for environments where cron is unavailable.

    django-crontab relies on the Unix crontab command, so it does not run
    natively on Windows. This middleware keeps exit statuses fresh whenever
    the API receives traffic, while the management command/cron job remains
    the primary background mechanism on Linux servers.
    """

    _lock = threading.Lock()
    _last_run = 0.0

    def __init__(self, get_response):
        self.get_response = get_response
        self.interval = getattr(
            settings,
            "EXIT_AUTO_CLOSE_REQUEST_THROTTLE_SECONDS",
            15,
        )

    def __call__(self, request):
        self._close_expired_exits_if_due()
        return self.get_response(request)

    def _close_expired_exits_if_due(self):
        now = time.monotonic()
        if now - self.__class__._last_run < self.interval:
            return

        if not self.__class__._lock.acquire(blocking=False):
            return

        try:
            now = time.monotonic()
            if now - self.__class__._last_run < self.interval:
                return

            from exit.utils import close_expired_pending_exits

            close_expired_pending_exits()
            self.__class__._last_run = now
        except Exception:
            # Never fail an API request because the maintenance fallback failed.
            pass
        finally:
            self.__class__._lock.release()
