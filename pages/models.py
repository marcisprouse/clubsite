import re

from django.db import models
from django.urls import reverse
from django.utils import timezone
from schedule.validators import RSVP_MARKDOWN_LINK_PATTERN
# Create your models here.



class PublishedManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(status='published')



class Feature(models.Model):
    STATUS_CHOICES = (
        ('draft', 'Draft'),
        ('published', 'Published'),
    )
    title = models.CharField(max_length=250, help_text="What is the title of your Featured activity?")
    slug = models.SlugField(max_length=250,
                            unique_for_date='publish', help_text="This field automatically populates as you type in the title. It's needed to distinguish it from other featured FLYERS.")
    description = models.TextField(blank=True, null=True, help_text="Add information that is not already on the flyer. To make a link, use [text](full website address) with no space between the brackets and parentheses. For a direct RSVP link, select an RSVP occurrence below. To link to the general RSVP list instead, copy and paste: [RSVP Here](https://www.coyotelakesrecreationclub.org/activity/respond)")
    rsvp_occurrence = models.ForeignKey(
        'schedule.Occurrence',
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='features',
        limit_choices_to={'rsvp': True},
        help_text="Optional: select the saved occurrence for this featured event. The site will create the correct direct RSVP link automatically.",
    )
    feature_day_time = models.DateTimeField(default=timezone.now, help_text="This is the date/time of the actual activity...not the day you want it published")
    feature_location = models.CharField(max_length=250, blank=True, default=None, help_text="If you put something here, it will appear on the site. You can leave it blank if it's at the Club.")
    featured_flyer = models.FileField(upload_to='pages/images/feature', blank=True, null=True, help_text="Convert your .doc Flyer File to a .jpg. There are online tools to do this.  One of them is https://cloudconvert.com/docx-to-jpg")
    is_landscape = models.BooleanField()
    publish = models.DateTimeField(default=timezone.now, help_text="When do you want this flyer to appear on the site? If you are featuring more than one flyer on the homepage, the date that is closest to 'now' will appear first on the page.")
    expire = models.DateTimeField(default=timezone.now, help_text="Put in the day/time you would like for this feature FLYER to expire (no longer show up on the site).")
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)
    status = models.CharField(max_length=10,
                              choices=STATUS_CHOICES,
                              default='draft', help_text="If set to Draft, the feature FLYER will NEVER appear. If set to Published, the feature FLYER will appear between the set Publish and Expire dates.")

    ongoing = models.BooleanField("Ongoing activity", default=False,
        help_text="Use the calendar for upcoming dates and signups. Expire is the last day to promote this activity.")
    activities = models.ManyToManyField("schedule.Event", blank=True, related_name="ongoing_features",
        help_text="Choose the calendar activities covered by this flyer.")
    schedule_only = models.BooleanField("Show the schedule only", default=False,
        help_text="Show a calendar link instead of a single date for drop-in activities.")
    rolling_rsvp = models.BooleanField("Use the next date’s RSVP list", default=False,
        help_text="Show RSVP coming soon until that date accepts signups.")
    objects = models.Manager() # The default manager.
    published = PublishedManager() # Our custom manager.

    class Meta:
        ordering = ('feature_day_time',)

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse('pages:feature_details', args=[self.pk])

    def prepare_display(self, now):
        if not self.ongoing:
            return self
        self.next_date = None
        for event in self.activities.all():
            for item in event.get_occurrences(timezone.localtime(now), timezone.localtime(self.expire),
                                              clear_prefetch=False):
                if item.cancelled or item.end <= now or item.start >= self.expire:
                    continue
                if self.next_date is None or item.start < self.next_date.start:
                    self.next_date = item
        return self

    @property
    def signup(self):
        if not self.ongoing:
            return self.rsvp_occurrence
        item = getattr(self, "next_date", None)
        if self.rolling_rsvp and item and item.pk and item.rsvp and not item.cancelled:
            return item

    @property
    def rsvp_url(self):
        if not self.signup:
            return ''
        return reverse('pages:rsvp_detail', args=[self.signup.pk])

    @property
    def resolved_description(self):
        """Point legacy general RSVP links at this Feature's occurrence."""
        if self.ongoing:
            return RSVP_MARKDOWN_LINK_PATTERN.sub("", self.description or "")
        if not self.description or not self.rsvp_occurrence_id:
            return self.description

        generic_rsvp_url = re.compile(
            r'((?:https?://(?:www\.)?coyotelakesrecreationclub\.org)?'
            r'/activity/respond)/?(?=[)\s]|$)',
            flags=re.IGNORECASE,
        )
        return generic_rsvp_url.sub(
            lambda match: match.group(1).rstrip('/') + '/{}'.format(self.rsvp_occurrence_id),
            self.description,
        )

    @property
    def description_has_rsvp_link(self):
        return bool(
            self.signup
            and self.rsvp_url in (self.resolved_description or '')
        )


def visible_features():
    now = timezone.now()
    features = Feature.published.filter(publish__lt=now, expire__gt=now).select_related(
        "rsvp_occurrence").prefetch_related("activities__rule", "activities__occurrence_set")
    active = [f.prepare_display(now) for f in features]
    return sorted((f for f in active if not f.ongoing or f.next_date),
                  key=lambda f: f.next_date.start if f.ongoing else f.feature_day_time)


class Alert(models.Model):
    STATUS_CHOICES = (
        ('draft', 'Draft'),
        ('published', 'Published'),
    )
    COLOR_CHOICES = (
        ('primary', 'Sky Blue'),
        ('secondary', 'Gray'),
        ('success', 'Green'),
        ('danger', 'Reddish-Pink'),
        ('warning', 'Yellow'),
        ('info', 'Light Blue'),
        ('light', 'White'),
        ('dark', 'Dark Gray')
    )
    title = models.CharField(max_length=250, help_text="You can say, 'Alert', 'Important', 'Important Pool Information', etc.")
    slug = models.SlugField(max_length=250,
                            unique_for_date='publish', help_text="This field automatically populates as you type in the title. It's needed to distinguish it from other alerts.")
    text = models.TextField(blank=True, null=True, help_text="Just enter text you want in the alert. To make a link use this format: [text](full website address) NO SPACE BETWEEN BRACKETS AND PARENTHESIS - Example for email contact: [Email Bill Ross](mailto:listmanager@cylrc.org).  **text** will show up as bold type.")
    publish = models.DateTimeField(default=timezone.now, help_text="When do you want the alert to appear? If you are featuring more than one Alert on the homepage, the date that is closest to 'now' will appear first on the page.")
    expire = models.DateTimeField(default=timezone.now, help_text="Put in the day/time you would like for this alert to expire (no longer show up on the site).")
    alert_color = models.CharField(max_length=10,
                              choices=COLOR_CHOICES,
                              default='danger', help_text="This is the color the box and fill around your alert will be.  It defaults to Reddish-Pink.")
    created = models.DateTimeField(auto_now_add=True, help_text="You don't need to do anything here. It's automatic.")
    updated = models.DateTimeField(auto_now=True, help_text="You don't need to do anything here. It's automatic.")
    status = models.CharField(max_length=10,
                              choices=STATUS_CHOICES,
                              default='draft', help_text="If set to Draft, the alert will NEVER appear. If set to Published, the alert will appear between the set Publish and Expire dates.")
    objects = models.Manager() # The default manager.
    published = PublishedManager() # Our custom manager.

    class Meta:
        ordering = ('-publish',)

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse('pages:alert_detail',
                       args=[self.publish.year,
                             self.publish.month,
                             self.publish.day, self.slug])


class ActivityBulletinBoard(models.Model):
    STATUS_CHOICES = (
        ('draft', 'Draft'),
        ('published', 'Published'),
    )
    COLOR_CHOICES = (
        ('primary', 'Sky Blue'),
        ('secondary', 'Gray'),
        ('success', 'Green'),
        ('danger', 'Reddish-Pink'),
        ('warning', 'Yellow'),
        ('info', 'Light Blue'),
        ('light', 'White'),
        ('dark', 'Dark Gray')
    )
    title = models.CharField(max_length=250, help_text="You can say, 'Leaders Required', 'Important', 'Yard Sale Help Needed', etc.")
    slug = models.SlugField(max_length=250,
                            unique_for_date='publish', help_text="This field automatically populates as you type in the title of your pinned note. It's needed to distinguish it from other pinned notes.")
    text = models.TextField(blank=True, null=True, help_text="Just enter text you want in the pinned note. To make a link use this format: [text](full website address) NO SPACE BETWEEN BRACKETS AND PARENTHESIS - Example for email contact: [Email Monica Hall](mailto:rlmhall2@gmail.com).  **text** will show up as bold type.")
    publish = models.DateTimeField(default=timezone.now, help_text="When do you want the pinned note to appear? If you are featuring more than one pinned note on the activity page, the date that is closest to 'now' will appear first on the page.")
    expire = models.DateTimeField(default=timezone.now, help_text="Put in the day/time you would like for this pinned note to expire (no longer show up on the site).")
    paper_color = models.CharField(max_length=10,
                              choices=COLOR_CHOICES,
                              default='danger', help_text="This is the color of the paper your pinned note will be.  It defaults to Reddish-Pink.")
    created = models.DateTimeField(auto_now_add=True, help_text="You don't need to do anything here. It's automatic.")
    updated = models.DateTimeField(auto_now=True, help_text="You don't need to do anything here. It's automatic.")
    status = models.CharField(max_length=10,
                              choices=STATUS_CHOICES,
                              default='draft', help_text="If set to Draft, the pinned note will NEVER appear. If set to Published, the pinned note will appear between the set Publish and Expire dates.")
    objects = models.Manager() # The default manager.
    published = PublishedManager() # Our custom manager.

    class Meta:
        ordering = ('-publish',)

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse('pages:bulletin_detail',
                       args=[self.publish.year,
                             self.publish.month,
                             self.publish.day, self.slug])

