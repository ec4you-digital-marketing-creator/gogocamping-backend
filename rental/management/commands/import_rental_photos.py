"""Copies the photos of the website's rental page into the backend (first setup only).

    python manage.py import_rental_photos ../gogo_camping
"""
import re
from pathlib import Path

from django.core.files import File
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from rental.models import RentalPhoto

PHOTO = re.compile(r'\{ src: "/?(?:rental/)?([^"]+)", thumb: "/?(?:rental/)?([^"]+)", alt: "([^"]*)", focus: "50% (\d+)%" \}')


class Command(BaseCommand):
    help = "Copies the rental page's current photos into the database (skipped when it already has photos)."

    def add_arguments(self, parser):
        parser.add_argument("website", type=Path, help="The website folder (gogo_camping)")

    @transaction.atomic
    def handle(self, website, **options):
        folder = website / "public/rental"
        if not folder.is_dir():
            raise CommandError(f"{folder} not found")
        if RentalPhoto.objects.exists():
            self.stdout.write("Rental: already has photos, skipped")
            return
        photos = PHOTO.findall((folder / "app.js").read_text("utf8"))
        for order, (full, small, caption, focus) in enumerate(photos, start=1):
            with (folder / full).open("rb") as image, (folder / small).open("rb") as thumb:
                # Both files are web-size already, so they are kept exactly as they are
                RentalPhoto.objects.create(image=File(image, full), thumb=File(thumb, small), caption=caption, focus=focus, order=order)
        self.stdout.write(f"Rental: {len(photos)} photos")
