"""Isolated service-level tests for Owner role authorization (no database access)."""

from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.schemas.dto import MemberInviteRequest, MemberRoleUpdateRequest
from app.services import org_service


class FakeDB:
    def __init__(self):
        self.info = {}
        self.commits = 0
        self.rollbacks = 0
        self.added = []

    def add(self, value):
        self.added.append(value)

    def flush(self):
        return None

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


class FakeRepo:
    def __init__(self, *, actor_role="Owner", membership=None, owner_count=2, target_user=None, existing_membership=None):
        self.actor_role = actor_role
        self.membership = membership
        self.owner_count = owner_count
        self.target_user = target_user
        self.existing_membership = existing_membership
        self.locked_org = None

    def lock_organization(self, org_id):
        self.locked_org = org_id
        return SimpleNamespace(id=org_id)

    def get_active_member_role(self, org_id, user_id):
        return self.actor_role

    def get_member_by_id(self, org_id, member_id):
        return self.membership

    def count_active_owners(self, org_id):
        return self.owner_count

    def get_user_by_email(self, email):
        return self.target_user

    def get_active_invitation(self, org_id, email, now):
        return None

    def get_membership(self, org_id, user_id):
        return self.existing_membership


@pytest.fixture
def setup_org_service(monkeypatch):
    db = FakeDB()
    org_id = uuid4()
    actor = SimpleNamespace(id=uuid4())
    repo = FakeRepo()
    monkeypatch.setattr(org_service, "OrgRepository", lambda _db: repo)
    monkeypatch.setattr(org_service, "set_rls_context", lambda *_args, **_kwargs: None)

    @contextmanager
    def fake_rls_scope(*_args, **_kwargs):
        yield

    monkeypatch.setattr(org_service, "rls_context_scope", fake_rls_scope)
    monkeypatch.setattr(org_service, "write_audit_log", lambda *_args, **_kwargs: None)
    return db, org_id, actor, repo


def test_owner_can_promote_member_and_audit_commits(setup_org_service):
    db, org_id, actor, repo = setup_org_service
    member = SimpleNamespace(id=uuid4(), role="Staff", user=SimpleNamespace(is_active=True))
    repo.membership = member

    result = org_service.update_member_role(
        db, org_id, member.id, actor, MemberRoleUpdateRequest(role="Owner")
    )

    assert result["role"] == "Owner"
    assert db.commits == 1
    assert repo.locked_org == org_id


@pytest.mark.parametrize(
    ("actor_role", "old_role", "next_role"),
    [("Admin", "Staff", "Owner"), ("Admin", "Owner", "Staff"), ("Staff", "Staff", "Admin"), ("Viewer", "Staff", "Admin")],
)
def test_non_owner_cannot_grant_or_manage_owner_roles(setup_org_service, actor_role, old_role, next_role):
    db, org_id, actor, repo = setup_org_service
    repo.actor_role = actor_role
    member = SimpleNamespace(id=uuid4(), role=old_role, user=SimpleNamespace(is_active=True))
    repo.membership = member

    with pytest.raises(HTTPException) as exc:
        org_service.update_member_role(
            db, org_id, member.id, actor, MemberRoleUpdateRequest(role=next_role)
        )
    assert exc.value.status_code == 403
    assert db.commits == 0
    assert db.rollbacks == 1


@pytest.mark.parametrize("self_change", [False, True])
def test_owner_can_demote_only_when_another_active_owner_remains(setup_org_service, self_change):
    db, org_id, actor, repo = setup_org_service
    member = SimpleNamespace(id=uuid4(), role="Owner", user=SimpleNamespace(is_active=True))
    if self_change:
        member.user_id = actor.id
    repo.membership = member
    repo.owner_count = 2

    result = org_service.update_member_role(
        db, org_id, member.id, actor, MemberRoleUpdateRequest(role="Admin")
    )

    assert result["role"] == "Admin"
    assert db.commits == 1


def test_last_active_owner_cannot_demote_self_or_another_owner(setup_org_service):
    db, org_id, actor, repo = setup_org_service
    member = SimpleNamespace(id=uuid4(), role="Owner", user=SimpleNamespace(is_active=True))
    repo.membership = member
    repo.owner_count = 1

    with pytest.raises(HTTPException) as exc:
        org_service.update_member_role(
            db, org_id, member.id, actor, MemberRoleUpdateRequest(role="Staff")
        )
    assert exc.value.status_code == 409
    assert member.role == "Owner"
    assert db.rollbacks == 1


def test_cross_organization_member_lookup_is_scoped(setup_org_service):
    db, org_id, actor, repo = setup_org_service
    repo.membership = None

    with pytest.raises(HTTPException) as exc:
        org_service.update_member_role(db, org_id, uuid4(), actor, MemberRoleUpdateRequest(role="Staff"))
    assert exc.value.status_code == 404
    assert repo.locked_org == org_id


@pytest.mark.parametrize("actor_role", ["Admin", "Staff", "Viewer"])
def test_only_owner_can_invite_owner(setup_org_service, actor_role):
    db, org_id, actor, repo = setup_org_service
    repo.actor_role = actor_role
    repo.target_user = SimpleNamespace(id=uuid4(), email="member@example.test", full_name="Member", is_active=True)

    with pytest.raises(HTTPException) as exc:
        org_service.invite_member(
            db,
            org_id,
            actor,
            MemberInviteRequest(email="member@example.test", role="Owner"),
        )
    assert exc.value.status_code == 403
    assert db.commits == 0
    assert db.rollbacks == 1


def test_owner_can_add_registered_user_without_changing_password(setup_org_service):
    db, org_id, actor, repo = setup_org_service
    original_hash = "existing-password-hash"
    repo.target_user = SimpleNamespace(
        id=uuid4(), email="member@example.test", full_name="Member", is_active=True,
        password_hash=original_hash,
    )

    result = org_service.invite_member(
        db,
        org_id,
        actor,
        MemberInviteRequest(email="member@example.test", role="Owner"),
    )

    assert result["role"] == "Owner"
    assert repo.target_user.password_hash == original_hash
    assert len(db.added) == 1
    assert isinstance(db.added[0], org_service.OrganizationUser)
    assert db.commits == 1


def test_unknown_email_does_not_create_account(setup_org_service):
    db, org_id, actor, repo = setup_org_service

    result = org_service.invite_member(
        db, org_id, actor, MemberInviteRequest(email="unknown@example.test", role="Staff")
    )

    assert result["status"] == "pending"
    assert result["email"] == "unknown@example.test"
    assert len(db.added) == 1
    assert isinstance(db.added[0], org_service.OrganizationInvitation)
    assert db.added[0].email == "unknown@example.test"
    assert db.commits == 1


def test_invite_schema_has_no_password_and_rejects_password_input():
    assert "password" not in MemberInviteRequest.model_fields
    with pytest.raises(ValidationError):
        MemberInviteRequest(email="member@example.test", password="example-only")


def test_duplicate_membership_is_rejected_without_mutation(setup_org_service):
    db, org_id, actor, repo = setup_org_service
    repo.target_user = SimpleNamespace(
        id=uuid4(), email="member@example.test", full_name="Member", is_active=True,
        password_hash="existing-password-hash",
    )
    repo.existing_membership = SimpleNamespace(id=uuid4())

    with pytest.raises(HTTPException) as exc:
        org_service.invite_member(
            db, org_id, actor, MemberInviteRequest(email="member@example.test", role="Staff")
        )

    assert exc.value.status_code == 409
    assert db.added == []
    assert db.commits == 0
    assert db.rollbacks == 1


def test_audit_failure_rolls_back_membership_change(setup_org_service, monkeypatch):
    db, org_id, actor, repo = setup_org_service
    member = SimpleNamespace(id=uuid4(), role="Staff", user=SimpleNamespace(is_active=True))
    repo.membership = member
    monkeypatch.setattr(org_service, "write_audit_log", lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("audit failed")))

    with pytest.raises(RuntimeError, match="audit failed"):
        org_service.update_member_role(db, org_id, member.id, actor, MemberRoleUpdateRequest(role="Admin"))
    assert db.commits == 0
    assert db.rollbacks == 1


def test_registration_and_migration_preserve_first_owner_bootstrap():
    backend_root = Path(__file__).resolve().parents[2]
    auth_source = (backend_root / "app" / "services" / "auth_service.py").read_text(encoding="utf-8")
    migration = (backend_root / "migrations" / "versions" / "0008_owner_role_authorization.py").read_text(encoding="utf-8")
    assert 'role="Owner"' in auth_source
    assert "member_count = 0" in migration
    assert "NEW.user_id = actor_id" in migration
    assert "trg_organization_users_owner_guard" in migration


def test_database_migration_contains_serialized_owner_guard():
    backend_root = Path(__file__).resolve().parents[2]
    migration = (backend_root / "migrations" / "versions" / "0008_owner_role_authorization.py").read_text(encoding="utf-8")
    assert "FOR UPDATE" in migration
    assert "trg_users_owner_deactivation_guard" in migration
    assert "projected_owners < 1" in migration
