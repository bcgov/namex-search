"""Tests for the cloud run ID token helper."""

import json
from unittest.mock import MagicMock, patch

import pytest

from namex_solr_importer.utils import cloud_run_auth

WIF_SA = "sa-solr-importer@a083gt-dev.iam.gserviceaccount.com"
WIF_INFO = {
    "type": "external_account",
    "audience": "//iam.googleapis.com/projects/1/locations/global/workloadIdentityPools/p/providers/x",
    "subject_token_type": "urn:ietf:params:oauth:token-type:jwt",
    "token_url": "https://sts.googleapis.com/v1/token",
    "credential_source": {"file": "/var/run/token"},
    "service_account_impersonation_url": (
        f"https://iamcredentials.googleapis.com/v1/projects/-/serviceAccounts/{WIF_SA}:generateAccessToken"
    ),
}


@pytest.fixture(autouse=True)
def reset_cache(app):
    """Clear the token cache and restore config between tests."""
    cloud_run_auth._cache.update({"token": None, "expires": 0.0})
    old = dict(app.config)
    app.config["SOLR_API_URL"] = "https://namex-solr-api-dev.example.run.app/api/v1"
    yield
    app.config.clear()
    app.config.update(old)
    cloud_run_auth._cache.update({"token": None, "expires": 0.0})


def _creds_file(tmp_path, info):
    path = tmp_path / "secret.json"
    path.write_text(json.dumps(info), encoding="utf-8")
    return str(path)


def test_disabled_leaves_headers(app):
    """Without the flag no extra header is added."""
    app.config["SOLR_API_ID_TOKEN_ENABLED"] = False
    with app.app_context():
        assert cloud_run_auth.with_id_token({"Authorization": "Bearer kc"}) == {
            "Authorization": "Bearer kc"
        }


def test_wif_generates_id_token(app, tmp_path):
    """WIF creds call generateIdToken for the impersonated SA with the api's origin as audience."""
    app.config["SOLR_API_ID_TOKEN_ENABLED"] = True
    app.config["GOOGLE_APPLICATION_CREDENTIALS_NAMEX"] = _creds_file(tmp_path, WIF_INFO)
    session = MagicMock()
    session.post.return_value.json.return_value = {"token": "id-token"}
    with (
        app.app_context(),
        patch.object(
            cloud_run_auth.google.auth,
            "load_credentials_from_dict",
            return_value=(MagicMock(), None),
        ) as load,
        patch.object(cloud_run_auth, "AuthorizedSession", return_value=session),
    ):
        headers = cloud_run_auth.with_id_token({"Authorization": "Bearer kc"})
        cloud_run_auth.with_id_token({"Authorization": "Bearer kc"})

    assert headers == {
        "Authorization": "Bearer kc",
        "X-Serverless-Authorization": "Bearer id-token",
    }
    loaded = load.call_args.args[0]
    assert "service_account_impersonation_url" not in loaded
    url = session.post.call_args.args[0]
    assert url.endswith(f"/serviceAccounts/{WIF_SA}:generateIdToken")
    assert session.post.call_args.kwargs["json"]["audience"] == (
        "https://namex-solr-api-dev.example.run.app"
    )
    assert session.post.call_count == 1  # second call uses the cache


def test_service_account_key(app, tmp_path):
    """A plain SA key file mints the ID token directly."""
    app.config["SOLR_API_ID_TOKEN_ENABLED"] = True
    app.config["GOOGLE_APPLICATION_CREDENTIALS_NAMEX"] = _creds_file(
        tmp_path, {"type": "service_account"}
    )
    creds = MagicMock(token="sa-id-token")
    with (
        app.app_context(),
        patch.object(
            cloud_run_auth.service_account.IDTokenCredentials,
            "from_service_account_info",
            return_value=creds,
        ) as from_info,
    ):
        assert cloud_run_auth.get_id_token() == "sa-id-token"
    assert from_info.call_args.kwargs["target_audience"] == (
        "https://namex-solr-api-dev.example.run.app"
    )
