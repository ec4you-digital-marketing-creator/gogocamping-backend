from django.contrib import admin
from django.utils import timezone
from django.utils.html import format_html
from django.utils.text import slugify

from .models import BlogPost, CamperNote, GalleryPhoto, PackingCard, Testimonial


def preview(url):
    return format_html('<img src="{}" alt="" style="height:64px;width:86px;object-fit:cover;border-radius:6px">', url)


@admin.register(Testimonial)
class TestimonialAdmin(admin.ModelAdmin):
    list_display = ["name", "place", "quote", "order", "is_active"]
    list_editable = ["order", "is_active"]
    list_filter = ["is_active"]
    search_fields = ["name", "place", "quote"]


@admin.register(GalleryPhoto)
class GalleryPhotoAdmin(admin.ModelAdmin):
    list_display = ["photo", "caption", "category", "order", "is_active"]
    list_display_links = ["photo", "caption"]
    list_editable = ["category", "order", "is_active"]
    list_filter = ["category", "is_active"]
    search_fields = ["caption"]

    @admin.display(description="photo")
    def photo(self, obj):
        return preview(obj.thumb.url) if obj.thumb else "-"


def free_slug(title):
    """The page address made from the title, for example "a-night-by-the-lake"."""
    base = slugify(title)[:70].strip("-") or "note"
    slug, number = base, 2
    while slug == "write" or BlogPost.objects.filter(slug=slug).exists():  # "write" is the "Write your own note" page
        slug, number = f"{base}-{number}", number + 1
    return slug


@admin.register(BlogPost)
class BlogPostAdmin(admin.ModelAdmin):
    list_display = ["photo", "title", "section", "order", "is_active"]
    list_display_links = ["photo", "title"]
    list_editable = ["section", "order", "is_active"]
    list_filter = ["section", "is_active"]
    search_fields = ["title", "summary", "body"]
    # The other fields are filled in save_model()
    fieldsets = [
        (None, {"fields": ["title", "section", "label", "summary", "image", "body", "is_active"]}),
        ("Small extras (optional)", {"fields": ["link_text", "photo_tag"]}),
        ("News article about it (optional)", {"fields": ["press_url", "press_source", "press_title", "press_text"]}),
    ]

    def save_model(self, request, obj, form, change):
        changed = form.changed_data
        if not change:
            obj.slug = free_slug(obj.title)
            obj.date = timezone.localdate()
        if not change or "body" in changed:
            obj.read_minutes = max(1, round(len(obj.body.split()) / 200))
        # Texts that belonged to the old photo or title
        if "image" in changed:
            obj.image_alt = obj.title
            obj.photo_caption = ""
        if "title" in changed:
            obj.short_title = ""
        # The top has room for one: the post that was just put there
        if "section" in changed and obj.section == BlogPost.Section.FEATURED and "order" not in changed:
            BlogPost.objects.filter(section=obj.section, order=0).exclude(pk=obj.pk).update(order=1)
            obj.order = 0
        super().save_model(request, obj, form, change)

    @admin.display(description="photo")
    def photo(self, obj):
        return preview(obj.image.url) if obj.image else "-"


@admin.register(PackingCard)
class PackingCardAdmin(admin.ModelAdmin):
    """There is one card in the design: it is changed, not added or removed."""

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CamperNote)
class CamperNoteAdmin(admin.ModelAdmin):
    """Notes come from the website; here they are checked, hidden or deleted."""

    list_display = ["headline", "name", "place", "sticker", "created_at", "is_active"]
    list_editable = ["is_active"]
    list_filter = ["is_active", "created_at"]
    search_fields = ["headline", "story", "name", "place"]
    readonly_fields = ["created_at"]

    def has_add_permission(self, request):
        return False
