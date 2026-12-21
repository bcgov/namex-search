"""Google ID token for calling the namex solr api when it requires Cloud Run IAM auth.

The importer runs on OpenShift and reaches GCP through Workload Identity Federation (WIF).
The WIF principal has token creator on the importer service account, so it can ask the
IAM credentials API for an ID token for that account. The token goes in
X-Serverless-Authorization so the keycloak token in Authorization still reaches the api.
"""

import json
import time
from urllib.parse import urlparse

import google.auth
from flask import current_app
from google.auth.transport.requests import AuthorizedSession, Request
from google.oauth2 import service_account

CLOUD_PLATFORM_SCOPE = "https://www.googleapis.com/auth/cloud-platform"
GENERATE_ID_TOKEN_URL = "https://iamcredentials.googleapis.com/v1/projects/-/serviceAccounts/{sa}:generateIdToken"
TOKEN_TTL_SECONDS = 50 * 60  # google ID tokens last 1 hour

_cache: dict = {"token": None, "expires": 0.0}


def _audience() -> str:
    url = urlparse(current_app.config["SOLR_API_URL"])
    return f"{url.scheme}://{url.netloc}"


def _sa_from_impersonation_url(url: str) -> str:
    # .../serviceAccounts/<email>:generateAccessToken
    return url.rsplit("/serviceAccounts/", 1)[1].split(":", 1)[0]


def _fetch_id_token() -> str:
    path = current_app.config["GOOGLE_APPLICATION_CREDENTIALS_NAMEX"]
    with open(path, encoding="utf-8") as file:
        info = json.load(file)
    audience = _audience()

    if info.get("type") == "service_account":
        creds = service_account.IDTokenCredentials.from_service_account_info(
            info, target_audience=audience
        )
        creds.refresh(Request())
        return creds.token

    sa_email = current_app.config.get(
        "SOLR_API_INVOKER_SA"
    ) or _sa_from_impersonation_url(info["service_account_impersonation_url"])
    # call the IAM credentials api as the WIF principal itself, which holds token creator on the SA
    info.pop("service_account_impersonation_url", None)
    info.pop("service_account_impersonation", None)
    creds, _ = google.auth.load_credentials_from_dict(
        info, scopes=[CLOUD_PLATFORM_SCOPE]
    )
    resp = AuthorizedSession(creds).post(
        GENERATE_ID_TOKEN_URL.format(sa=sa_email),
        json={"audience": audience, "includeEmail": True},
        timeout=20,
    )
    resp.raise_for_status()
    return resp.json()["token"]


def get_id_token() -> str | None:
    """Return a cached ID token for the solr api, or None when the feature is off."""
    if not current_app.config.get("SOLR_API_ID_TOKEN_ENABLED"):
        return None
    if not _cache["token"] or time.time() >= _cache["expires"]:
        _cache["token"] = _fetch_id_token()
        _cache["expires"] = time.time() + TOKEN_TTL_SECONDS
    return _cache["token"]


def with_id_token(headers: dict) -> dict:
    """Add the Cloud Run ID token header when enabled."""
    if token := get_id_token():
        return {**headers, "X-Serverless-Authorization": f"Bearer {token}"}
    return headers
