import json
from base64 import b64decode
from datetime import timedelta

from django.conf import settings
from django.core.files.base import ContentFile
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from PIL import Image

from gogo.images import web_photo
from leads.models import Lead
from leads.service import came_in

from .booking import BookingError, booked_per_day, create_booking, get_settings, phone, price_tiers, text
from .google import GoogleError, google_person
from .models import Booking, CalendarDay, Customer, Guest, KidsMenuItem, RentalPhoto, TentPackage

BOOKINGS_PER_HOUR = 100  # for all visitors together: a stop for junk
LOGINS_PER_HOUR = 200
ID_FILE_MAX = 5 * 1024 * 1024
BUSY = "Many requests are coming in right now. Please try again later, or call us."


def problem(message, status=400, **extra):
    return JsonResponse({"error": message, **extra}, status=status)


def read_json(request):
    try:
        data = json.loads(request.body)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


@require_GET
def rental(request):
    """Everything the rental page shows: prices, calendar, packages, photos, kids menu and UPI."""
    rules = get_settings()
    today = timezone.localdate()
    menu = {meal: [] for meal in KidsMenuItem.Meal.values}
    for item in KidsMenuItem.objects.filter(is_active=True):
        menu[item.meal].append([item.name, "veg" if item.is_veg else "nonveg"])
    return JsonResponse({
        "pricing": {"gstPct": float(rules.gst_percent), "tiers": price_tiers()},
        "calendar": {
            "dailyCapacity": rules.daily_capacity,
            "weekdayMode": rules.weekday_mode,
            "weekdayMinGroup": rules.weekday_min_group,
            "overrides": {day.date.isoformat(): day.status for day in CalendarDay.objects.filter(date__gte=today)},
            "booked": {day.isoformat(): n for day, n in booked_per_day(trip_date__gte=today).items()},
        },
        "packages": {p.persons: {"name": p.name, "desc": p.description} for p in TentPackage.objects.all()},
        "photos": [
            {
                "src": request.build_absolute_uri(p.image.url),
                "thumb": request.build_absolute_uri(p.thumb.url),
                "alt": p.caption,
                "focus": f"50% {p.focus}%",
            }
            for p in RentalPhoto.objects.filter(is_active=True)
        ],
        "kidsMenu": menu,
        "googleClientId": settings.GOOGLE_CLIENT_ID,
        "payment": {"upiId": rules.upi_id, "qr": request.build_absolute_uri(rules.qr_code.url) if rules.qr_code else ""},
    })


@csrf_exempt  # the POST views are called by the website's server, without cookies
@require_POST
def bookings(request):
    data = read_json(request)
    if data is None:
        return problem("The booking could not be read.")
    if Booking.objects.filter(created_at__gte=timezone.now() - timedelta(hours=1)).count() >= BOOKINGS_PER_HOUR:
        return problem(BUSY, 429)
    try:
        booking, is_new = create_booking(data)
    except BookingError as error:
        return problem(str(error), code=error.code)
    leader = booking.guests.get(is_leader=True)
    return JsonResponse({"number": booking.number, "key": booking.key, "leaderIdKey": leader.key}, status=201 if is_new else 200)


@require_GET
def booking(request, key):
    """The state of a booking, for the browser that made it."""
    found = Booking.objects.filter(key=key).first()
    if not found:
        return problem("This booking is no longer here.", 404)
    return JsonResponse({"number": found.number, "status": found.status, "tripDate": found.trip_date.isoformat()})


@csrf_exempt
@require_POST
def customers(request):
    """A login (login: true; google: access token for a login with Google) or a changed profile on the rental page."""
    data = read_json(request) or {}
    number, name, email = phone(data, "phone"), text(data, "name", 80), text(data, "email", 120)
    login = data.get("login") is True
    customer = google_id = None
    if data.get("google"):
        try:
            google = google_person(text(data, "google", 4000))
        except GoogleError as error:
            return problem(str(error))
        google_id = google["id"]
        customer = Customer.objects.filter(google_id=google_id).first()
        name = name or (customer.name if customer else google["name"][:80])
        email = email or (customer and customer.email) or google["email"][:120]
    # Google does not tell the mobile number: it comes with the first booking or a changed profile
    if not name or (number or not google_id) and len(number) != 10:
        return problem("Please enter your name and 10-digit mobile number.")
    same_number = Customer.objects.filter(phone=number).first() if number else None
    if same_number and same_number != customer:
        if customer:  # this Google account now belongs to the customer with that number
            same_number.login_count += customer.login_count
            customer.delete()
        customer = same_number
    if not customer:
        if Customer.objects.filter(first_login__gte=timezone.now() - timedelta(hours=1)).count() >= LOGINS_PER_HOUR:
            return problem(BUSY, 429)
        customer = Customer(login_count=0)
    customer.name, customer.email = name, email
    customer.phone = number or customer.phone
    customer.google_id = google_id or customer.google_id
    if login:
        customer.login_count += 1
        customer.last_login = timezone.now()
    customer.save()
    came_in(Lead.Source.LOGIN, name=customer.name, phone=customer.phone or "", email=customer.email)
    return JsonResponse({"name": customer.name, "phone": customer.phone or "", "email": customer.email})


def id_file(data_url):
    """The uploaded photo (made web-size, without its GPS data) or PDF. Raises ValueError with a message."""
    try:
        content = b64decode(str(data_url).partition(",")[2], validate=True)
    except ValueError as error:
        raise ValueError("This file could not be read. Please try another one.") from error
    if len(content) > ID_FILE_MAX:
        raise ValueError("This file is over 5 MB. Choose a smaller one.")
    if content.startswith(b"%PDF-"):
        return ContentFile(content, name="id.pdf")
    try:
        return web_photo(ContentFile(content, name="id.jpg"), 1600)
    except (OSError, SyntaxError, Image.DecompressionBombError) as error:
        raise ValueError("This file could not be read. Please try another one.") from error


@csrf_exempt
@require_http_methods(["GET", "POST"])
def guest_id(request, key):
    """A camper's own ID link: who it is for (GET), and the upload itself (POST)."""
    guest = Guest.objects.select_related("booking").filter(key=key).first()
    if not guest or guest.booking.status == Booking.Status.CANCELLED:
        return problem("This link does not work any more.", 404)
    if request.method == "POST":
        data = read_json(request) or {}
        if not data.get("front"):
            return problem("Please add a photo of the front side of your Aadhaar card.")
        try:
            front = id_file(data["front"])
            back = id_file(data["back"]) if data.get("back") else None
        except ValueError as error:
            return problem(str(error))
        guest.delete_id_files()  # a new upload replaces the old one
        guest.id_front.save(front.name, front, save=False)
        if back:
            guest.id_back.save(back.name, back, save=False)
        guest.id_uploaded_at = timezone.now()
        guest.save()
    return JsonResponse({
        "name": str(guest),
        "booking": guest.booking.number,
        "tripDate": guest.booking.trip_date.isoformat(),
        "uploaded": guest.id_uploaded_at is not None,
    })
