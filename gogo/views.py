import json
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods

from .models import BlogPost, CamperNote, GalleryPhoto, PackingCard, Testimonial


@require_GET
def testimonials(request):
    """Testimonials shown on the home page, in order."""
    items = [
        {
            "id": t.id,
            "quote": t.quote,
            "name": t.name,
            "place": t.place,
            "stay": t.stay,
            "visited": t.visited,
            "photo": request.build_absolute_uri(t.photo.url) if t.photo else "",
            "color": t.color,
        }
        for t in Testimonial.objects.filter(is_active=True)
    ]
    return JsonResponse({"testimonials": items})


@require_GET
def gallery(request):
    """Photos of the Gallery page, in order."""
    items = [
        {
            "id": p.id,
            "image": request.build_absolute_uri(p.image.url),
            "thumb": request.build_absolute_uri(p.thumb.url),
            "width": p.thumb_width,
            "height": p.thumb_height,
            "caption": p.caption,
            "category": p.category,
        }
        for p in GalleryPhoto.objects.filter(is_active=True)
    ]
    return JsonResponse({"photos": items})


def day(date):
    return date.strftime("%d %b %Y") if date else ""


@require_GET
def blogs(request):
    """Everything on the Blogs page: the articles and the "Good to know" card."""
    posts = [
        {
            "slug": p.slug,
            "section": p.section,
            "title": p.title,
            "short_title": p.short_title or p.title,
            "label": p.label,
            "summary": p.summary,
            "image": request.build_absolute_uri(p.image.url),
            "image_alt": p.image_alt,
            "body": p.body,
            "date": day(p.date),
            "time": p.time.strftime("%I:%M %p") if p.time else "",
            "read_minutes": p.read_minutes,
            "link_text": p.link_text,
            "photo_tag": p.photo_tag,
            "photo_caption": p.photo_caption,
            "photo_note": p.photo_note,
            "next": p.next_post.slug if p.next_post else "",
            "press": {"url": p.press_url, "source": p.press_source, "title": p.press_title, "text": p.press_text} if p.press_url else None,
        }
        for p in BlogPost.objects.filter(is_active=True).select_related("next_post")
    ]
    card = PackingCard.objects.first()
    packing = card and {
        "title": card.title,
        "items": [line.strip() for line in card.items.splitlines() if line.strip()],
        "handwriting": card.handwriting,
        "date": day(card.date),
        "read_minutes": card.read_minutes,
    }
    return JsonResponse({"posts": posts, "packing": packing})


NOTES_ON_PAGE = 30
NOTES_PER_HOUR = 60  # from everybody together, so that a robot cannot fill the site


def note_json(note):
    return {
        "id": note.id,
        "name": note.name,
        "place": note.place,
        "headline": note.headline,
        "story": note.story,
        "stickers": note.stickers,
        "stickerPlaces": note.sticker_places,
        "stickerText": note.sticker_text,
        "createdAt": note.created_at.isoformat(),
    }


def sticker_places(places, count):
    """The places as whole percentages, or [] (lined up) when they do not fit the stickers."""
    try:
        places = [[min(100, max(0, round(x))), min(100, max(0, round(y)))] for x, y in places or []]
    except (TypeError, ValueError, OverflowError):
        return []
    return places if len(places) == count else []


def fill_note(note, request):
    """Puts what the camper wrote into the note and saves it. Raises ValueError with a message for the camper."""
    try:
        data = json.loads(request.body)
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise ValueError("The note could not be read.")
    for field in ["name", "place", "headline", "story"]:
        setattr(note, field, str(data.get(field) or "").strip())
    stickers = data.get("stickers") or []
    if not isinstance(stickers, list) or len(stickers) > 3:
        raise ValueError("Please choose up to 3 stickers.")
    note.stickers = [str(sticker) for sticker in stickers]
    note.sticker_places = sticker_places(data.get("stickerPlaces"), len(note.stickers))
    note.sticker_text = str(data.get("stickerText") or "").strip()
    try:
        note.full_clean()
    except ValidationError as error:
        raise ValueError("Please write your one-line note." if not note.headline else " ".join(error.messages)) from error

    written = parse_datetime(str(data.get("createdAt") or "")) if not note.pk else None
    if written and timezone.is_aware(written) and written < timezone.now():
        note.created_at = written  # written earlier and kept in the camper's browser until now
    note.save()


@csrf_exempt  # called by the website's server, without cookies
@require_http_methods(["GET", "POST"])
def camper_notes(request):
    """GET: the newest notes. POST: a new note; the answer has the key with which it can be edited."""
    if request.method == "GET":
        notes = CamperNote.objects.filter(is_active=True)[:NOTES_ON_PAGE]
        return JsonResponse({"notes": [note_json(note) for note in notes]})
    if CamperNote.objects.filter(received_at__gte=timezone.now() - timedelta(hours=1)).count() >= NOTES_PER_HOUR:
        return JsonResponse({"error": "Many notes are coming in right now. Please try again later."}, status=429)
    note = CamperNote()
    try:
        fill_note(note, request)
    except ValueError as error:
        return JsonResponse({"error": str(error)}, status=400)
    return JsonResponse({"note": note_json(note), "key": note.key}, status=201)


@csrf_exempt
@require_http_methods(["GET", "POST"])
def camper_note(request, key):
    """The writer's own note: read it (GET) or save changes (POST)."""
    note = CamperNote.objects.filter(key=key).first()
    if not note:
        return JsonResponse({"error": "This note is no longer here."}, status=404)
    if request.method == "POST":
        try:
            fill_note(note, request)
        except ValueError as error:
            return JsonResponse({"error": str(error)}, status=400)
    return JsonResponse({"note": note_json(note)})
