from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from pages.models import Feature, visible_features
from schedule.models import Calendar, Event, Rule


class OngoingTests(TestCase):
    def test_rollover_and_cancellation(self):
        start = timezone.localtime().replace(microsecond=0) + timedelta(days=1)
        event = Event.objects.create(calendar=Calendar.objects.create(name="Club", slug="club"),
                                     title="Tacos", start=start, end=start + timedelta(hours=1),
                                     rule=Rule.objects.create(name="Weekly", frequency="WEEKLY"),
                                     end_recurring_period=start + timedelta(days=17))
        flyer = Feature.objects.create(title="Tacos", slug="tacos", ongoing=True, rolling_rsvp=True,
                                       status="published", publish=start-timedelta(days=2),
                                       expire=start+timedelta(days=18), is_landscape=False, feature_location="Club",
                                       description="[RSVP Here](/activity/respond/123)")
        flyer.activities.add(event)
        first = event._create_occurrence(start)
        first.rsvp = True
        first.save()
        self.assertEqual(visible_features()[0].signup.pk, first.pk)
        first.cancel()
        upcoming = visible_features()[0]
        self.assertEqual(upcoming.next_date.start, start + timedelta(days=7))
        self.assertFalse(upcoming.rsvp_url)
        self.assertNotIn("respond", upcoming.resolved_description)
        second = event._create_occurrence(start + timedelta(days=7))
        second.rsvp = True
        second.save()
        self.assertEqual(visible_features()[0].signup.pk, second.pk)
        self.assertIsNone(flyer.prepare_display(start + timedelta(days=16)).next_date)
