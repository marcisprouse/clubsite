import io
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.db import OperationalError
from django.test import SimpleTestCase, override_settings

from clubsite.alert_filters import ThrottleDatabaseConnectionEmails


class RobotsTests(SimpleTestCase):
    def test_robots_rules_cover_daily_and_weekly_calendar_and_signin(self):
        response = self.client.get("/robots.txt")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Content-Type"], "text/plain; charset=utf-8")
        self.assertEqual(
            response.content.decode(),
            "User-agent: *\n"
            "Disallow: /schedule/calendar/daily/\n"
            "Disallow: /schedule/calendar/week/\n"
            "Disallow: /accounts/signin\n",
        )


@override_settings(DEBUG=False)
class DatabaseAlertTests(SimpleTestCase):
    def test_repeat_connection_errors_are_logged_without_repeat_email(self):
        handlers = {handler.name: handler for handler in logging.getLogger("django").handlers}
        logger = logging.getLogger("django.request")
        output = io.StringIO()

        with TemporaryDirectory() as directory, patch.object(
            ThrottleDatabaseConnectionEmails, "state_directory", Path(directory)
        ), patch.object(handlers["mail_admins"], "send_mail") as send_mail, patch.object(
            handlers["production_errors"], "stream", output
        ), patch("clubsite.alert_filters.time", side_effect=[1000, 1100, 1300]):
            connection_error = "remaining connection slots are reserved"
            self.log_error(logger, connection_error)
            self.assertEqual(send_mail.call_count, 1)
            self.log_error(logger, connection_error)
            self.assertEqual(send_mail.call_count, 1)
            self.log_error(logger, "could not connect to server")
            self.assertEqual(send_mail.call_count, 2)
            self.log_error(logger, connection_error)
            self.assertEqual(send_mail.call_count, 3)

        self.assertEqual(output.getvalue().count(connection_error), 3)

    @staticmethod
    def log_error(logger, message):
        try:
            raise OperationalError(message)
        except OperationalError:
            logger.exception("Database request failed")
