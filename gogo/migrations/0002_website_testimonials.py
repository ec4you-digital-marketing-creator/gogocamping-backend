from django.db import migrations

# The testimonials the website already had, so it looks the same once it is connected.
ITEMS = [
    ("Nothing competed for our attention. By the second evening, we could tell which sound meant wind and which meant rain.",
     "Ananya R.", "Bengaluru", "Three nights", "February 2026", "green"),
    ("Saturn through the telescope, at 11 pm, in the middle of a forest. My kids haven't stopped talking about the rings.",
     "Karthik & family", "Chennai", "Astro night", "December 2025", "green"),
    ("Twenty-two bikes, one campfire and a ghat road at sunrise. Easily the best ride our club has done this year.",
     "Rahul", "Bengaluru Riders", "Bikers' weekend", "January 2026", "rust"),
    ("We came for a quiet weekend and got exactly that – clean tents, warm food and people who actually care about the hills.",
     "Sneha & Arun", "Vellore", "Two nights", "March 2026", "olive"),
]


def add(apps, schema_editor):
    Testimonial = apps.get_model("gogo", "Testimonial")
    for order, (quote, name, place, stay, visited, color) in enumerate(ITEMS, start=1):
        Testimonial.objects.create(quote=quote, name=name, place=place, stay=stay, visited=visited, color=color, order=order)


class Migration(migrations.Migration):
    dependencies = [("gogo", "0001_testimonial")]
    operations = [migrations.RunPython(add, migrations.RunPython.noop)]
