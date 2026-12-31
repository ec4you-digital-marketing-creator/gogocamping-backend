import secrets

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.utils import timezone

from gogo.images import is_new_upload, web_photo


def new_key():
    return secrets.token_urlsafe(16)


def new_number():
    """For example "GOGO-2026-48213"; the website shows it with a # in front."""
    while True:
        number = f"GOGO-{timezone.localdate().year}-{secrets.randbelow(90000) + 10000}"
        if not Booking.objects.filter(number=number).exists():
            return number


# ---------- What the rental page shows ----------


class RentalSettings(models.Model):
    """GST, calendar rules and UPI payment (there is one)."""

    class WeekdayMode(models.TextChoices):
        OPEN = "open", "Open to everyone"
        MIN = "min", "Only groups of the size below, or bigger"
        BLOCKED = "blocked", "Closed"

    gst_percent = models.DecimalField("GST %", max_digits=4, decimal_places=1, default=18, validators=[MinValueValidator(0), MaxValueValidator(50)], help_text="Already included in the prices; used to show the GST part.")
    daily_capacity = models.PositiveSmallIntegerField("campers per day", default=50, validators=[MinValueValidator(1)], help_text='A day with this many campers shows "Closed".')
    weekday_mode = models.CharField("Monday to Friday", max_length=8, choices=WeekdayMode.choices, default=WeekdayMode.OPEN)
    weekday_min_group = models.PositiveSmallIntegerField("smallest weekday group", default=25, validators=[MinValueValidator(1)])
    upi_id = models.CharField("UPI ID", max_length=80, default="gogocamping@upi")
    qr_code = models.ImageField("payment QR code", upload_to="rental/", blank=True, help_text="Must be for the same UPI ID. Empty: the QR picture that is on the website now.")

    class Meta:
        verbose_name = verbose_name_plural = "settings: GST, calendar rules, UPI"

    def __str__(self):
        return "Settings"


class PriceTier(models.Model):
    """Price per person for a group size; it counts up to where the next one starts."""

    from_people = models.PositiveSmallIntegerField("from (people)", unique=True, validators=[MinValueValidator(1)])
    rate = models.PositiveIntegerField("price per person (₹)", validators=[MinValueValidator(1)], help_text="Inclusive of GST.")

    class Meta:
        ordering = ["from_people"]
        verbose_name = "price per person"
        verbose_name_plural = "prices per person"

    def __str__(self):
        return f"{self.from_people}+ people: ₹{self.rate}"


class TentPackage(models.Model):
    """Title and text of the four packages. The price comes from the prices per person."""

    persons = models.PositiveSmallIntegerField("people", unique=True, editable=False)
    name = models.CharField(max_length=60)
    description = models.CharField(max_length=200)

    class Meta:
        ordering = ["persons"]

    def __str__(self):
        return self.name


class RentalPhoto(models.Model):
    """The photos at the top left of the rental page."""

    image = models.ImageField("photo", upload_to="rental/")
    thumb = models.ImageField(upload_to="rental/", editable=False)
    caption = models.CharField("what is in the photo", max_length=140)
    focus = models.PositiveSmallIntegerField("keep in view (%)", default=50, validators=[MaxValueValidator(100)], help_text="Which part stays visible when the photo is cropped: 0 = top, 50 = middle, 100 = bottom.")
    order = models.PositiveSmallIntegerField(default=100, help_text="Smaller numbers come first.")
    is_active = models.BooleanField("show on website", default=True)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return self.caption

    def save(self, *args, **kwargs):
        if is_new_upload(self.image) and not is_new_upload(self.thumb):  # the import brings its own thumb
            source = self.image.file
            self.thumb = web_photo(source, 400, "-sm")
            self.image = web_photo(source, 1600)
        super().save(*args, **kwargs)


class CalendarDay(models.Model):
    """A date that does not follow the normal calendar rules."""

    class Status(models.TextChoices):
        BLOCKED = "blocked", "Closed"
        OPEN = "open", "Open (weekday rule does not count)"

    date = models.DateField(unique=True)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.BLOCKED)
    note = models.CharField(max_length=100, blank=True, help_text="Only for the team, for example the reason.")

    class Meta:
        ordering = ["date"]
        verbose_name = "special date"

    def __str__(self):
        return f"{self.date:%d %b %Y}: {self.get_status_display()}"


class KidsMenuItem(models.Model):
    """Food that can be ticked for a child under 4."""

    class Meal(models.TextChoices):
        MORNING = "morning", "Morning"
        AFTERNOON = "afternoon", "Afternoon"
        EVENING = "evening", "Evening"

    meal = models.CharField(max_length=10, choices=Meal.choices)
    name = models.CharField(max_length=60)
    is_veg = models.BooleanField("veg", default=True)
    order = models.PositiveSmallIntegerField(default=100, help_text="Smaller numbers come first.")
    is_active = models.BooleanField("show on website", default=True)

    class Meta:
        ordering = ["order", "id"]
        constraints = [models.UniqueConstraint(fields=["meal", "name"], name="kids_menu_item_once_per_meal")]

    def __str__(self):
        return self.name


# ---------- What comes in from the rental page ----------


class Customer(models.Model):
    """Someone who logged in on the rental page. There is no OTP yet, so the details are not verified; google_id is."""

    phone = models.CharField(max_length=10, unique=True, null=True, blank=True)  # empty: Google login, until the first booking
    name = models.CharField(max_length=80)
    email = models.CharField(max_length=120, blank=True)
    google_id = models.CharField(max_length=64, blank=True, db_index=True, editable=False)
    first_login = models.DateTimeField(auto_now_add=True)
    last_login = models.DateTimeField(default=timezone.now)
    login_count = models.PositiveIntegerField("logins", default=1)

    class Meta:
        ordering = ["-last_login"]

    def __str__(self):
        return self.name


class Booking(models.Model):
    class Status(models.TextChoices):
        CONFIRMED = "Confirmed", "Confirmed"
        COMPLETED = "Completed", "Completed"
        CANCELLED = "Cancelled", "Cancelled"

    class Payment(models.TextChoices):
        UNCHECKED = "unchecked", "To be checked"
        RECEIVED = "received", "Received"
        NOT_RECEIVED = "not_received", "Not received"

    number = models.CharField("booking number", max_length=20, unique=True, editable=False)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.CONFIRMED, help_text="A cancelled booking gives its places in the calendar back.")
    trip_date = models.DateField("check-in", db_index=True)
    camper_count = models.PositiveSmallIntegerField("campers")
    package_name = models.CharField("package", max_length=60)

    lead_name = models.CharField("team leader", max_length=80)
    phone = models.CharField(max_length=10, blank=True)
    alt_phone = models.CharField("alternate phone", max_length=10, blank=True)
    email = models.CharField(max_length=120, blank=True)
    state = models.CharField("state (GST invoice)", max_length=40, blank=True)
    whatsapp_updates = models.BooleanField("wants WhatsApp updates", default=False)

    veg_meals = models.PositiveSmallIntegerField(default=0)
    non_veg_meals = models.PositiveSmallIntegerField(default=0)
    events = models.CharField("events and activities", max_length=500, blank=True)
    picked_events = models.ManyToManyField("events.Event", blank=True, editable=False)  # for the spots left of an event

    rate = models.PositiveIntegerField("price per person")
    gst_percent = models.DecimalField("GST %", max_digits=4, decimal_places=1)
    gst_amount = models.PositiveIntegerField("GST included")
    total = models.PositiveIntegerField()
    payment_method = models.CharField(max_length=30, blank=True)
    payment_status = models.CharField("payment", max_length=12, choices=Payment.choices, default=Payment.UNCHECKED, help_text="The website cannot see whether the money came in: check it in the bank / UPI app and set it here.")

    policy_accepted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField("booked", auto_now_add=True, db_index=True)
    team_note = models.TextField("note for the team", blank=True)
    assigned_to = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    # Known only to the browser that booked
    key = models.CharField(max_length=32, unique=True, default=new_key, editable=False)
    # Sent by the browser: the same request twice (bad connection, double click) stays one booking
    request_id = models.CharField(max_length=64, unique=True, editable=False)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.number} · {self.lead_name}"


class IdStorage(FileSystemStorage):
    """ID photos are kept outside media/, so they have no web address; only the admin can open them."""

    @property
    def base_location(self):
        return settings.PRIVATE_ROOT

    @property
    def location(self):
        return str(settings.PRIVATE_ROOT)

    def url(self, name):
        raise ValueError("ID photos have no public address.")


class Guest(models.Model):
    """The team leader and every other camper of a booking, each with an own link to upload the ID."""

    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name="guests")
    number = models.PositiveSmallIntegerField("camper no.")  # 0 = a team leader who is not camping
    is_leader = models.BooleanField("team leader", default=False)
    name = models.CharField(max_length=80, blank=True)
    age = models.PositiveSmallIntegerField(null=True, blank=True)
    phone = models.CharField(max_length=10, blank=True)
    aadhaar_last4 = models.CharField("Aadhaar, last 4", max_length=4, blank=True)
    id_front = models.FileField(upload_to="ids/", storage=IdStorage(), blank=True)
    id_back = models.FileField(upload_to="ids/", storage=IdStorage(), blank=True)
    id_uploaded_at = models.DateTimeField(null=True, blank=True)
    key = models.CharField(max_length=32, unique=True, default=new_key, editable=False)

    class Meta:
        ordering = ["number", "id"]
        verbose_name = "camper"
        constraints = [models.UniqueConstraint(fields=["booking", "number"], name="guest_number_once_per_booking")]

    def __str__(self):
        return self.name or f"Camper {self.number}"

    def delete_id_files(self):
        for file in [self.id_front, self.id_back]:
            if file:
                file.delete(save=False)
        self.id_uploaded_at = None


@receiver(post_delete, sender=Guest)
def delete_guest_files(instance, **kwargs):
    instance.delete_id_files()


class Child(models.Model):
    """A child under 4: free and not counted as a camper."""

    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name="children")
    date_of_birth = models.DateField()
    morning = models.CharField(max_length=500)
    afternoon = models.CharField(max_length=500)
    evening = models.CharField(max_length=500)

    class Meta:
        ordering = ["id"]
        verbose_name = "child under 4"
        verbose_name_plural = "children under 4"

    def __str__(self):
        return f"Born {self.date_of_birth:%d %b %Y}"
