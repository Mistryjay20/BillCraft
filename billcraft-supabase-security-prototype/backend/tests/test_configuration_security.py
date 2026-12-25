from __future__ import annotations

import base64
import json

import pytest

from app.settings import Settings, is_expected_project_url, is_safe_supabase_api_key


def _legacy_jwt(role="anon", algorithm="HS256"):
    def segment(value):
        return base64.urlsafe_b64encode(json.dumps(value).encode()).rstrip(b"=").decode()
    return f"{segment({'alg': algorithm, 'typ': 'JWT'})}.{segment({'iss': 'supabase', 'role': role, 'exp': 2_000_000_000})}.synthetic-signature"


def test_publishable_key_shape_is_accepted_and_secret_shapes_are_rejected():
    assert is_safe_supabase_api_key("sb_publishable_test_key_123")
    assert not is_safe_supabase_api_key("sb_secret_test_key_123")
    assert not is_safe_supabase_api_key("sb_service_role_test_key")


def test_legacy_anon_jwt_requires_low_privilege_claim_shape():
    assert is_safe_supabase_api_key(_legacy_jwt())
    assert not is_safe_supabase_api_key(_legacy_jwt(role="service_role"))
    assert not is_safe_supabase_api_key(_legacy_jwt(role="anon", algorithm="none"))


def test_project_url_must_match_explicit_https_host():
    assert is_expected_project_url("https://prototype.supabase.co", "prototype.supabase.co")
    assert not is_expected_project_url("http://prototype.supabase.co", "prototype.supabase.co")
    assert not is_expected_project_url("https://other.supabase.co", "prototype.supabase.co")
    assert not is_expected_project_url("https://prototype.supabase.co/path", "prototype.supabase.co")


def test_partially_configured_or_privileged_settings_fail_with_sanitized_error(monkeypatch):
    with pytest.raises(ValueError, match="Invalid Supabase prototype configuration"):
        Settings("https://prototype.supabase.co", "prototype.supabase.co", "sb_secret_sensitive", 1, ())
    with pytest.raises(ValueError, match="Invalid Supabase prototype configuration"):
        Settings("https://attacker.invalid", "prototype.supabase.co", "sb_publishable_test", 1, ())


def test_backend_startup_rejects_separate_privileged_key_variable(monkeypatch):
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "synthetic-service-role-value")
    with pytest.raises(ValueError, match="Invalid Supabase prototype configuration"):
        Settings.from_environment()
