from base64 import b64encode
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.signals import request_finished
from django.db import close_old_connections
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from gogo.tests import upload
from leads.models import Lead

from .models import Booking, CalendarDay, Child, Customer, Guest, KidsMenuItem, PriceTier, RentalPhoto, RentalSettings


def next_day(weekday, weeks=1):
    """A coming date with this weekday (0 = Monday)."""
    today = timezone.localdate()
    return today + timedelta(days=(weekday - today.weekday()) % 7 + 7 * weeks)


SATURDAY, TUESDAY = next_day(5), next_day(1)


class RentalTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.private = Path(folder.name) / "private"
        places = override_settings(MEDIA_ROOT=Path(folder.name) / "media", PRIVATE_ROOT=self.private)
        places.enable()
        self.addCleanup(places.disable)
        self.requests = 0

    def page(self):
        return self.client.get(reverse("rental")).json()

    def post(self, name, data, *args):
        return self.client.post(reverse(name, args=args), data, content_type="application/json")

    def book(self, count=2, /, day=SATURDAY, **changes):
        self.requests += 1
        rate = changes.pop("rate", 2900)
        return self.post("rental-bookings", {
            "requestId": f"request-number-{self.requests:04}", "camperCount": count, "tripDate": day.isoformat(),
            "vegCount": count, "nonVegCount": 0, "leadName": "Priya", "phone": "+91 98765 43210", "total": count * rate, **changes,
        })

    def assertRefused(self, response, code, words):
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], code)
        self.assertIn(words, response.json()["error"])

    def test_page_starts_with_the_website_content(self):
        page = self.page()
        self.assertEqual(page["pricing"], {"gstPct": 18.0, "tiers": [
            {"min": 1, "max": 25, "rate": 2900}, {"min": 26, "max": 50, "rate": 2784},
            {"min": 51, "max": 100, "rate": 2552}, {"min": 101, "max": None, "rate": 2320},
        ]})
        self.assertEqual(page["calendar"], {"dailyCapacity": 50, "weekdayMode": "open", "weekdayMinGroup": 25, "overrides": {}, "booked": {}})
        self.assertEqual(page["packages"]["2"]["name"], "2 Person Camping Tent")
        self.assertEqual([len(items) for items in page["kidsMenu"].values()], [7, 7, 8])
        self.assertEqual(page["kidsMenu"]["morning"][-1], ["Boiled egg", "nonveg"])
        self.assertEqual(page["payment"], {"upiId": "gogocamping@upi", "qr": ""})

    def test_booking_is_saved_with_everything(self):
        response = self.book(
            3, vegCount=1, nonVegCount=2, altPhone="9000000009", email="p@example.com", state="Kerala", whatsappUpdates=True,
            aadhaarLast4="1234", campers=[{"name": "Arun", "age": "31", "phone": "9000000001"}, {"name": "Mia", "age": "", "phone": ""}],
            children=[{"dob": (SATURDAY - timedelta(days=800)).isoformat(), "menu": {"morning": ["Idli", "Banana"], "afternoon": ["Curd rice"], "evening": ["We'll bring our own food"]}}],
            events=["Astro Night"], paymentMethod="UPI App", policyAcceptedAt="2026-12-01T10:00:00.000Z",
        )
        self.assertEqual(response.status_code, 201)
        booking = Booking.objects.get()
        self.assertEqual(response.json()["number"], booking.number)
        self.assertRegex(booking.number, r"^GOGO-\d{4}-\d{5}$")
        self.assertEqual((booking.phone, booking.total, booking.gst_amount, booking.package_name), ("9876543210", 8700, 1327, "3 Person Camping Tent"))
        self.assertEqual((booking.status, booking.payment_status, booking.events), ("Confirmed", "unchecked", "Astro Night"))
        self.assertEqual(list(booking.guests.values_list("number", "name", "age", "aadhaar_last4")), [(1, "Priya", None, "1234"), (2, "Arun", 31, ""), (3, "Mia", None, "")])
        self.assertEqual(Child.objects.get().morning, "Idli, Banana")
        self.assertEqual(self.page()["calendar"]["booked"], {SATURDAY.isoformat(): 3})
        own = self.client.get(reverse("rental-booking", args=[response.json()["key"]])).json()
        self.assertEqual(own["status"], "Confirmed")
        self.assertEqual(self.client.get(reverse("rental-booking", args=[booking.number])).status_code, 404)

    def test_leader_who_is_not_camping(self):
        self.book(2, leaderIsCamper=False, campers=[{"name": "A"}, {"name": "B"}])
        self.assertEqual(list(Guest.objects.values_list("number", "name")), [(0, "Priya"), (1, "A"), (2, "B")])

    def test_same_request_twice_is_one_booking(self):
        first = self.book(requestId="same-request-0001")
        again = self.book(requestId="same-request-0001")
        self.assertEqual((first.status_code, again.status_code), (201, 200))
        self.assertEqual(first.json(), again.json())
        self.assertEqual(Booking.objects.count(), 1)

    def test_price_is_decided_here(self):
        self.assertRefused(self.book(2, total=2), "price", "price")
        self.assertEqual(self.book(26, rate=2784).status_code, 201)
        PriceTier.objects.filter(from_people=1).update(rate=3000)
        self.assertRefused(self.book(2), "price", "price")
        self.assertEqual(self.book(2, rate=3000).status_code, 201)

    def test_calendar_rules(self):
        self.assertRefused(self.book(day=timezone.localdate() - timedelta(days=1)), "date", "passed")
        self.assertRefused(self.book(51, rate=2552), "date", "Only 50 spots")
        self.assertEqual(self.book(48, rate=2784).status_code, 201)
        self.assertRefused(self.book(3), "date", "Only 2 spots")
        self.assertEqual(self.book(2).status_code, 201)
        self.assertRefused(self.book(1), "date", "fully booked")
        Booking.objects.filter(camper_count=2).update(status="Cancelled")
        self.assertEqual(self.book(1).status_code, 201)

        CalendarDay.objects.create(date=TUESDAY, status="blocked")
        self.assertRefused(self.book(day=TUESDAY), "date", "closed")
        self.assertEqual(self.page()["calendar"]["overrides"], {TUESDAY.isoformat(): "blocked"})
        RentalSettings.objects.update(weekday_mode="min", weekday_min_group=5)
        wednesday = TUESDAY + timedelta(days=1)
        self.assertRefused(self.book(4, day=wednesday), "date", "5+")
        self.assertEqual(self.book(5, day=wednesday).status_code, 201)
        RentalSettings.objects.update(weekday_mode="blocked")
        self.assertRefused(self.book(5, day=wednesday), "date", "Weekdays")
        CalendarDay.objects.create(date=wednesday, status="open")
        self.assertEqual(self.book(1, day=wednesday).status_code, 201)

    def test_meals_children_and_bad_data(self):
        menu = {"morning": ["Idli"], "afternoon": ["Idli"], "evening": ["Idli"]}
        self.assertRefused(self.book(vegCount=1), "food", "Meal".lower())
        four = date(SATURDAY.year - 4, SATURDAY.month, min(SATURDAY.day, 28))
        self.assertRefused(self.book(children=[{"dob": four.isoformat(), "menu": menu}]), "kids", "4 or older")
        self.assertRefused(self.book(children=[{"dob": "2090-01-01", "menu": menu}]), "kids", "date of birth")
        self.assertRefused(self.book(children=[{"dob": (SATURDAY - timedelta(days=400)).isoformat(), "menu": {**menu, "evening": []}}]), "kids", "menu")
        for bad in [{"camperCount": 0}, {"camperCount": "2"}, {"camperCount": 501}, {"requestId": "x"}, {"campers": "x"}, {"leadName": ""}, {"children": [1]}, {"events": 5}, {"tripDate": "2026-02-31"}, {"tripDate": None}, {"vegCount": -2}]:
            self.assertEqual(self.book(**bad).status_code if "camperCount" not in bad else self.book(2, **bad).status_code, 400, bad)
        self.assertEqual(self.client.post(reverse("rental-bookings"), "[1]", content_type="application/json").status_code, 400)
        self.assertFalse(Booking.objects.exists())

    def test_limit_per_hour(self):
        self.book()
        one = Booking.objects.get()
        Booking.objects.bulk_create(
            Booking(number=f"X{i}", request_id=f"x{i}", trip_date=one.trip_date, camper_count=1, package_name="x", lead_name="x", rate=1, gst_percent=18, gst_amount=0, total=1) for i in range(100)
        )
        self.assertEqual(self.book().status_code, 429)

    def test_id_upload_is_private_and_can_be_deleted(self):
        key = self.book().json()["leaderIdKey"]
        photo = "data:image/png;base64," + b64encode(upload(2000, 1000).read()).decode()
        pdf = "data:application/pdf;base64," + b64encode(b"%PDF-1.4 test").decode()
        self.assertFalse(self.client.get(reverse("rental-id", args=[key])).json()["uploaded"])
        for bad in [{}, {"front": "data:,x"}, {"front": "data:image/svg+xml;base64," + b64encode(b"<svg/>").decode()}, {"front": photo, "back": "data:,%%"}]:
            self.assertEqual(self.post("rental-id", bad, key).status_code, 400, bad)
        self.assertTrue(self.post("rental-id", {"front": photo, "back": pdf}, key).json()["uploaded"])
        self.assertEqual(self.post("rental-id", {"front": photo}, "guess").status_code, 404)
        guest = Guest.objects.get(key=key)
        first = Path(guest.id_front.path)
        self.assertTrue(first.is_relative_to(self.private))
        self.assertEqual(len(list(self.private.rglob("*.*"))), 2)
        self.post("rental-id", {"front": photo}, key)  # replaces both
        self.assertEqual(len(list(self.private.rglob("*.*"))), 1)

        view = reverse("admin:rental_guest_id", args=[guest.pk, "front"])
        self.assertEqual(self.client.get(view).status_code, 302)  # login page
        self.client.force_login(User.objects.create_user("helper", is_staff=True))
        self.assertEqual(self.client.get(view).status_code, 403)
        self.client.force_login(User.objects.create_superuser("boss"))
        response = self.client.get(view)
        self.assertEqual((response.status_code, response["Content-Type"]), (200, "image/jpeg"))
        request_finished.disconnect(close_old_connections)  # closing the file must not end the test's MySQL connection
        response.close()
        request_finished.connect(close_old_connections)
        self.assertEqual(self.client.get(reverse("admin:rental_guest_id", args=[guest.pk, "back"])).status_code, 404)

        self.client.post(reverse("admin:rental_booking_changelist"), {"action": "delete_ids", "_selected_action": [guest.booking_id]})
        guest.refresh_from_db()
        self.assertEqual((guest.id_front.name, guest.id_uploaded_at, list(self.private.rglob("*.*"))), ("", None, []))
        self.post("rental-id", {"front": photo}, key)
        Booking.objects.all().delete()
        self.assertEqual(list(self.private.rglob("*.*")), [])

    def test_customers(self):
        self.assertEqual(self.post("rental-customers", {"name": "Priya", "phone": "123"}).status_code, 400)
        self.post("rental-customers", {"name": "Priya", "phone": "9876543210", "login": True})
        self.post("rental-customers", {"name": "Priya", "phone": "9876543210", "login": True})
        self.post("rental-customers", {"name": "Priya S", "phone": "9876543210", "email": "p@example.com"})
        customer = Customer.objects.get()
        self.assertEqual((customer.name, customer.email, customer.login_count), ("Priya S", "p@example.com", 2))

    @override_settings(GOOGLE_CLIENT_ID="ours")
    def test_google_login(self):
        person = {"sub": "77", "name": "Priya S", "email": "priya@example.com", "email_verified": True}
        with patch("rental.google.ask_google", side_effect=lambda request: person if "userinfo" in request.full_url else {"aud": "ours"}):
            first = self.post("rental-customers", {"google": "token", "login": True}).json()
            self.assertEqual(first, {"name": "Priya S", "phone": "", "email": "priya@example.com"})
            self.assertEqual(Lead.objects.get().email, "priya@example.com")
            self.assertEqual(self.post("rental-customers", {"google": "token", "phone": "123"}).status_code, 400)
            self.post("rental-customers", {"google": "token", "phone": "9876543210"})  # with the first booking
            again = self.post("rental-customers", {"google": "token", "login": True}).json()
            self.assertEqual(again["phone"], "9876543210")
            self.assertEqual(Customer.objects.get().login_count, 2)
            self.post("rental-customers", {"name": "Priya", "phone": "9000000001", "login": True})
            self.post("rental-customers", {"google": "token", "phone": "9000000001"})  # both are the same person
            customer = Customer.objects.get()
            self.assertEqual((customer.phone, customer.google_id, customer.login_count), ("9000000001", "77", 3))
            person.update(sub="88", email="second@example.com")  # two customers without a number
            self.post("rental-customers", {"google": "token", "login": True})
            person.update(sub="99", email="third@example.com")
            self.post("rental-customers", {"google": "token", "login": True})
            self.assertEqual(Customer.objects.filter(phone=None).count(), 2)
            person["email_verified"] = False
            self.assertEqual(self.post("rental-customers", {"google": "token"}).status_code, 400)
        with patch("rental.google.ask_google", return_value={"aud": "another website", **person, "email_verified": True}):
            self.assertEqual(self.post("rental-customers", {"google": "token"}).status_code, 400)
        with override_settings(GOOGLE_CLIENT_ID=""):
            self.assertEqual(self.post("rental-customers", {"google": "token"}).status_code, 400)

    def test_admin_pages_and_photo(self):
        self.client.force_login(User.objects.create_superuser("boss"))
        photo = RentalPhoto.objects.create(image=upload(3000, 2000), caption="Lake", focus=30)
        self.assertEqual((photo.image.width, photo.thumb.width), (1600, 400))
        self.assertEqual(self.page()["photos"][0]["focus"], "50% 30%")
        self.book()
        self.post("rental-customers", {"name": "Priya", "phone": "9876543210", "login": True})
        CalendarDay.objects.create(date=SATURDAY)
        for model in [Booking, Customer, CalendarDay, RentalPhoto, KidsMenuItem, PriceTier, RentalSettings]:
            name = f"admin:rental_{model._meta.model_name}"
            self.assertEqual(self.client.get(reverse(f"{name}_changelist")).status_code, 200, model)
            self.assertEqual(self.client.get(reverse(f"{name}_change", args=[model.objects.first().pk])).status_code, 200, model)
        self.assertContains(self.client.get(reverse("admin:rental_booking_change", args=[Booking.objects.get().pk])), "wa.me/919876543210")
