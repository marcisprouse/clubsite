from datetime import date
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import RequestFactory, TestCase
from django.urls import reverse

from schedule.manager import manage_calendar, upcoming
from schedule.models import Calendar, Rule, Occurrence, Memberrsvp


class ManagerTests(TestCase):
    def test_staff_page(self):
        from types import SimpleNamespace
        request = RequestFactory().get(self.url)
        request.user = SimpleNamespace(username="staff", is_authenticated=True, is_active=True, is_staff=True)
        request.user.my_profile = SimpleNamespace(
            member_coyote_lakes_qualifying_address=SimpleNamespace(certificate_number=1))
        self.assertContains(manage_calendar(request), "Find dates")
        self.post(**self.data)
        keys = [item.key for item in upcoming(date(2027, 1, 14), "")]
        for count in (1, 2):
            review = RequestFactory().post(self.url, {"action": "review", "dates": keys[:count]})
            review.user = request.user
            response = manage_calendar(review)
            self.assertContains(response, 'name="dates"', count=count)
            self.assertContains(response, 'checked>', count=count)
            self.assertContains(response, "Change selected dates")
        change = RequestFactory().post(self.url, {"action": "select", "dates": keys[:1]})
        change.user = request.user
        self.assertContains(manage_calendar(change), 'name="dates"', count=3)
        self.assertFalse(Occurrence.objects.filter(cancelled=True).exists())
        invalid = RequestFactory().post(self.url, {"action": "review", "dates": ["stale"]})
        invalid.user = request.user
        self.assertContains(manage_calendar(invalid), "Select the dates again")
        request = RequestFactory().post(self.url, dict(self.data, submit_activity="preview"),
                                        **{"HTTP_HOST": "testserver"})
        request.user = SimpleNamespace(username="staff", is_authenticated=True, is_active=True, is_staff=True,
                                       my_profile=SimpleNamespace(member_coyote_lakes_qualifying_address=SimpleNamespace(certificate_number=1)))
        self.assertContains(manage_calendar(request), "Review 3 dates")

    def setUp(self):
        self.user = User.objects.create(username="staff", is_staff=True)
        Calendar.objects.create(name="Club", slug="coyote-lakes-recreation-club")
        rule = Rule.objects.create(name="Weekly", frequency="WEEKLY")
        self.data = dict(action="add", title="Mahjong", day="2027-01-14", start="17:00",
                         end="18:00", repeats=rule.pk, until="2027-01-28", rsvp="on",
                         listed="on", submit_activity="save")
        self.url = reverse("manage_calendar") + "?day=2027-01-14"

    def post(self, **data):
        request = RequestFactory().post(self.url, data)
        request.user = self.user
        with patch("schedule.manager.messages.success"), patch("schedule.manager.render", return_value=None) as render:
            response = manage_calendar(request)
        if response is None:
            context = render.call_args.args[2]
            self.fail(str(context["form"].errors) + context["error"])
        self.assertEqual(response.status_code, 302)

    def test_signup_history_and_exceptions(self):
        self.post(**self.data)
        rows = upcoming(date(2027, 1, 14), "")
        self.assertEqual(len(rows), 3)
        self.assertIn("Jan 14, 2027 5:00 p.m.", str(rows[0]))
        Memberrsvp.objects.create(owner=self.user, occurrence=rows[0], attending=True)
        self.post(action="cancel", dates=[rows[0].key, rows[1].key])
        self.assertEqual([i.cancelled for i in upcoming(date(2027, 1, 14), "")],
                         [True, True, False])
        self.post(action="restore", dates=[rows[0].key])
        self.post(**dict(self.data, action="copy", dates=[rows[0].key], day="2027-02-04",
                         repeats="", until=""))
        self.assertEqual(Occurrence.objects.count(), 4)
        self.assertFalse(Occurrence.objects.latest("pk").memberrsvp_set.exists())
        self.post(**dict(self.data, action="edit", dates=[rows[0].key], day="2027-01-15",
                         reschedule="on"))
        self.assertEqual(Memberrsvp.objects.get().occurrence.start.day, 16)
        self.post(**dict(self.data, action="edit", dates=[rows[1].key], day="2027-01-21",
                         series="on", title="Evening Mahjong"))
        self.assertEqual(Occurrence.objects.filter(title="Evening Mahjong").count(), 2)
