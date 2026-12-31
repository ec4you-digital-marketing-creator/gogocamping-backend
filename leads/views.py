import json
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .models import Lead
from .service import came_in

SIGN_UPS_PER_HOUR = 200  # for all visitors together: a stop for junk


@csrf_exempt  # called by the website's server, without cookies
@require_POST
def newsletter(request):
    try:
        email = json.loads(request.body)["email"].strip()
        validate_email(email)
    except (ValueError, KeyError, TypeError, AttributeError, ValidationError):
        return JsonResponse({"error": "Please check the email address."}, status=400)
    if Lead.objects.filter(source=Lead.Source.NEWSLETTER, created_at__gte=timezone.now() - timedelta(hours=1)).count() >= SIGN_UPS_PER_HOUR:
        return JsonResponse({"error": "Please try again later."}, status=429)
    came_in(Lead.Source.NEWSLETTER, email=email)
    return JsonResponse({"ok": True})
