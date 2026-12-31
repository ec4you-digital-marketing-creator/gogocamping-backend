"""Leads that come in by themselves: a login, a newsletter sign-up, a booking."""
from django.db.models import Q

from team.models import Member

from .models import Lead


def same_person(phone, email):
    """Same mobile number, or the same email when one of the two has no number (families share an email)."""
    match = Q()
    if len(phone) == 10:
        match |= Q(phone=phone)
        if email:
            match |= Q(email__iexact=email, phone="")
    elif email:
        match |= Q(email__iexact=email)
    return Lead.objects.filter(match) if match else Lead.objects.none()


def has_booked(phone, email):
    from rental.models import Booking  # rental uses this file too

    match = Q(phone=phone) if len(phone) == 10 else Q(email__iexact=email)
    return bool(phone or email) and Booking.objects.exclude(status=Booking.Status.CANCELLED).filter(match).exists()


def new_lead_owner():
    member = Member.objects.filter(gets_new_leads=True, user__is_active=True).first()
    return member.user if member else None


def came_in(source, name="", phone="", email=""):
    """Fills in the lead of this person, or makes one."""
    newsletter = source == Lead.Source.NEWSLETTER
    lead = same_person(phone, email).first()
    if lead:
        lead.name, lead.phone, lead.email = lead.name or name, lead.phone or phone, lead.email or email
        lead.newsletter = lead.newsletter or newsletter
        lead.save()
        return lead
    booked = has_booked(phone, email)
    if booked and not newsletter:
        return None  # a customer already
    return Lead.objects.create(
        name=name, phone=phone, email=email, source=source, newsletter=newsletter,
        status=Lead.Status.BOOKED if booked else Lead.Status.NEW, assigned_to=None if booked else new_lead_owner(),
    )


def booked(phone, email):
    same_person(phone, email).update(status=Lead.Status.BOOKED)
