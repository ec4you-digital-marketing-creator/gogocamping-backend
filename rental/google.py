"""Sign-in with Google on the rental page: asks Google who a token belongs to."""
import json
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings

TOKEN_INFO = "https://oauth2.googleapis.com/tokeninfo"
USER_INFO = "https://openidconnect.googleapis.com/v1/userinfo"


class GoogleError(Exception):
    """The message is for the visitor."""


def ask_google(request):
    try:
        with urlopen(request, timeout=8) as response:
            return json.load(response)
    except HTTPError as error:
        raise GoogleError("Google did not accept this sign-in. Please try again.") from error
    except (OSError, ValueError) as error:
        raise GoogleError("Google cannot be reached right now. Please log in with your mobile number.") from error


def google_person(token):
    """The Google account (id, name, email) of an access token that was made for this website."""
    if not settings.GOOGLE_CLIENT_ID:
        raise GoogleError("Sign-in with Google is not switched on.")
    info = ask_google(Request(TOKEN_INFO, urlencode({"access_token": token}).encode()))
    if info.get("aud") != settings.GOOGLE_CLIENT_ID:  # a token of another website
        raise GoogleError("Google did not accept this sign-in. Please try again.")
    person = ask_google(Request(USER_INFO, headers={"Authorization": f"Bearer {token}"}))
    if not person.get("sub") or person.get("email_verified") is not True:
        raise GoogleError("This Google account has no verified email address.")
    return {"id": person["sub"], "name": person.get("name") or person["email"].partition("@")[0], "email": person["email"]}
