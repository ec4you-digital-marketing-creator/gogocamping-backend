from django.conf import settings
from django.db import models
from django.utils import timezone


class Lead(models.Model):
    """Someone who asked, logged in or signed up, to be called by the team."""

    class Status(models.TextChoices):
        NEW = "New"
        CONTACTED = "Contacted"
        INTERESTED = "Interested"
        BOOKED = "Booked"
        NOT_INTERESTED = "Not interested", "Not interested"

    class Source(models.TextChoices):
        LOGIN = "Website login", "Website login"
        NEWSLETTER = "Newsletter"
        PHONE = "Phone call", "Phone call"
        WHATSAPP = "WhatsApp", "WhatsApp"
        INSTAGRAM = "Instagram"
        WALK_IN = "Walk-in", "Walk-in"
        FRIEND = "Friend"
        OTHER = "Other"

    name = models.CharField(max_length=80, blank=True)
    phone = models.CharField("mobile number", max_length=10, blank=True, db_index=True)
    email = models.CharField(max_length=254, blank=True, db_index=True)
    source = models.CharField("came from", max_length=20, choices=Source.choices, default=Source.PHONE)
    newsletter = models.BooleanField("wants the newsletter", default=False)
    message = models.CharField("what they asked", max_length=300, blank=True)
    status = models.CharField(max_length=14, choices=Status.choices, default=Status.NEW)
    assigned_to = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField("since", default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.name or self.email or self.phone or "Lead"


class LeadNote(models.Model):
    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name="notes")
    text = models.CharField("note", max_length=500)
    by = models.CharField(max_length=80, editable=False)
    at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["at", "id"]
        verbose_name = "note"

    def __str__(self):
        return self.text
