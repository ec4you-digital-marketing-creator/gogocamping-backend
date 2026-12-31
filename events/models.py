from django.db import models
from django.db.models import Sum
from django.utils.text import slugify

from gogo.images import is_new_upload, web_photo

# Pictures that are on the website already (gogo_camping/public/)
PICTURES = [
    ("gal-telescope", "Telescope"), ("sky", "Night sky"), ("gal-bikers", "Bikers"), ("act-campfire", "Campfire"),
    ("gal-tent-sunset", "Tent at sunset"), ("hero-bg", "Camp view"), ("act-kayak", "Kayak"), ("gal-field", "Field"),
    ("food-table", "Food"), ("act-birding", "Bird watching"), ("gal-boat", "Boat"), ("gal-lilies", "Lilies"),
]


class Event(models.Model):
    """An event on /events/, with its own page /events/<slug>/."""

    class Category(models.TextChoices):
        ASTRO = "Astro"
        BIKER = "Biker"
        MUSIC = "Music"
        WORKSHOP = "Workshop"
        OTHER = "Other"

    class Status(models.TextChoices):
        PUBLISHED = "Published"
        DRAFT = "Draft"

    class Button(models.TextChoices):
        FREE = "free", "Free Event"
        SOON = "soon", "Coming Soon"
        BOOK = "book", "Book Now"

    name = models.CharField(max_length=80)
    slug = models.SlugField("page address", max_length=70, unique=True, editable=False)
    category = models.CharField(max_length=10, choices=Category.choices, default=Category.ASTRO)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PUBLISHED, help_text="A draft is not on the website.")
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True, help_text="Empty: the same day.")
    button = models.CharField(max_length=4, choices=Button.choices, default=Button.FREE, help_text="Free Event: nothing to book. Coming Soon: booking opens later. Book Now: added to a camping booking.")
    seats = models.PositiveSmallIntegerField("total spots", default=0, help_text="Not needed for a free event.")
    tagline = models.CharField("short line", max_length=140, blank=True)
    description = models.TextField("details", blank=True)
    highlights = models.TextField(blank=True, help_text="One per line.")
    picture = models.CharField(max_length=20, choices=PICTURES, default=PICTURES[0][0])
    own_photo = models.ImageField("or your own photo", upload_to="events/", blank=True, help_text="Used instead of the picture above.")

    class Meta:
        ordering = ["start_date", "id"]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name)[:60].strip("-") or "event"
            slug, number = base, 2
            while slug == "event" or Event.objects.filter(slug=slug).exists():  # /events/event/ is the page behind all of them
                slug, number = f"{base}-{number}", number + 1
            self.slug = slug
        if is_new_upload(self.own_photo):
            self.own_photo = web_photo(self.own_photo.file, 1600)
        super().save(*args, **kwargs)

    @property
    def booked(self):
        """Campers of the bookings that picked this event."""
        return self.booking_set.exclude(status="Cancelled").aggregate(n=Sum("camper_count"))["n"] or 0

    @property
    def seats_left(self):
        return max(0, self.seats - self.booked)
