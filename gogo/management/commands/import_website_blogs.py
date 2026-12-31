"""Copies the articles the website already has into the backend (first setup only).

    python manage.py import_website_blogs ../gogo_camping
"""
import html
import re
from datetime import date, time
from pathlib import Path

from django.core.files import File
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from gogo.models import BlogPost

# What is on the cards of the Blogs page; the rest is read from the articles
POSTS = {
    "hills-before-the-world-wakes": {
        "section": "featured", "label": "Jawadhu / Field note 001", "date": date(2026, 9, 18), "time": time(5, 42), "read_minutes": 2,
        "link_text": "Come along for the morning", "photo_tag": "JAWADHU / 05:42 AM", "photo_caption": "Fig. 01 — The view from camp, before the first chai",
    },
    "jawadhu-hills": {
        "section": "place", "label": "Destination · Jawadhu", "read_minutes": 3, "short_title": "When the Hills Take Flight", "photo_tag": "JAWADHU / EASTERN GHATS",
        "press_source": "As featured in The New Indian Express · 29 Aug 2020", "press_title": "“Jawadhu hills, a treat for eyes!”",
        "press_text": "Butterflies swarm the Jawadhu Hills after the monsoon – read the full report.",
    },
    "kullar-kugai": {"section": "place", "label": "Trek · Jawadhu", "read_minutes": 2, "short_title": "Kullar Kugai", "photo_tag": "KULLAR / NEAR POLUR"},
    "sky-with-no-off-switch": {
        "section": "note", "label": "Under the stars", "date": date(2026, 9, 12), "time": time(21, 18), "read_minutes": 2, "photo_note": "lights off.\neyes up.",
    },
}
NEXT = {
    "hills-before-the-world-wakes": "jawadhu-hills",
    "jawadhu-hills": "kullar-kugai",
    "kullar-kugai": "jawadhu-hills",
    "sky-with-no-off-switch": "hills-before-the-world-wakes",
}


def find(pattern, text):
    match = re.search(pattern, text, re.S)
    if not match:
        raise CommandError(f"Not found in the article: {pattern}")
    return html.unescape(match[1]).strip()


def body_text(article):
    """The article's HTML as the plain text used in the admin."""
    body = re.search(r'<div class="mt-10 space-y-5[^>]*>(.*?)\n      </div>', article, re.S)[1]
    blocks = []
    for tag, attributes, content in re.findall(r"<(h2|p|ul)([^>]*)>(.*?)</\1>", body, re.S):
        if tag == "ul":
            blocks.append("\n".join(f"- {item}" for item in re.findall(r"<li>(.*?)</li>", content)))
        else:
            blocks.append({"h2": "## "}.get(tag, "> " if "fn-hand" in attributes else "") + content)
    return html.unescape("\n\n".join(blocks))


class Command(BaseCommand):
    help = "Copies the website's current articles into the database (skipped when it already has articles)."

    def add_arguments(self, parser):
        parser.add_argument("website", type=Path, help="The website folder (gogo_camping)")

    @transaction.atomic
    def handle(self, website, **options):
        if BlogPost.objects.exists():
            self.stdout.write("Blogs: already has articles, skipped")
            return
        for order, (slug, card) in enumerate(POSTS.items(), start=1):
            article = (website / f"content/blogs-{slug}.html").read_text("utf8")
            photo = website / "public" / find(r'<figure.*?<img src="/([^"]+)"', article)
            press = re.search(r'<a href="([^"]+)" target="_blank"', article)
            with photo.open("rb") as image:
                # bulk_create: the photos are web-size already, so save() must not compress them again
                BlogPost.objects.bulk_create([BlogPost(
                    slug=slug, order=order, title=find(r"<h1[^>]*>(.*?)</h1>", article), summary=find(r"</h1>\s*<p[^>]*>(.*?)</p>", article),
                    image=File(image, photo.name), image_alt=find(r'<figure.*?alt="([^"]*)"', article), body=body_text(article),
                    press_url=press[1] if press else "", **card,
                )])
        for slug, following in NEXT.items():
            BlogPost.objects.filter(slug=slug).update(next_post=BlogPost.objects.get(slug=following))
        self.stdout.write(f"Blogs: {len(POSTS)} articles")
