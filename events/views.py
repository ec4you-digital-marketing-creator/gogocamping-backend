from django.http import JsonResponse
from django.views.decorators.http import require_GET

from .models import Event


@require_GET
def events(request):
    """The published events, in the form public/events/events-data.js works with."""
    return JsonResponse({"events": [
        {
            "id": event.slug, "slug": event.slug, "name": event.name, "category": event.category, "status": event.status,
            "startDate": event.start_date.isoformat(), "endDate": (event.end_date or event.start_date).isoformat(),
            "booking": event.button, "seats": event.seats, "booked": event.booked,
            "tagline": event.tagline, "description": event.description,
            "highlights": [line.strip() for line in event.highlights.splitlines() if line.strip()],
            "image": request.build_absolute_uri(event.own_photo.url) if event.own_photo else f"assests/figma/{event.picture}.jpg",
        }
        for event in Event.objects.filter(status=Event.Status.PUBLISHED)
    ]})
