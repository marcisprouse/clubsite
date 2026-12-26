from datetime import datetime, time, timedelta

from django import forms
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
import pytz

from schedule.models import Calendar, Event, Occurrence, Rule
from schedule.validators import RSVP_MARKDOWN_LINK_PATTERN, validate_rsvp_link_format

ARIZONA = pytz.timezone("America/Phoenix")


def local(day, clock=time.min):
    return ARIZONA.localize(datetime.combine(day, clock))


class ActivityForm(forms.Form):
    title = forms.CharField(label="Activity name", max_length=255)
    description = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 3}),
                                  validators=[validate_rsvp_link_format])
    day = forms.DateField(label="Date", widget=forms.DateInput(attrs={"type": "date"}))
    start = forms.TimeField(label="Start time", input_formats=["%H:%M", "%H:%M:%S"],
                            widget=forms.TimeInput(format="%H:%M", attrs={"type": "time"}))
    end = forms.TimeField(label="End time", input_formats=["%H:%M", "%H:%M:%S"],
                          widget=forms.TimeInput(format="%H:%M", attrs={"type": "time"}))
    repeats = forms.ModelChoiceField(queryset=Rule.objects.all(), required=False,
                                     label="Does it repeat?", empty_label="Once only")
    until = forms.DateField(label="Repeat through", required=False,
                            widget=forms.DateInput(attrs={"type": "date"}))
    rsvp = forms.BooleanField(label="Request RSVPs", required=False)
    bring = forms.BooleanField(label="Ask attendees to bring something", required=False)
    need_volunteers = forms.BooleanField(label="Request volunteers", required=False)
    listed = forms.BooleanField(label="Show on the Activity List", required=False, initial=True)

    def __init__(self, *args, editing=False, **kwargs):
        super().__init__(*args, **kwargs)
        if editing:
            del self.fields["repeats"], self.fields["until"]
        else:
            seen = set()
            ids = []
            for rule in Rule.objects.order_by("name", "pk"):
                key = (rule.name.strip(), rule.frequency, rule.params)
                if key not in seen:
                    ids.append(rule.pk)
                    seen.add(key)
            self.fields["repeats"].queryset = Rule.objects.filter(pk__in=ids).order_by("name")
            self.fields["repeats"].label_from_instance = lambda rule: rule.name

    def clean(self):
        data = super().clean()
        if self.errors:
            return data
        if data["bring"] and not data["rsvp"]:
            self.add_error("bring", "Select Request RSVPs to collect what people will bring.")
            return data
        if data["end"] <= data["start"]:
            raise ValidationError("Choose an end time after the start time.")
        self.event = Event(title=data["title"], description=data["description"],
                           start=local(data["day"], data["start"]), end=local(data["day"], data["end"]),
                           rule=data.get("repeats"), exclude=not data["listed"])
        self.dates = [self.event.start]
        if self.event.rule:
            if not data["until"] or data["until"] < data["day"]:
                raise ValidationError("Choose a repeat end date on or after the first date.")
            self.event.end_recurring_period = local(data["until"], time.max)
            rule = self.event.get_rrule_object(ARIZONA)
            self.dates = []
            for stamp in rule:
                if len(self.dates) >= 500:
                    raise ValidationError("Choose a shorter period of up to 500 dates.")
                self.dates.append(ARIZONA.localize(stamp))
            if not self.dates or self.dates[0] != self.event.start:
                raise ValidationError("Choose a first date that matches the repeat pattern.")
        return data

    def apply_to(self, item):
        item.title = self.event.title
        item.description = self.event.description
        item.exclude = self.event.exclude
        for field in ("rsvp", "bring", "need_volunteers"):
            setattr(item, field, self.cleaned_data[field])
        item.save()


def upcoming(day, query):
    start = local(day)
    end = start + timedelta(days=56)
    events = Event.objects.filter(start__lt=end).filter(
        Q(end__gt=start) | Q(rule__isnull=False, end_recurring_period__isnull=True)
        | Q(end_recurring_period__gte=start) | Q(occurrence__start__range=(start, end))
    ).distinct().select_related("rule").prefetch_related("occurrence_set")
    rows = []
    for event in events:
        for item in event.get_occurrences(start, end, clear_prefetch=False):
            if query.casefold() in item.title.casefold() and start <= item.start < end:
                original = timezone.localtime(item.original_start, ARIZONA)
                finish = timezone.localtime(item.original_end, ARIZONA)
                item.key = f"{event.pk}/{original.isoformat()}/{finish.isoformat()}/{item.pk or 0}"
                rows.append(item)
    return sorted(rows, key=lambda item: item.start)


def save_dates(items):
    # Serialize changes even for dates generated on demand.
    parents = Event.objects.select_for_update().filter(pk__in={i.event_id for i in items})
    locked = {event.pk: event for event in parents.order_by("pk")}
    result = []
    for item in items:
        event = locked.get(item.event_id)
        if not event:
            raise ValidationError("The schedule changed. Refresh and try again.")
        saved = list(event.occurrence_set.select_for_update().filter(
            Q(original_start=item.original_start, original_end=item.original_end) |
            Q(start=item.start)))
        if len(saved) > 1 or (saved and saved[0].pk != item.pk) or (not saved and item.pk):
            raise ValidationError("Overlapping or changed dates need review. Refresh the list.")
        if saved:
            current = saved[0]
            if current.updated_on != item.updated_on:
                raise ValidationError("This date changed. Refresh the list.")
        else:
            current = item
            current.save()
        result.append(current)
    return result


@staff_member_required
def manage_calendar(request):
    params = request.GET
    query = params.get("q", "").strip()
    try:
        day = datetime.strptime(params.get("day", ""), "%Y-%m-%d").date()
        day + timedelta(days=56)
    except (ValueError, OverflowError):
        day = timezone.localdate()
    rows = upcoming(day, query)
    selected = request.POST.getlist("dates")
    chosen = [item for item in rows if item.key in selected]
    action = request.POST.get("action")
    if action == "select":
        # Return to the full list with the remaining review boxes checked.
        action = None
    form = None
    error = ""
    with transaction.atomic():
        try:
            if action and (len(chosen) != len(selected) or (action != "add" and not chosen)):
                raise ValidationError("Select the dates again from the current list.")
            if action in ("cancel", "restore"):
                for item in save_dates(chosen):
                    item.cancelled = action == "cancel"
                    item.save(update_fields=["cancelled", "updated_on"])
                messages.success(request, f"{len(chosen)} dates updated.")
                return redirect(request.get_full_path())
            if action in ("edit", "copy", "add"):
                if action != "add" and len(chosen) != 1:
                    raise ValidationError("Choose one date to edit or copy.")
                source = chosen[0] if action != "add" else None
                initial = {}
                if source:
                    start = timezone.localtime(source.start)
                    description = source.description
                    if action == "copy":
                        description = RSVP_MARKDOWN_LINK_PATTERN.sub("", description)
                    initial = dict(title=source.title, description=description,
                                   day=start.date(), start=start.time(), end=timezone.localtime(source.end).time(),
                                   listed=not source.exclude, rsvp=source.rsvp, bring=source.bring,
                                   need_volunteers=source.need_volunteers)
                form = ActivityForm(request.POST if "submit_activity" in request.POST else None,
                                    initial=initial, editing=action == "edit")
                if form.is_valid() and request.POST.get("submit_activity") == "save":
                    event = form.event
                    if action == "edit":
                        item = save_dates(chosen)[0]
                        if item.start != event.start or item.end != event.end:
                            if not request.POST.get("reschedule"):
                                raise ValidationError("Confirm rescheduling to keep signups, or use Copy as new.")
                            if any(other.event_id == item.event_id and other.original_start != item.original_start
                                   and other.start == event.start for other in upcoming(event.start.date(), "")):
                                raise ValidationError("That date and time already belong to this activity.")
                        item.start, item.end = event.start, event.end
                        if request.POST.get("series") and item.event.rule_id:
                            if source.start != event.start or source.end != event.end:
                                raise ValidationError("Reschedule one date at a time.")
                            parent = item.event
                            future = parent.occurrence_set.filter(start__gte=item.start)
                            for field in ("title", "description", "exclude"):
                                old = getattr(source, field)
                                new = getattr(event, field)
                                if old == new:
                                    continue
                                future.filter(**{field: old}).update(
                                    **{field: new, "updated_on": timezone.now()})
                            changes = {field: form.cleaned_data[field] for field in
                                       ("rsvp", "bring", "need_volunteers")
                                       if form.cleaned_data[field] != getattr(source, field)}
                            if changes:
                                future.update(**changes, updated_on=timezone.now())
                            messages.success(request, f"Updated details across {future.count()} saved dates.")
                            return redirect("manage_calendar")
                        else:
                            form.apply_to(item)
                    else:
                        calendars = Calendar.objects.select_for_update()
                        event.calendar = calendars.get(pk=source.event.calendar_id) if source else calendars.get()
                        event.creator = request.user
                        if Event.objects.filter(calendar=event.calendar, title__iexact=event.title,
                                                start=event.start).exists():
                            raise ValidationError("This activity already starts at that time.")
                        event.save()
                        for stamp in form.dates:
                            form.apply_to(event._create_occurrence(stamp))
                    messages.success(request, f"Saved {event.title} for {len(form.dates)} date(s).")
                    return redirect("manage_calendar")
        except ValidationError as exc:
            transaction.set_rollback(True)
            error = " ".join(exc.messages)
    return render(request, "schedule/manage.html", dict(rows=rows, day=day, query=query,
                  form=form, action=action, chosen=chosen, selected=selected, error=error))
