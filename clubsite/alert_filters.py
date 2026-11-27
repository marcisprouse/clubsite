import fcntl
import logging
from pathlib import Path
from time import time

from django.db import OperationalError


class ThrottleDatabaseConnectionEmails(logging.Filter):
    """Allow one connection-limit email per five minutes across local workers."""

    interval_seconds = 300
    state_directory = Path.home() / ".clubsite-alerts"

    def filter(self, record):
        if not record.exc_info:
            return True
        error = record.exc_info[1]
        if not isinstance(error, OperationalError):
            return True
        if (
            getattr(error.__cause__, "pgcode", None) != "53300"
            and "remaining connection slots are reserved" not in str(error)
            and "too many clients already" not in str(error)
        ):
            return True

        try:
            self.state_directory.mkdir(mode=0o700, exist_ok=True)
            with (self.state_directory / "database-connections").open("a+") as state:
                fcntl.flock(state, fcntl.LOCK_EX)
                now = time()
                state.seek(0)
                last_alert = state.read().strip()
                if last_alert and 0 <= now - float(last_alert) < self.interval_seconds:
                    return False
                state.seek(0)
                state.truncate()
                state.write(str(now))
        except (OSError, ValueError):
            # Keep emergency email working if the shared state is unavailable.
            return True
        return True
