"""Sign in with Google ("Continue with Google") for patients.

Two ways in, both checked here before anyone is signed in:
  - an access token: SMARTCARE's own button opens Google's sign-in window (google.accounts.oauth2). The server
    asks Google (tokeninfo) whether the token is valid and was made for SMARTCARE (GOOGLE_CLIENT_ID), then asks
    Google (userinfo) for the account's name and e-mail address.
  - an ID token ("credential") from Google's ready-made button: the server checks Google's signature, that it
    was made for SMARTCARE, that it has not expired.
In both cases Google must have verified the e-mail address.

GOOGLE_CLIENT_ID is not a secret: Google shows it in every sign-in window. Without it the button is not shown.
"""
from __future__ import annotations

import hashlib
import re
from typing import Any

import requests

from app.config.settings import settings
from app.services import integration_health

GOOGLE_ISSUERS = {"accounts.google.com", "https://accounts.google.com"}
TOKENINFO_URL = "https://oauth2.googleapis.com/tokeninfo"
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
_ACCESS_TOKEN = re.compile(r"^[A-Za-z0-9._~+/=-]{20,4096}$")
_DID_NOT_WORK = "Google sign-in did not work. Please try again."
_UNREACHABLE = "Google could not be reached. Please try again, or sign in with your password."


class GoogleSigninRefused(Exception):
    def __init__(self, code: str, message: str, status: int = 401):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def google_signin_configured() -> bool:
    return bool(settings.GOOGLE_CLIENT_ID)


def _verify_with_google(credential: str) -> dict[str, Any]:
    """Checks the signature with Google's public keys and the audience; raises ValueError when it is wrong."""
    from google.auth.transport import requests as google_requests
    from google.oauth2 import id_token

    return id_token.verify_oauth2_token(credential, google_requests.Request(), settings.GOOGLE_CLIENT_ID, clock_skew_in_seconds=10)


def google_identity(credential: str) -> dict[str, str]:
    """{"email", "name", "account"} of the Google account behind a credential, or GoogleSigninRefused.
    "account" is a fingerprint of Google's account number, kept so that a reused e-mail address is noticed."""
    if not isinstance(credential, str) or not 100 <= len(credential) <= 5000:
        raise GoogleSigninRefused("GOOGLE_TOKEN_INVALID", "Google sign-in did not work. Please try again.")
    from google.auth import exceptions as google_errors

    try:
        claims = _verify_with_google(credential)
    except google_errors.TransportError as err:  # Google's public keys could not be fetched
        integration_health.record("google_signin", False, f"Google's keys could not be read ({type(err).__name__})")
        raise GoogleSigninRefused("GOOGLE_UNREACHABLE", "Google could not be reached. Please try again, or sign in with your password.", 503)
    except (ValueError, google_errors.GoogleAuthError):  # bad signature, other app, other issuer, expired, malformed
        integration_health.record("google_signin", False, "A Google sign-in token was refused")
        raise GoogleSigninRefused("GOOGLE_TOKEN_INVALID", _DID_NOT_WORK)
    except Exception as err:  # anything else on the way to Google
        integration_health.record("google_signin", False, f"Google's keys could not be read ({type(err).__name__})")
        raise GoogleSigninRefused("GOOGLE_UNREACHABLE", "Google could not be reached. Please try again, or sign in with your password.", 503)
    if claims.get("iss") not in GOOGLE_ISSUERS or not claims.get("sub"):
        raise GoogleSigninRefused("GOOGLE_TOKEN_INVALID", _DID_NOT_WORK)
    return _identity(claims)


def _ask_google(url: str, **kwargs) -> requests.Response:
    try:
        return requests.get(url, timeout=10, **kwargs)
    except requests.RequestException as err:
        integration_health.record("google_signin", False, f"Google could not be reached ({type(err).__name__})")
        raise GoogleSigninRefused("GOOGLE_UNREACHABLE", _UNREACHABLE, 503)


def _json(answer: requests.Response) -> dict[str, Any]:
    try:
        data = answer.json()
    except ValueError:
        data = None
    return data if isinstance(data, dict) else {}


def _refused(detail: str) -> GoogleSigninRefused:
    integration_health.record("google_signin", False, detail)
    return GoogleSigninRefused("GOOGLE_TOKEN_INVALID", _DID_NOT_WORK)


def google_identity_from_access_token(access_token: str) -> dict[str, str]:
    """Like google_identity, for the access token that SMARTCARE's own Google button receives."""
    if not isinstance(access_token, str) or not _ACCESS_TOKEN.match(access_token):
        raise GoogleSigninRefused("GOOGLE_TOKEN_INVALID", _DID_NOT_WORK)
    info = _ask_google(TOKENINFO_URL, params={"access_token": access_token})
    if info.status_code >= 500:
        raise GoogleSigninRefused("GOOGLE_UNREACHABLE", _UNREACHABLE, 503)
    if info.status_code != 200:
        raise _refused("Google did not know a sign-in token")
    token = _json(info)
    # The token must have been made for SMARTCARE: a token another app received must never sign anyone in here.
    if token.get("aud") != settings.GOOGLE_CLIENT_ID:
        raise _refused("A sign-in token made for another app was refused")
    try:
        alive = int(token.get("expires_in") or 0) > 0
    except (TypeError, ValueError):
        alive = False
    if not alive or not token.get("sub"):
        raise _refused("An expired sign-in token was refused")
    profile = _ask_google(USERINFO_URL, headers={"Authorization": f"Bearer {access_token}"})
    if profile.status_code >= 500:
        raise GoogleSigninRefused("GOOGLE_UNREACHABLE", _UNREACHABLE, 503)
    account = _json(profile) if profile.status_code == 200 else {}
    if account.get("sub") != token["sub"]:
        raise _refused("Google's answers did not belong to the same account")
    return _identity(account)


def _identity(claims: dict[str, Any]) -> dict[str, str]:
    email = (claims.get("email") or "").strip().lower()
    if not email or claims.get("email_verified") is not True:
        raise GoogleSigninRefused("GOOGLE_EMAIL_NOT_VERIFIED", "Google has not confirmed the e-mail address of this account. Please use another account or sign in with a password.", 403)
    integration_health.record("google_signin", True, "Google confirmed a sign-in")
    name = " ".join((claims.get("name") or "").split())[:120]
    return {"email": email, "name": name if len(name) >= 2 else email.split("@")[0][:120], "account": account_fingerprint(claims["sub"])}


def account_fingerprint(sub: str) -> str:
    return hashlib.sha256(f"google:{sub}".encode()).hexdigest()
