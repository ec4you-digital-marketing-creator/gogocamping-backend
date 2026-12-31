"""Starts with exactly what the rental page shows today."""
from django.db import migrations

PRICES = [(1, 2900), (26, 2784), (51, 2552), (101, 2320)]

PACKAGES = [
    (1, "1 Person Camping Tent", "Ultra-compact, lightweight solo tent – ideal for solo campers, trekkers and bikepackers."),
    (2, "2 Person Camping Tent", "Cozy, weather-resistant duo tent – perfect for couples and hiking duos seeking adventure."),
    (3, "3 Person Camping Tent", "Roomy three-person tent with extra vestibule storage – great for friends and small groups."),
    (4, "4 Person Camping Tent", "Spacious, durable and easy to set up – perfect for family trips, weekend getaways and outdoor adventures."),
]

# * = non-veg
KIDS_MENU = {
    "morning": ["Idli", "Plain dosa", "Ven pongal", "Bread & jam", "Banana", "Warm milk", "Boiled egg*"],
    "afternoon": ["Curd rice", "Paruppu saadham (dal rice)", "Mild veg pulao", "Soft chapati", "Mashed vegetables", "Egg fried rice (mild)*", "Chicken soup*"],
    "evening": ["Warm milk", "Biscuits", "Fruit bowl", "Sundal", "Idiyappam", "Rice & dal", "Egg omelette (mild)*", "Mild chicken curry & rice*"],
}


def add(apps, schema_editor):
    def model(name):
        return apps.get_model("rental", name)

    model("RentalSettings").objects.create(pk=1)
    model("PriceTier").objects.bulk_create(model("PriceTier")(from_people=n, rate=rate) for n, rate in PRICES)
    model("TentPackage").objects.bulk_create(model("TentPackage")(persons=n, name=name, description=text) for n, name, text in PACKAGES)
    model("KidsMenuItem").objects.bulk_create(
        model("KidsMenuItem")(meal=meal, name=name.rstrip("*"), is_veg=not name.endswith("*"), order=order)
        for meal, names in KIDS_MENU.items()
        for order, name in enumerate(names, start=1)
    )


class Migration(migrations.Migration):
    dependencies = [("rental", "0001_initial")]
    operations = [migrations.RunPython(add, migrations.RunPython.noop)]
