from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction


class Command(BaseCommand):
    help = "Loads a data.json made with dumpdata into a new database. Does nothing once there is a main admin."

    def add_arguments(self, parser):
        parser.add_argument("file")

    def handle(self, *args, file, **options):
        if get_user_model().objects.filter(is_superuser=True).exists():
            self.stdout.write("The database already has data: nothing loaded.")
            return
        call_command("flush", interactive=False, verbosity=0)  # the starting content of the migrations
        with transaction.atomic():
            call_command("loaddata", file, verbosity=1, stdout=self.stdout)
