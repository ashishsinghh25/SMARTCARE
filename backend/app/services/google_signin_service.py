"""Sign in with Google ("Continue with Google") for patients.

The page shows Google's own button. Google checks the person and gives the page a signed ID token; the
server checks Google's signature, that the token was made for SMARTCARE (GOOGLE_CLIENT_ID), that it has
not expired and that Google has verified the e-mail address. Only then is the person signed in.

GOOGLE_CLIENT_ID is not a secret: Google shows it in every sign-in window. Without it the button is not shown.
"""
from __future__ import annotations

import hashlib
from typing import Any

from app.config.settings import settings
from app.services import integration_health

GOOGLE_ISSUERS = {"accounts.google.com", "https://accounts.google.com"}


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
        raise GoogleSigninRefused("GOOGLE_TOKEN_INVALID", "Google sign-in did not work. Please try again.")
    except Exception as err:  # anything else on the way to Google
        integration_health.record("google_signin", False, f"Google's keys could not be read ({type(err).__name__})")
        raise GoogleSigninRefused("GOOGLE_UNREACHABLE", "Google could not be reached. Please try again, or sign in with your password.", 503)
    if claims.get("iss") not in GOOGLE_ISSUERS or not claims.get("sub"):
        raise GoogleSigninRefused("GOOGLE_TOKEN_INVALID", "Google sign-in did not work. Please try again.")
    email = (claims.get("email") or "").strip().lower()
    if not email or claims.get("email_verified") is not True:
        raise GoogleSigninRefused("GOOGLE_EMAIL_NOT_VERIFIED", "Google has not confirmed the e-mail address of this account. Please use another account or sign in with a password.", 403)
    integration_health.record("google_signin", True, "Google confirmed a sign-in")
    name = " ".join((claims.get("name") or "").split())[:120]
    return {"email": email, "name": name if len(name) >= 2 else email.split("@")[0][:120], "account": account_fingerprint(claims["sub"])}


def account_fingerprint(sub: str) -> str:
    return hashlib.sha256(f"google:{sub}".encode()).hexdigest()
