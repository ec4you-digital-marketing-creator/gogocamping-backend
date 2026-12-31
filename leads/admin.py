import re
from urllib.parse import quote

from django import forms
from django.contrib import admin
from django.utils.html import format_html, format_html_join

from team.base import AssignedAdmin, person

from .models import Lead, LeadNote
from .service import same_person

# Words used often in notes: offered while typing
QUICK_NOTES = [
    "No answer", "Phone busy", "Call back later", "Asked for price", "Checking dates", "Will confirm soon", "Group booking", "Family trip",
    "Asked about food", "Asked for location", "Details sent on WhatsApp", "Price is high", "Wrong number",
]


class NoteInput(forms.TextInput):
    def render(self, name, value, attrs=None, renderer=None):
        box = super().render(name, value, {**(attrs or {}), "list": f"{name}-words", "size": 70, "placeholder": "What did they ask? What did you tell them?"}, renderer)
        words = format_html_join("", '<option value="{}">', ((word,) for word in QUICK_NOTES))
        return format_html('{}<datalist id="{}-words">{}</datalist>', box, name, words)


class NoteInline(admin.TabularInline):
    model = LeadNote
    extra = 1
    can_delete = False
    readonly_fields = ["by", "at"]

    def has_change_permission(self, request, obj=None):
        return False  # written notes stay as they are

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        if db_field.name == "text":
            kwargs["widget"] = NoteInput
        return super().formfield_for_dbfield(db_field, request, **kwargs)


class LeadForm(forms.ModelForm):
    user = None  # set in LeadAdmin.get_form()
    phone = forms.CharField(label="Mobile number", max_length=20, required=False)

    def clean_phone(self):
        digits = re.sub(r"[^0-9]", "", self.cleaned_data["phone"])[-10:]
        if digits and len(digits) != 10:
            raise forms.ValidationError("Enter a 10-digit mobile number.")
        return digits

    def clean(self):
        data = super().clean()
        phone, email = data.get("phone", ""), data.get("email", "")
        if self.errors:
            return data
        if not self.instance.pk and not (phone and data.get("name")):
            raise forms.ValidationError("Enter a name and a mobile number.")
        double = same_person(phone, email).exclude(pk=self.instance.pk).first()
        if double:
            mine = self.user.is_superuser or double.assigned_to_id == self.user.pk
            raise forms.ValidationError(f"This person is already a lead: {double}." if mine else "This person is already with another admin. Ask the main admin.")
        return data


@admin.register(Lead)
class LeadAdmin(AssignedAdmin):
    scope = "lead_scope"
    form = LeadForm
    list_display = ["title", "contact", "status", "last_note", "source", "created_at"]
    list_editable = ["status"]
    list_filter = ["status", "source", "newsletter"]
    search_fields = ["name", "phone", "email", "message"]
    readonly_fields = ["created_at"]
    inlines = [NoteInline]

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("notes")

    def get_fields(self, request, obj=None):
        fields = ["name", "phone", "email", "source", "newsletter", "message", "status"]
        return [*fields, *(["assigned_to"] if request.user.is_superuser else []), *(["created_at"] if obj else [])]

    def get_form(self, request, obj=None, change=False, **kwargs):
        form = super().get_form(request, obj, change=change, **kwargs)
        return type("LeadForm", (form,), {"user": request.user})

    def save_model(self, request, obj, form, change):
        if not change and not request.user.is_superuser:
            obj.assigned_to = request.user
        super().save_model(request, obj, form, change)

    def save_formset(self, request, form, formset, change):
        for row in formset.forms:
            if not row.instance.pk:
                row.instance.by = person(request.user)
        super().save_formset(request, form, formset, change)

    @admin.display(description="lead", ordering="name")
    def title(self, obj):
        return format_html("{}<br><small>{}</small>", obj, obj.message) if obj.message else str(obj)

    @admin.display(description="contact")
    def contact(self, obj):
        if not obj.phone:
            return obj.email or "-"
        hello = quote(f"Hi {obj.name or 'there'}, this is GOGOCamping. ")
        return format_html(
            '{0}<br><a href="tel:+91{0}">Call</a> · <a href="https://wa.me/91{0}?text={1}" target="_blank" rel="noopener">WhatsApp</a>', obj.phone, hello,
        )

    @admin.display(description="last note")
    def last_note(self, obj):
        notes = list(obj.notes.all())
        return f"{notes[-1].by}: {notes[-1].text}" if notes else "-"
