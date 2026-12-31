from datetime import date, timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from events.models import Event
from leads.models import Lead, LeadNote
from rental.models import Booking, CalendarDay, Customer, Guest, PriceTier, RentalSettings

from .models import Activity, Member

DAY = timezone.localdate() + timedelta(days=30)
PAGES = {
    "rental": ["booking", "customer", "pricetier", "rentalsettings", "calendarday", "tentpackage", "rentalphoto", "kidsmenuitem"],
    "events": ["event"], "leads": ["lead"], "team": ["member", "activity"], "auth": ["user", "group"],
    "gogo": ["testimonial", "blogpost", "galleryphoto", "camperNote".lower()],
}


class TeamTests(TestCase):
    def setUp(self):
        self.boss = User.objects.create_superuser("boss", first_name="Boss")
        self.gopal = User.objects.get(username="gopal")
        self.lead_admin = User.objects.get(username="leadadmin")

    def enter(self, user):
        self.client.force_login(user)

    def url(self, page, *args):
        return reverse(f"admin:{page}", args=args)

    def book(self, count=2, **changes):
        n = Booking.objects.count()
        return self.client.post(reverse("rental-bookings"), {
            "requestId": f"team-request-number-{n:04}", "camperCount": count, "tripDate": DAY.isoformat(), "vegCount": count, "nonVegCount": 0,
            "leadName": "Priya", "phone": "9876543210", "email": "p@example.com", "total": count * 2900, **changes,
        }, content_type="application/json")

    def log_in_on_site(self, phone="9876543210", name="Priya", email="p@example.com"):
        return self.client.post(reverse("rental-customers"), {"phone": phone, "name": name, "email": email, "login": True}, content_type="application/json")

    def open_pages(self):
        return {model for app, models in PAGES.items() for model in models if self.client.get(self.url(f"{app}_{model}_changelist")).status_code in (200, 302)}

    def form(self, page, *args, **changes):
        """Posts the form of an admin page as it is, with changes."""
        response = self.client.get(self.url(page, *args))
        self.assertEqual(response.status_code, 200)
        form, data = response.context["adminform"].form, {}
        inlines = [inline.formset for inline in response.context["inline_admin_formsets"]]
        for each in [form, *[f.management_form for f in inlines], *[f for formset in inlines for f in formset.forms]]:
            for field in each:
                value = field.value()
                if value is not None and value is not False:
                    data[field.html_name] = "on" if value is True else value
        return self.client.post(self.url(page, *args), {**data, **changes})

    # ---- Access ----

    def test_each_login_opens_only_its_own_pages(self):
        self.enter(self.boss)
        self.assertEqual(self.open_pages(), {model for models in PAGES.values() for model in models})
        self.enter(self.gopal)
        self.assertEqual(self.open_pages(), {"booking", "customer", "pricetier", "rentalsettings", "calendarday"})
        self.enter(self.lead_admin)
        self.assertEqual(self.open_pages(), {"lead"})
        self.assertEqual([app["app_label"] for app in self.client.get(reverse("admin:index")).context["app_list"]], ["leads"])

    def test_new_logins_have_no_password(self):
        self.assertFalse(self.gopal.has_usable_password())
        self.assertFalse(self.client.login(username="gopal", password=""))
        self.assertTrue(self.gopal.is_staff)
        self.assertFalse(self.gopal.is_superuser)

    def test_switch_works_at_once(self):
        self.enter(self.lead_admin)
        member = Member.objects.get(user=self.lead_admin)
        member.events = True
        member.save()
        self.assertEqual(self.open_pages(), {"lead", "event"})
        member.revenue = member.bookings_edit = True  # these need Bookings
        member.save()
        self.assertEqual(self.open_pages(), {"lead", "event"})

    def test_inactive_or_removed_member_is_out(self):
        self.enter(self.gopal)
        Member.objects.get(user=self.gopal).delete()
        self.assertFalse(User.objects.get(username="gopal").is_staff)
        self.assertRedirects(self.client.get(self.url("rental_booking_changelist")), reverse("admin:login") + "?next=/admin/rental/booking/")

    def test_settings_show_only_the_allowed_part(self):
        RentalSettings.objects.get_or_create(pk=1)
        self.enter(self.gopal)
        page = self.client.get(self.url("rental_rentalsettings_change", 1))
        self.assertEqual(list(page.context["adminform"].form.fields), ["gst_percent", "daily_capacity", "weekday_mode", "weekday_min_group"])
        self.assertEqual(self.form("rental_rentalsettings_change", 1, daily_capacity=60, upi_id="thief@upi").status_code, 302)
        rules = RentalSettings.objects.get()
        self.assertEqual((rules.daily_capacity, rules.upi_id), (60, "gogocamping@upi"))

    def test_amounts_can_be_hidden(self):
        self.book()
        booking = Booking.objects.get()
        pages = [self.url("rental_booking_changelist"), self.url("rental_booking_change", booking.pk)]
        self.enter(self.gopal)
        for page in pages:
            self.assertContains(self.client.get(page), "5,800" if page == pages[0] else "5800")
        Member.objects.filter(user=self.gopal).update(revenue=False)
        for page in pages:
            text = self.client.get(page).content.decode()
            self.assertNotIn("5,800", text)
            self.assertNotIn("5800", text)

    def test_only_assigned_bookings(self):
        self.book()
        booking = Booking.objects.get()
        guest = Guest.objects.first()
        guest.id_front.name = "ids/none.jpg"
        guest.save()
        Member.objects.filter(user=self.lead_admin).update(bookings=True, booking_scope="assigned")
        self.enter(self.lead_admin)
        id_page = self.url("rental_guest_id", guest.pk, "front")
        self.assertNotContains(self.client.get(self.url("rental_booking_changelist")), booking.number)
        self.assertEqual(self.client.get(self.url("rental_booking_change", booking.pk)).status_code, 302)
        self.assertEqual(self.client.get(id_page).status_code, 404)
        Booking.objects.update(assigned_to=self.lead_admin)
        self.assertContains(self.client.get(self.url("rental_booking_changelist")), booking.number)
        self.assertNotContains(self.client.get(self.url("rental_booking_change", booking.pk)), 'name="_save"')  # may look, not change

    # ---- Bookings by hand ----

    def test_team_adds_a_booking(self):
        self.enter(self.gopal)
        entry = {"trip_date": DAY.isoformat(), "camper_count": 3, "veg_meals": 1, "lead_name": "Ravi", "phone": "9000000011", "payment_status": "received"}
        self.assertEqual(self.form("rental_booking_add", **entry).status_code, 302)
        booking = Booking.objects.get()
        self.assertEqual((booking.total, booking.non_veg_meals, booking.payment_status, booking.assigned_to, booking.guests.count()), (8700, 2, "received", self.gopal, 3))
        CalendarDay.objects.create(date=DAY)
        self.assertContains(self.form("rental_booking_add", **entry), "This day is closed")
        self.assertEqual(Booking.objects.count(), 1)

    # ---- Leads ----

    def test_login_becomes_a_lead_and_a_booking_closes_it(self):
        self.log_in_on_site()
        self.log_in_on_site()
        lead = Lead.objects.get()
        self.assertEqual((lead.name, lead.source, lead.status, lead.assigned_to), ("Priya", "Website login", "New", self.lead_admin))
        self.book()
        lead.refresh_from_db()
        self.assertEqual(lead.status, "Booked")
        Lead.objects.all().delete()
        self.log_in_on_site()  # a customer already
        self.assertFalse(Lead.objects.exists())

    def test_family_with_one_email_is_two_leads(self):
        self.log_in_on_site()
        self.log_in_on_site(phone="9876543211", name="Arun")
        self.assertEqual(Lead.objects.count(), 2)

    def test_newsletter(self):
        def sign_up(email):
            return self.client.post(reverse("newsletter"), {"email": email}, content_type="application/json").status_code

        self.assertEqual([sign_up("a@example.com"), sign_up("A@example.com"), sign_up("no"), sign_up(None)], [200, 200, 400, 400])
        lead = Lead.objects.get()
        self.assertEqual((lead.source, lead.newsletter, str(lead)), ("Newsletter", True, "a@example.com"))
        self.log_in_on_site(email="a@example.com")
        lead = Lead.objects.get()
        self.assertEqual((lead.name, lead.phone, lead.newsletter), ("Priya", "9876543210", True))

    def test_lead_admin_works_on_own_leads(self):
        mine = Lead.objects.create(name="Mine", phone="9000000001", assigned_to=self.lead_admin)
        other = Lead.objects.create(name="Someone else", phone="9000000002", assigned_to=self.boss)
        self.enter(self.lead_admin)
        page = self.client.get(self.url("leads_lead_changelist"))
        self.assertContains(page, "Mine")
        self.assertNotContains(page, "Someone else")
        self.assertNotContains(page, "Assign to")
        self.assertEqual(self.client.get(self.url("leads_lead_change", other.pk)).status_code, 302)
        self.assertEqual(self.form("leads_lead_change", mine.pk, status="Contacted", **{"notes-0-text": "No answer"}).status_code, 302)
        note = LeadNote.objects.get()
        self.assertEqual((note.text, note.by, note.lead.status), ("No answer", "Lead Admin", "Contacted"))
        self.assertEqual(self.form("leads_lead_add", name="New one", phone="+91 90000 00003").status_code, 302)
        self.assertEqual(Lead.objects.get(phone="9000000003").assigned_to, self.lead_admin)
        self.assertContains(self.form("leads_lead_add", name="X", phone="9000000002"), "already with another admin")
        self.assertContains(self.form("leads_lead_add", name="X", phone="9000000001"), "already a lead: Mine")

    def test_main_admin_assigns(self):
        lead = Lead.objects.create(name="A", phone="9000000001")
        self.enter(self.boss)
        self.client.post(self.url("leads_lead_changelist"), {"action": f"assign_{self.gopal.pk}", "_selected_action": [lead.pk]})
        lead.refresh_from_db()
        self.assertEqual(lead.assigned_to, self.gopal)
        self.enter(self.lead_admin)
        self.client.post(self.url("leads_lead_changelist"), {"action": f"assign_{self.lead_admin.pk}", "_selected_action": [lead.pk]})
        lead.refresh_from_db()
        self.assertEqual(lead.assigned_to, self.gopal)

    def test_one_person_gets_the_new_leads(self):
        member = Member.objects.get(user=self.gopal)
        member.gets_new_leads = True
        member.save()
        self.assertEqual(list(Member.objects.filter(gets_new_leads=True)), [member])

    # ---- Activity ----

    def test_activity_tells_what_changed(self):
        tier = PriceTier.objects.get(from_people=26)
        lead = Lead.objects.create(name="Mine", phone="9000000001", assigned_to=self.lead_admin)
        self.enter(self.boss)
        self.form("rental_pricetier_change", tier.pk, rate=2700)
        self.enter(self.gopal)
        self.form("rental_pricetier_change", tier.pk, rate=2750)
        self.form("rental_pricetier_change", tier.pk)  # nothing changed
        self.enter(self.lead_admin)
        self.form("leads_lead_change", lead.pk, status="Interested", **{"notes-0-text": "Phone busy"})
        self.assertFalse(self.client.get(self.url("team_activity_changelist")).status_code == 200)
        self.enter(self.boss)
        page = self.client.get(self.url("team_activity_changelist"))
        self.assertEqual([row.get_change_message() for row in page.context["cl"].result_list], ["Status: New → Interested; New note: Phone busy", "Price per person (₹): 2700 → 2750"])

    # ---- Events ----

    def test_website_gets_the_published_events(self):
        events = self.client.get(reverse("events")).json()["events"]
        self.assertEqual([(e["slug"], e["booking"], e["image"], len(e["highlights"])) for e in events], [
            ("astro-night-geminids", "free", "assests/figma/gal-telescope.jpg", 4), ("jawadhu-bikers-weekend", "soon", "assests/figma/gal-bikers.jpg", 4)])
        Event.objects.filter(category="Astro").update(status="Draft")
        self.assertEqual(len(self.client.get(reverse("events")).json()["events"]), 1)

    def test_event_from_the_admin_and_its_spots(self):
        self.enter(self.boss)
        entry = {"name": "Astro Night: Geminid Meteor Shower", "category": "Astro", "status": "Published", "start_date": DAY.isoformat(), "button": "book", "seats": 3, "picture": "sky"}
        self.assertContains(self.client.post(self.url("events_event_add"), {**entry, "end_date": date(2020, 1, 1).isoformat()}), "before the start date")
        self.assertContains(self.client.post(self.url("events_event_add"), {**entry, "seats": 0}), "Enter the total spots")
        Event.objects.filter(category="Astro").update(name="Old")
        self.assertEqual(self.client.post(self.url("events_event_add"), entry).status_code, 302)
        event = Event.objects.get(seats=3)
        self.assertEqual(event.slug, "astro-night-geminid-meteor-shower")
        self.assertEqual(self.book(2, events=[event.name, "Campfire"]).status_code, 201)
        self.assertEqual((event.booked, event.seats_left), (2, 1))
        refused = self.book(2, events=[event.name])
        self.assertEqual(refused.status_code, 400)
        self.assertIn("Only 1 spots left", refused.json()["error"])
        Booking.objects.update(status="Cancelled")
        self.assertEqual(event.seats_left, 3)
