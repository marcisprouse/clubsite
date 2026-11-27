from django.http import HttpResponse
from django.views.decorators.http import require_safe


@require_safe
def robots_txt(request):
    return HttpResponse(
        "User-agent: *\n"
        "Disallow: /schedule/calendar/daily/\n"
        "Disallow: /schedule/calendar/week/\n"
        "Disallow: /accounts/signin\n",
        content_type="text/plain; charset=utf-8",
    )
