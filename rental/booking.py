"""The rules of a booking. The website shows the same rules, but only what is checked here counts."""
import re
from datetime import date

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime

from events.models import Event
from leads import service as leads

from .models import Booking, CalendarDay, Child, Guest, KidsMenuItem, PriceTier, RentalSettings, TentPackage, new_number

MAX_CAMPERS = 500
MAX_CHILDREN = 10
PAYMENT_METHODS = ["UPI QR Code", "UPI App", "Card / ATM"]
ADDED_BY_TEAM = "Added by the team"


class BookingError(Exception):
    """A message for the visitor; `code` tells the website which part to open: date, food, kids, price or other."""

    def __init__(self, message, code="other"):
        super().__init__(message)
        self.code = code


def get_settings():
    return RentalSettings.objects.get_or_create(pk=1)[0]


def price_tiers():
    """[{min, max, rate}], the way the website uses them. The first one always starts at 1 person."""
    tiers = list(PriceTier.objects.all())
    return [
        {
            "min": tier.from_people if i else 1,
            "max": tiers[i + 1].from_people - 1 if i + 1 < len(tiers) else None,
            "rate": tier.rate,
        }
        for i, tier in enumerate(tiers)
    ]


def rate_for(campers):
    for tier in reversed(price_tiers()):
        if campers >= tier["min"]:
            return tier["rate"]
    raise BookingError("Booking is not possible right now. Please call us.")


def booked_per_day(**filters):
    """{date: campers} of all bookings that are not cancelled."""
    rows = Booking.objects.exclude(status=Booking.Status.CANCELLED).filter(**filters).order_by().values("trip_date")
    return {row["trip_date"]: row["n"] for row in rows.annotate(n=Sum("camper_count"))}


def check_day(day, campers, rules):
    if day < timezone.localdate():
        raise BookingError("This date has passed. Please choose another date.", "date")
    special = CalendarDay.objects.filter(date=day).values_list("status", flat=True).first()
    if special == CalendarDay.Status.BLOCKED:
        raise BookingError("This day is closed. Please choose another date.", "date")
    left = rules.daily_capacity - booked_per_day(trip_date=day).get(day, 0)
    if left <= 0:
        raise BookingError("This day was just fully booked. Please choose another date.", "date")
    if day.weekday() < 5 and special != CalendarDay.Status.OPEN:
        if rules.weekday_mode == RentalSettings.WeekdayMode.BLOCKED:
            raise BookingError("Weekdays are closed. Please choose another date.", "date")
        if rules.weekday_mode == RentalSettings.WeekdayMode.MIN and campers < rules.weekday_min_group:
            raise BookingError(f"Weekdays are only for groups of {rules.weekday_min_group}+ campers.", "date")
    if campers > left:
        raise BookingError(f"Only {left} spot{'' if left == 1 else 's'} left on this day. Please choose another date.", "date")


def text(data, field, max_length):
    value = data.get(field)
    return " ".join(str(value).split())[:max_length] if isinstance(value, (str, int)) else ""


def phone(data, field):
    """The last 10 digits, so "+91 98765 43210" is fine too."""
    return re.sub(r"[^0-9]", "", text(data, field, 30))[-10:]


def number(data, field):
    value = data.get(field)
    return value if type(value) is int and value >= 0 else 0


def a_list(data, field, most):
    value = data.get(field) or []
    if not isinstance(value, list) or len(value) > most:
        raise BookingError("The booking could not be read.")
    return value


def age_on(born, day):
    return day.year - born.year - ((day.month, day.day) < (born.month, born.day))


def read_children(data, day):
    children = []
    for n, row in enumerate(a_list(data, "children", MAX_CHILDREN), start=1):
        row = row if isinstance(row, dict) else {}
        born = read_date(row.get("dob"))
        if not born or born > timezone.localdate():
            raise BookingError(f"Please check the date of birth of child {n}.", "kids")
        if age_on(born, day) >= 4:
            raise BookingError(f"Child {n} is 4 or older on the check-in date. Please book them as a camper.", "kids")
        menu = row.get("menu") if isinstance(row.get("menu"), dict) else {}
        meals = {}
        for meal in KidsMenuItem.Meal.values:
            chosen = menu.get(meal)
            meals[meal] = ", ".join(str(item) for item in chosen)[:500] if isinstance(chosen, list) else ""
            if not meals[meal]:
                raise BookingError(f"Choose the kids menu for child {n}.", "kids")
        children.append(Child(date_of_birth=born, **meals))
    return children


def read_date(value) -> date | None:
    try:
        return parse_date(str(value or ""))
    except ValueError:
        return None


def read_guests(data, campers, lead_name, lead_phone):
    camping = data.get("leaderIsCamper") is not False
    aadhaar = text(data, "aadhaarLast4", 4)
    leader = Guest(number=1 if camping else 0, is_leader=True, name=lead_name, phone=lead_phone, aadhaar_last4=aadhaar if re.fullmatch("[0-9]{4}", aadhaar) else "")
    rows = a_list(data, "campers", MAX_CAMPERS)
    guests = [leader]
    for i in range(campers - 1 if camping else campers):
        row = rows[i] if i < len(rows) and isinstance(rows[i], dict) else {}
        age = text(row, "age", 3)
        guests.append(Guest(
            number=i + (2 if camping else 1), name=text(row, "name", 80), phone=phone(row, "phone"),
            age=int(age) if re.fullmatch("[0-9]{1,3}", age) else None,
        ))
    return guests


def read_events(names, campers):
    """The Book Now events among the picked names, checked for free spots."""
    events = list(Event.objects.filter(name__in=names, status=Event.Status.PUBLISHED, button=Event.Button.BOOK))
    for event in events:
        if campers > event.seats_left:
            raise BookingError(f"Only {event.seats_left} spots left for {event.name}. Please call us.")
    return events


@transaction.atomic
def create_booking(data):
    """Saves a booking sent by the website: (booking, True), or (the earlier booking, False) for a repeated request."""
    request_id = text(data, "requestId", 64)
    if len(request_id) < 16:
        raise BookingError("The booking could not be read.")
    rules = get_settings()
    # One booking at a time from here on: two groups cannot get the same last places
    RentalSettings.objects.filter(pk=rules.pk).update(daily_capacity=rules.daily_capacity)
    earlier = Booking.objects.filter(request_id=request_id).first()
    if earlier:
        return earlier, False

    campers = number(data, "camperCount")
    if not 1 <= campers <= MAX_CAMPERS:
        raise BookingError("Please choose the number of campers.")
    day = read_date(data.get("tripDate"))
    if not day:
        raise BookingError("Please choose a check-in date.", "date")
    check_day(day, campers, rules)
    veg, non_veg = number(data, "vegCount"), number(data, "nonVegCount")
    if veg + non_veg != campers:
        raise BookingError("Choose a Veg or Non-Veg meal for every camper.", "food")
    children = read_children(data, day)
    names = [str(name) for name in a_list(data, "events", 50)]
    events = read_events(names, campers)
    lead_name = text(data, "leadName", 80)
    if not lead_name:
        raise BookingError("Please enter the team leader's name.")

    rate = rate_for(campers)
    total = rate * campers
    if number(data, "total") != total:
        raise BookingError("The price has just changed. Please check the new total.", "price")
    try:
        policy = parse_datetime(text(data, "policyAcceptedAt", 40))
    except ValueError:
        policy = None
    package = TentPackage.objects.filter(persons=campers).first()
    method = text(data, "paymentMethod", 30)

    booking = Booking.objects.create(
        number=new_number(), request_id=request_id, trip_date=day, camper_count=campers,
        package_name=package.name if package else f"{campers} Person Camping Tent",
        lead_name=lead_name, phone=phone(data, "phone"), alt_phone=phone(data, "altPhone"), email=text(data, "email", 120),
        state=text(data, "state", 40), whatsapp_updates=data.get("whatsappUpdates") is True,
        veg_meals=veg, non_veg_meals=non_veg,
        events=", ".join(names)[:500],
        rate=rate, gst_percent=rules.gst_percent, gst_amount=total - round(total / (1 + float(rules.gst_percent) / 100)), total=total,
        payment_method=method if method in [*PAYMENT_METHODS, ADDED_BY_TEAM] else "",
        policy_accepted_at=policy if policy and timezone.is_aware(policy) else None,
    )
    guests = read_guests(data, campers, lead_name, booking.phone)
    for row in [*guests, *children]:
        row.booking = booking
    Guest.objects.bulk_create(guests)
    Child.objects.bulk_create(children)
    booking.picked_events.set(events)
    leads.booked(booking.phone, booking.email)
    return booking, True
