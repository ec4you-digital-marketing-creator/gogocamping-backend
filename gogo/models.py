import secrets

from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from .images import is_new_upload, web_photo


class Testimonial(models.Model):
    """One slide of "Words carried home" on the website's home page."""

    class Color(models.TextChoices):
        GREEN = "green", "Green"
        RUST = "rust", "Rust"
        OLIVE = "olive", "Olive"

    # The slide has a fixed height, so the quote length is limited to what fits.
    quote = models.TextField(max_length=140, help_text="Without quotation marks. At most 140 characters, so it fits the slide.")
    name = models.CharField(max_length=40, help_text='For example "Karthik & family"')
    place = models.CharField(max_length=40, blank=True, help_text='City or group, for example "Chennai"')
    stay = models.CharField(max_length=40, blank=True, help_text='For example "Astro night" or "Two nights"')
    visited = models.CharField("month of visit", max_length=30, blank=True, help_text='For example "December 2025"')
    photo = models.ImageField(upload_to="testimonials/", blank=True, help_text="Optional. Without a photo, the first letter of the name is shown in a circle.")
    color = models.CharField("circle colour", max_length=10, choices=Color.choices, default=Color.GREEN, help_text="Used when there is no photo.")
    order = models.PositiveSmallIntegerField(default=0, help_text="Smaller numbers come first.")
    is_active = models.BooleanField("show on website", default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return f"{self.name} · {self.place}" if self.place else self.name


class GalleryPhoto(models.Model):
    """A photo on the website's Gallery page."""

    class Category(models.TextChoices):
        SKY = "sky", "Under the stars"
        CAMP = "camp", "Camp life"
        WATER = "water", "On the water"
        HILLS = "hills", "The hills"
        WILD = "wild", "Neighbours"

    image = models.ImageField("photo", upload_to="gallery/", help_text="JPG or PNG. Large photos are made web-size automatically.")
    # The small copy shown in the grid; made from the photo in save()
    thumb = models.ImageField(upload_to="gallery/", editable=False, width_field="thumb_width", height_field="thumb_height")
    thumb_width = models.PositiveIntegerField(editable=False, default=0)
    thumb_height = models.PositiveIntegerField(editable=False, default=0)
    caption = models.CharField(max_length=80, help_text='Shown on the photo, for example "Sunset from camp"')
    category = models.CharField(max_length=10, choices=Category.choices, default=Category.CAMP)
    order = models.PositiveSmallIntegerField(default=0, help_text="Smaller numbers come first.")
    is_active = models.BooleanField("show on website", default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return self.caption

    def save(self, *args, **kwargs):
        if is_new_upload(self.image) and not is_new_upload(self.thumb):
            original = self.image.file
            self.thumb = web_photo(original, 640, "-sm")
            self.image = web_photo(original, 1600)
        super().save(*args, **kwargs)


def not_a_page_address(slug):
    if slug == "write":
        raise ValidationError('"write" is the address of the "Write your own note" page. Choose another one.')


class BlogPost(models.Model):
    """An article on the Blogs page (Field notes), with its own page at /blogs/<slug>/."""

    class Section(models.TextChoices):
        FEATURED = "featured", "Big note at the top"
        PLACE = "place", "Places worth the drive"
        NOTE = "note", "Leaf through the notes"

    title = models.CharField(max_length=120)
    slug = models.SlugField("page address", max_length=80, unique=True, validators=[not_a_page_address], help_text="The end of the link: /blogs/page-address/. Do not change it after the post is shared.")
    section = models.CharField(max_length=10, choices=Section.choices, default=Section.PLACE, help_text="Where it is shown on the Blogs page. The top has room for one post: a new one there replaces the old one, so move the old one to another section.")
    label = models.CharField(max_length=60, help_text='Small line above the title, for example "Trek · Jawadhu". Notes labelled "Under the stars" or "Good to know" are found by those filter buttons.')
    summary = models.TextField(max_length=400, help_text="Shown on the card and at the start of the article.")
    image = models.ImageField("photo", upload_to="blogs/", help_text="JPG or PNG. Large photos are made web-size automatically.")
    image_alt = models.CharField("photo description", max_length=120, help_text="What the photo shows, for screen readers and Google.")
    body = models.TextField("article", help_text='Leave an empty line between paragraphs. Start a line with "## " for a heading, "- " for a list item, or "> " for a handwritten line.')
    date = models.DateField(null=True, blank=True)
    time = models.TimeField(null=True, blank=True)
    read_minutes = models.PositiveSmallIntegerField("minutes to read", default=2)
    order = models.PositiveSmallIntegerField(default=0, help_text="Smaller numbers come first.")
    is_active = models.BooleanField("show on website", default=True)

    link_text = models.CharField(max_length=50, blank=True, help_text='Text of the link on the card. Empty: "Read the story" or "Read the note".')
    photo_tag = models.CharField(max_length=40, blank=True, help_text='Paper tag on the photo, for example "KULLAR / NEAR POLUR". Not used in "Leaf through the notes".')
    photo_caption = models.CharField(max_length=90, blank=True, help_text="Line under the photo of the big note at the top.")
    photo_note = models.TextField("handwriting on photo", max_length=60, blank=True, help_text='Two short lines, only in "Leaf through the notes".')
    short_title = models.CharField(max_length=60, blank=True, help_text='Used in the "Next note" link. Empty: the full title.')
    next_post = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="+", help_text='The "Next note" at the end of the article. Empty: the next one by order.')

    press_url = models.URLField("link", max_length=300, blank=True)
    press_source = models.CharField("source", max_length=90, blank=True, help_text='For example "As featured in The New Indian Express · 29 Aug 2020"')
    press_title = models.CharField("headline", max_length=120, blank=True)
    press_text = models.CharField("text", max_length=160, blank=True)

    class Meta:
        ordering = ["order", "-id"]  # new posts (order 0) come first

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        if is_new_upload(self.image):
            self.image = web_photo(self.image.file, 1600)
        super().save(*args, **kwargs)


class PackingCard(models.Model):
    """The "Good to know" card on the Blogs page (there is one)."""

    title = models.CharField(max_length=80)
    items = models.TextField("list", help_text="One item per line. The first two are shown ticked.")
    handwriting = models.CharField(max_length=40, blank=True)
    date = models.DateField()
    read_minutes = models.PositiveSmallIntegerField("minutes to read")

    class Meta:
        verbose_name = verbose_name_plural = '"Good to know" card'

    def __str__(self):
        return self.title


def new_key():
    return secrets.token_urlsafe(16)


class CamperNote(models.Model):
    """A note written by a camper on the "Write your own note" page (/blogs/write/)."""

    class Sticker(models.TextChoices):
        """The hand-drawn stickers; the drawings are in the website's public/camper-notes.js."""

        TENT = "tent", "Tent"
        CAMPFIRE = "campfire", "Campfire"
        TELESCOPE = "telescope", "Telescope"
        STARS = "stars", "Moon and stars"
        HILLS = "hills", "Hills"
        BIRDS = "birds", "Birds"
        CHAI = "chai", "Chai"
        TREE = "tree", "Tree"
        LEAF = "leaf", "Leaf"
        BUTTERFLY = "butterfly", "Butterfly"
        SUN = "sun", "Sunrise"

    name = models.CharField(max_length=40, blank=True)
    place = models.CharField("where / when", max_length=40, blank=True)
    headline = models.CharField("one-line note", max_length=80)
    story = models.TextField(max_length=600, blank=True)
    sticker = models.CharField(max_length=12, choices=Sticker.choices, blank=True)
    sticker_2 = models.CharField("second sticker", max_length=12, choices=Sticker.choices, blank=True)
    sticker_3 = models.CharField("third sticker", max_length=12, choices=Sticker.choices, blank=True)
    # Where the camper dragged the stickers: [x, y] in percent for each one; empty = lined up at the top right
    sticker_places = models.JSONField(default=list, blank=True, editable=False)
    sticker_text = models.CharField("handwriting", max_length=30, blank=True, help_text="A few words beside the stickers.")
    created_at = models.DateTimeField("written", default=timezone.now, editable=False)
    received_at = models.DateTimeField(auto_now_add=True)
    is_active = models.BooleanField("show on website", default=True)
    # Known only to the writer's browser, so that only the writer can edit the note
    key = models.CharField(max_length=32, unique=True, default=new_key, editable=False)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "camper's note"

    def __str__(self):
        return self.headline

    @property
    def stickers(self):
        return [sticker for sticker in [self.sticker, self.sticker_2, self.sticker_3] if sticker]

    @stickers.setter
    def stickers(self, names):
        self.sticker, self.sticker_2, self.sticker_3 = [*names, "", "", ""][:3]
