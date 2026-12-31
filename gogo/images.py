"""Uploaded photos are turned upright and made web-size, so a photo straight from a phone can be used."""
from io import BytesIO
from pathlib import Path

from django.core.files.base import ContentFile
from PIL import Image, ImageOps


def web_photo(file, max_side, suffix=""):
    """A JPEG copy of the photo that fits in max_side × max_side (never enlarged)."""
    file.seek(0)
    with Image.open(file) as source:
        photo = ImageOps.exif_transpose(source).convert("RGB")
    photo.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    out = BytesIO()
    photo.save(out, "JPEG", quality=84, optimize=True, progressive=True)
    return ContentFile(out.getvalue(), name=f"{Path(file.name).stem}{suffix}.jpg")


def is_new_upload(field_file):
    return bool(field_file) and not field_file._committed
