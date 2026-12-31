"""Starts with the two events that are on the website today."""
from datetime import date

from django.db import migrations

EVENTS = [
    {
        "slug": "astro-night-geminids", "name": "Astro Night: Geminid Meteor Shower", "category": "Astro",
        "start_date": date(2026, 12, 13), "end_date": date(2026, 12, 14), "seats": 40, "button": "free", "picture": "gal-telescope",
        "tagline": "Watch up to 100 meteors an hour under the darkest skies near Chennai",
        "description": "Spend the peak night of the Geminids at our high-altitude campsite. Our astronomy guide sets up telescopes, walks you through the winter constellations and keeps the campfire going till the last meteor.",
        "highlights": "Guided night-sky walk with an astronomer\nTelescope viewing of Jupiter & the Orion Nebula\nCampfire dinner + breakfast included\nTent stay with sleeping bags",
    },
    {
        "slug": "jawadhu-bikers-weekend", "name": "Jawadhu Bikers' Weekend", "category": "Biker",
        "start_date": date(2027, 1, 16), "end_date": date(2027, 1, 17), "seats": 30, "button": "soon", "picture": "gal-bikers",
        "tagline": "Ghat roads, a campfire and a ride-out with fellow bikers",
        "description": "A weekend for riding clubs and solo riders: an evening ride-in through the Jawadhu ghats, a bikers' campfire night with music, and a sunrise ride to the viewpoint.",
        "highlights": "Secure parking for bikes\nCampfire night with music\nSunrise ride to the viewpoint\nDinner + breakfast included",
    },
]


def add(apps, schema_editor):
    Event = apps.get_model("events", "Event")
    Event.objects.bulk_create(Event(**event) for event in EVENTS)


class Migration(migrations.Migration):
    dependencies = [("events", "0001_initial")]
    operations = [migrations.RunPython(add, migrations.RunPython.noop)]
