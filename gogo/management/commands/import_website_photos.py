"""Copies the photos of the website's Gallery page into the backend (first setup only).

    python manage.py import_website_photos ../gogo_camping
"""
import html
import re
from pathlib import Path

from django.core.files import File
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from gogo.models import GalleryPhoto

TILE = re.compile(r'class="gl-item" data-cat="(\w+)".*?<img src="(/assests/[^"]+)-sm\.jpg".*?alt="([^"]*)"')


class Command(BaseCommand):
    help = "Copies the website's current gallery photos into the database (skipped when it already has photos)."

    def add_arguments(self, parser):
        parser.add_argument("website", type=Path, help="The website folder (gogo_camping)")

    @transaction.atomic
    def handle(self, website, **options):
        public = website / "public"
        if not public.is_dir():
            raise CommandError(f"{public} not found")

        if GalleryPhoto.objects.exists():
            self.stdout.write("Gallery: already has photos, skipped")
        else:
            tiles = TILE.findall((website / "content/gallery.html").read_text("utf8"))
            for order, (category, path, caption) in enumerate(tiles, start=1):
                full, small = public / f"{path[1:]}.jpg", public / f"{path[1:]}-sm.jpg"
                with full.open("rb") as image, small.open("rb") as thumb:
                    # Both files are web-size already, so they are kept exactly as they are
                    GalleryPhoto.objects.create(
                        image=File(image, full.name), thumb=File(thumb, small.name),
                        caption=html.unescape(caption), category=category, order=order,
                    )
            self.stdout.write(f"Gallery: {len(tiles)} photos")
