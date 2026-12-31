"""The "Good to know" card and the pocket notebook as they are on the website."""
from datetime import date

from django.db import migrations

POCKET = [
    (1, "18.09.26", "06:15 / At camp", "Cool air. Wet grass.\nChai weather, obviously.", "A thin mist in the valley. The sun took its time. So did we."),
    (2, "", "12 Sep / 21:30 / Looking up", "a little perspective", "Saturn through the telescope. The rings are real. The collective gasp was too."),
    (3, "", "08 Sep / Beside the trail", "Heard, not seen.\nStill counts.", "Three different calls in one minute. A useful reminder: stop walking, start listening."),
]


def add(apps, schema_editor):
    apps.get_model("gogo", "PackingCard").objects.create(
        title="A little less luggage. A little more outside.",
        items="A layer for after sunset\nShoes you can get muddy\nYour bottle, filled and ready\nA torch (not just your phone)",
        handwriting="the actual useful list", date=date(2026, 9, 3), read_minutes=4,
    )
    PocketNote = apps.get_model("gogo", "PocketNote")
    for position, stamp, label, handwriting, text in POCKET:
        PocketNote.objects.create(position=position, stamp=stamp, label=label, handwriting=handwriting, text=text)


class Migration(migrations.Migration):
    dependencies = [("gogo", "0005_blogs")]
    operations = [migrations.RunPython(add, migrations.RunPython.noop)]
