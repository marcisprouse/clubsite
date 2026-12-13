from datetime import timedelta
from unittest.mock import patch

from captcha.models import CaptchaStore
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .forms import MembershipApplicationForm
from .models import MembershipApplication
from .views import MembershipApplicationCreateView


class MembershipApplicationTests(TestCase):
    def submit_application(self, minutes_since_opening):
        opened_at = timezone.now() - timedelta(minutes=minutes_since_opening)
        with patch("captcha.models.timezone.now", return_value=opened_at):
            key = CaptchaStore.generate_key()
        challenge = CaptchaStore.objects.get(hashkey=key)

        with patch.object(MembershipApplicationForm, "_check_akismet"):
            return self.client.post(
                reverse("membership_application"),
                {
                    "deed_owner_names": "Test Applicant",
                    "address": "123 Example Street",
                    "phone_1": "555-0100",
                    "badge_1_name": "Test Applicant",
                    "badge_1_email": "applicant@example.com",
                    "captcha_0": key,
                    "captcha_1": challenge.response,
                },
            )

    def test_application_accepts_a_correct_code_after_twenty_minutes(self):
        with patch.object(MembershipApplicationCreateView, "_send_board_notification") as notify:
            response = self.submit_application(minutes_since_opening=20)

        self.assertRedirects(response, reverse("membership_application_sent"), fetch_redirect_response=False)
        self.assertTrue(MembershipApplication.objects.filter(deed_owner_names="Test Applicant").exists())
        notify.assert_called_once()

    def test_expired_code_explains_how_to_retry_and_preserves_entries(self):
        response = self.submit_application(minutes_since_opening=31)

        self.assertContains(response, "Your application hasn’t been submitted yet.")
        self.assertContains(response, "The code was incorrect or expired.")
        self.assertContains(response, 'value="Test Applicant"')
        self.assertContains(response, "A new verification image is shown below.")
        self.assertFalse(MembershipApplication.objects.exists())
