from datetime import date, time
from io import BytesIO
from tempfile import TemporaryDirectory

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from .models import BlogPost, CamperNote, GalleryPhoto, PackingCard, Testimonial


class TestimonialApiTests(TestCase):
    def get(self):
        response = self.client.get(reverse("testimonials"))
        self.assertEqual(response.status_code, 200)
        return response.json()["testimonials"]

    def test_starts_with_the_four_website_testimonials(self):
        self.assertEqual([t["name"] for t in self.get()], ["Ananya R.", "Karthik & family", "Rahul", "Sneha & Arun"])

    def test_hidden_ones_are_left_out_and_order_is_kept(self):
        Testimonial.objects.filter(name="Rahul").update(is_active=False)
        Testimonial.objects.create(quote="First!", name="Zed", order=0)
        self.assertEqual([t["name"] for t in self.get()], ["Zed", "Ananya R.", "Karthik & family", "Sneha & Arun"])

    def test_read_only(self):
        self.assertEqual(self.client.post(reverse("testimonials")).status_code, 405)


def upload(width, height, name="photo.png", exif=None):
    out = BytesIO()
    Image.new("RGB", (width, height), "green").save(out, "JPEG" if exif else "PNG", **({"exif": exif} if exif else {}))
    return SimpleUploadedFile(name, out.getvalue())


class PhotoTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        media = override_settings(MEDIA_ROOT=folder.name)
        media.enable()
        self.addCleanup(media.disable)

    def test_big_upload_becomes_web_size_with_a_small_copy(self):
        GalleryPhoto.objects.create(image=upload(4000, 3000), caption="Lake", category="water")
        photo = GalleryPhoto.objects.get()
        self.assertEqual((photo.image.width, photo.image.height), (1600, 1200))
        self.assertEqual((photo.thumb_width, photo.thumb_height), (640, 480))

    def test_phone_photo_is_turned_upright(self):
        exif = Image.Exif()
        exif[274] = 6  # held upright
        photo = GalleryPhoto.objects.create(image=upload(800, 600, "p.jpg", exif), caption="Tent")
        self.assertEqual((photo.thumb_width, photo.thumb_height), (480, 640))

    def test_replacing_the_photo_renews_the_small_copy_and_editing_text_does_not(self):
        photo = GalleryPhoto.objects.create(image=upload(800, 600), caption="Tent")
        name = photo.thumb.name
        photo = GalleryPhoto.objects.get()
        photo.caption = "New"
        photo.save()
        self.assertEqual(GalleryPhoto.objects.get().thumb.name, name)
        photo.image = upload(600, 800, "other.png")
        photo.save()
        self.assertEqual(GalleryPhoto.objects.get().thumb_height, 640)

    def test_api_leaves_out_hidden_photos(self):
        GalleryPhoto.objects.create(image=upload(80, 60), caption="B", order=2)
        GalleryPhoto.objects.create(image=upload(80, 60), caption="A", order=1)
        GalleryPhoto.objects.create(image=upload(80, 60), caption="Hidden", is_active=False)
        photos = self.client.get(reverse("gallery")).json()["photos"]
        self.assertEqual([p["caption"] for p in photos], ["A", "B"])
        self.assertTrue(photos[0]["image"].startswith("http://"))

    def test_admin_pages_and_upload(self):
        self.client.force_login(User.objects.create_superuser("boss"))
        response = self.client.post(reverse("admin:gogo_galleryphoto_add"), {
            "image": upload(2000, 1500), "caption": "From the admin", "category": "camp", "order": 1, "is_active": "on",
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(GalleryPhoto.objects.get().thumb_width, 640)
        for name in ["testimonial", "galleryphoto"]:
            self.assertEqual(self.client.get(reverse(f"admin:gogo_{name}_changelist")).status_code, 200)

    def blog_post(self, **fields):
        return BlogPost.objects.create(**{"title": "Post", "slug": "post", "label": "Trek", "summary": "S", "image": upload(80, 60), "image_alt": "A", "body": "B", **fields})

    def test_blogs_api(self):
        self.blog_post(title="Second", slug="second", order=2)
        self.blog_post(title="First", slug="first", order=1, next_post=self.blog_post(slug="hidden", is_active=False), date=date(2026, 9, 5), time=time(21, 18))
        data = self.client.get(reverse("blogs")).json()
        self.assertEqual([p["slug"] for p in data["posts"]], ["first", "second"])
        self.assertEqual((data["posts"][0]["date"], data["posts"][0]["time"], data["posts"][0]["press"]), ("05 Sep 2026", "09:18 PM", None))
        self.assertEqual(len(data["packing"]["items"]), 4)

    def test_blog_admin(self):
        self.client.force_login(User.objects.create_superuser("boss"))
        form = {"title": "A Night by the Lake", "section": "featured", "label": "Trek", "summary": "S", "body": "word " * 600, "is_active": "on"}
        add = reverse("admin:gogo_blogpost_add")
        self.blog_post(slug="old-top", section="featured", order=0)
        self.assertEqual(self.client.post(add, {**form, "image": upload(3200, 1600)}).status_code, 302)
        post = BlogPost.objects.first()
        self.assertEqual((post.slug, post.image.width, post.image_alt, post.read_minutes, post.date), ("a-night-by-the-lake", 1600, "A Night by the Lake", 3, timezone.localdate()))

        # Editing keeps the address; texts of the old photo and title do not stay behind
        BlogPost.objects.filter(pk=post.pk).update(short_title="Lake", photo_caption="Fig. 1", image_alt="A lake", read_minutes=9)
        change = reverse("admin:gogo_blogpost_change", args=[post.pk])
        self.client.post(change, {**form, "body": ("word " * 600).strip(), "summary": "New", "press_url": "https://example.com/news", "press_title": "In the news"})
        post.refresh_from_db()
        self.assertEqual(self.client.get(reverse("blogs")).json()["posts"][0]["press"]["title"], "In the news")
        self.assertEqual((post.summary, post.short_title, post.photo_caption, post.image_alt, post.read_minutes), ("New", "Lake", "Fig. 1", "A lake", 9))
        self.client.post(change, {**form, "title": "Renamed", "image": upload(80, 60)})
        post.refresh_from_db()
        self.assertEqual((post.slug, post.short_title, post.photo_caption, post.image_alt), ("a-night-by-the-lake", "", "", "Renamed"))

        # Titles that give no free address of their own
        for title in ["Write", "மலை", "A night by the lake"]:
            self.assertEqual(self.client.post(add, {**form, "title": title, "section": "place", "image": upload(80, 60)}).status_code, 302)
        self.assertLessEqual({"write-2", "note", "a-night-by-the-lake-2"}, set(BlogPost.objects.values_list("slug", flat=True)))
        card = PackingCard.objects.get()
        self.assertEqual(self.client.get(reverse("admin:gogo_packingcard_change", args=[card.id])).status_code, 200)
        for name in ["blogpost", "packingcard"]:
            self.assertEqual(self.client.get(reverse(f"admin:gogo_{name}_changelist")).status_code, 200)
        self.assertEqual(self.client.get(reverse("admin:gogo_packingcard_add")).status_code, 403)


    def post_note(self, url=None, **note):
        return self.client.post(url or reverse("camper-notes"), note, content_type="application/json")

    def test_camper_writes_and_edits_a_note(self):
        response = self.post_note(headline=" Cool air ", name="Priya", story="S")
        self.assertEqual(response.status_code, 201)
        note = CamperNote.objects.get()
        self.assertEqual((note.headline, note.name), ("Cool air", "Priya"))
        listed = self.client.get(reverse("camper-notes")).json()["notes"]
        self.assertEqual(listed[0]["name"], "Priya")
        self.assertNotIn(note.key, str(listed))

        own = reverse("camper-note", args=[response.json()["key"]])
        self.assertEqual(self.post_note(own, headline="Warm air").status_code, 200)
        self.assertEqual(self.client.get(own).json()["note"]["headline"], "Warm air")
        self.assertEqual(self.post_note(reverse("camper-note", args=["guess"]), headline="Mine").status_code, 404)

    def test_sticker_and_handwriting(self):
        self.post_note(headline="Hi", stickers=["telescope", "chai"], stickerText=" a little perspective ")
        note = self.client.get(reverse("camper-notes")).json()["notes"][0]
        self.assertEqual((note["stickers"], note["stickerText"]), (["telescope", "chai"], "a little perspective"))
        self.assertEqual(self.post_note(headline="Hi", stickers=["tent", "dragon"]).status_code, 400)
        self.assertEqual(self.post_note(headline="Hi", stickers=["tent", "sun", "leaf", "tree"]).status_code, 400)
        self.assertEqual(self.post_note(headline="Hi", stickers="tent").status_code, 400)
        self.assertEqual(self.post_note(headline="Hi", stickerText="x" * 31).status_code, 400)

    def test_sticker_places(self):
        for sent, saved in [
            ([[12.4, 250], [0, 50]], [[12, 100], [0, 50]]),
            ([[1, 2]], []),
            ([["a", 2], [1, 2]], []),
            ("nonsense", []),
            (5, []),
            (None, []),
        ]:
            response = self.post_note(headline="Hi", stickers=["tent", "sun"], stickerPlaces=sent)
            self.assertEqual(response.json()["note"]["stickerPlaces"], saved, sent)

    def test_bad_notes_are_refused(self):
        self.assertEqual(self.post_note(headline=" ").json()["error"], "Please write your one-line note.")
        self.assertEqual(self.post_note(headline="x" * 81).status_code, 400)
        self.assertEqual(self.client.post(reverse("camper-notes"), "[1", content_type="application/json").status_code, 400)
        self.assertFalse(CamperNote.objects.exists())

    def test_hidden_notes_dates_and_limit(self):
        self.post_note(headline="Old", createdAt="2026-09-01T10:00:00Z")
        self.post_note(headline="Future", createdAt="2090-01-01T10:00:00Z")
        self.assertEqual(CamperNote.objects.get(headline="Old").created_at.month, 9)
        self.assertLess(CamperNote.objects.get(headline="Future").created_at.year, 2090)
        CamperNote.objects.filter(headline="Future").update(is_active=False)
        self.assertEqual([n["headline"] for n in self.client.get(reverse("camper-notes")).json()["notes"]], ["Old"])
        CamperNote.objects.bulk_create(CamperNote(headline="x") for _ in range(60))
        self.assertEqual(self.post_note(headline="Too many").status_code, 429)
        self.client.force_login(User.objects.create_superuser("boss"))
        self.assertEqual(self.client.get(reverse("admin:gogo_campernote_changelist")).status_code, 200)
