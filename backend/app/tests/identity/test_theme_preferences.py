"""Display preference tests: colour set, light or dark mode, and density."""

from __future__ import annotations

from typing import cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import UnprocessableError
from app.domains.identity.context import ActorContext
from app.domains.identity.models import THEMES, AppUser
from app.domains.identity.service import UserService
from app.tests.identity.conftest import create_role, create_user, sign_in

PASSWORD = "password-123456"
REMOVED_THEMES = (
    "as400",
    "classic",
    "nord",
    "gruvbox",
    "solarized",
    "meridian",
    "cobalt",
    "petrol",
)


def test_theme_preferences_accept_shipped_themes_and_persist(
    identity_client: TestClient,
    identity_session: Session,
    platform_engine: Engine,
) -> None:
    create_role(identity_session, code="BASIC", permission_codes=["dashboard:view"])
    user = create_user(
        identity_session,
        login="theme-shipped",
        password=PASSWORD,
        role_codes=["BASIC"],
    )
    user_id = user.id
    sign_in(identity_client, platform_engine, "theme-shipped", PASSWORD)

    for theme in ("standard", "colour-blind"):
        updated = identity_client.patch(
            "/api/v1/auth/preferences",
            json={"theme": theme, "theme_mode": "dark"},
        )
        assert updated.status_code == 200, updated.text
        body = updated.json()
        assert body["status"] == "authenticated"
        assert body["user"]["theme"] == theme
        assert body["user"]["theme_mode"] == "dark"

        identity_session.expire_all()
        stored = identity_session.get(AppUser, user_id)
        assert stored is not None
        assert stored.theme == theme
        assert stored.theme_mode == "dark"

        session = identity_client.get("/api/v1/auth/session")
        assert session.status_code == 200, session.text
        assert session.json()["user"]["theme"] == theme

    mode_only = identity_client.patch(
        "/api/v1/auth/preferences",
        json={"theme_mode": "light"},
    )
    assert mode_only.status_code == 200, mode_only.text
    assert mode_only.json()["user"]["theme"] == "colour-blind"
    assert mode_only.json()["user"]["theme_mode"] == "light"

    for rejected in (*REMOVED_THEMES, "not-a-theme"):
        invalid = identity_client.patch(
            "/api/v1/auth/preferences",
            json={"theme": rejected},
        )
        assert invalid.status_code == 422, rejected
        identity_session.expire_all()
        unchanged = identity_session.get(AppUser, user_id)
        assert unchanged is not None
        assert unchanged.theme == "colour-blind"
        assert unchanged.theme_mode == "light"


def test_set_display_preferences_accepts_shipped_themes_and_rejects_removed_values(
    seeded_identity: object,
    identity_session: Session,
) -> None:
    assert THEMES == ("standard", "colour-blind")
    create_role(identity_session, code="BASIC", permission_codes=["dashboard:view"])
    user = create_user(
        identity_session,
        login="theme-service",
        password=PASSWORD,
        role_codes=["BASIC"],
    )
    actor = ActorContext(
        user_id=user.id,
        login=user.login,
        display_name=user.display_name,
        permissions=frozenset({"identity:self"}),
    )
    service = UserService(identity_session, get_settings())

    for theme, mode in (("standard", "light"), ("colour-blind", "dark")):
        service.set_display_preferences(actor=actor, user=user, theme=theme, theme_mode=mode)
        assert user.theme == theme
        assert user.theme_mode == mode

    service.set_display_preferences(actor=actor, user=user, theme=None, theme_mode="light")
    assert user.theme == "colour-blind"
    assert user.theme_mode == "light"

    for rejected in (*REMOVED_THEMES, "unknown"):
        with pytest.raises(UnprocessableError, match=r"Unknown theme\."):
            service.set_display_preferences(actor=actor, user=user, theme=rejected, theme_mode=None)
        assert user.theme == "colour-blind"

    with pytest.raises(UnprocessableError):
        service.set_display_preferences(actor=actor, user=user, theme=None, theme_mode="sepia")
    assert user.theme_mode == "light"


def test_openapi_theme_enum_is_shipped_themes_only(client: TestClient) -> None:
    application = cast(FastAPI, client.app)
    schemas = application.openapi()["components"]["schemas"]
    for name in ("AuthUserOut", "UserOut", "DisplayPreferenceRequest"):
        theme_schema = schemas[name]["properties"]["theme"]
        branches = theme_schema["anyOf"]
        assert {"type": "null"} in branches, name
        non_null = [branch for branch in branches if branch.get("type") != "null"]
        assert len(non_null) == 1, name
        assert non_null[0].get("enum") == ["standard", "colour-blind"], name


def test_density_preference_persists_and_rejects_unknown_values(
    identity_client: TestClient,
    identity_session: Session,
    platform_engine: Engine,
) -> None:
    create_role(identity_session, code="BASIC", permission_codes=["dashboard:view"])
    user_id = create_user(
        identity_session,
        login="density-user",
        password=PASSWORD,
        role_codes=["BASIC"],
    ).id
    sign_in(identity_client, platform_engine, "density-user", PASSWORD)
    assert identity_client.get("/api/v1/auth/session").json()["user"]["density"] is None

    for density in ("compact", "comfy"):
        updated = identity_client.patch("/api/v1/auth/preferences", json={"density": density})
        assert updated.status_code == 200, updated.text
        assert updated.json()["user"]["density"] == density

    invalid = identity_client.patch("/api/v1/auth/preferences", json={"density": "tiny"})
    assert invalid.status_code == 422
    identity_session.expire_all()
    stored = identity_session.get(AppUser, user_id)
    assert stored is not None
    assert stored.density == "comfy"
    assert stored.theme is None


def test_UI_01_display_preferences_belong_to_the_user(
    identity_client: TestClient,
    identity_session: Session,
    platform_engine: Engine,
) -> None:
    create_role(identity_session, code="BASIC", permission_codes=["dashboard:view"])
    user_id, other_id = (
        create_user(identity_session, login=login, password=PASSWORD, role_codes=["BASIC"]).id
        for login in ("display-owner", "display-other")
    )
    sign_in(identity_client, platform_engine, "display-owner", PASSWORD)

    choice = {"theme": "colour-blind", "theme_mode": "dark", "density": "compact"}
    updated = identity_client.patch("/api/v1/auth/preferences", json=choice)
    assert updated.status_code == 200, updated.text

    identity_session.expire_all()
    owner = identity_session.get(AppUser, user_id)
    other = identity_session.get(AppUser, other_id)
    assert owner is not None and other is not None
    assert (owner.theme, owner.theme_mode, owner.density) == ("colour-blind", "dark", "compact")
    assert (other.theme, other.theme_mode, other.density) == (None, None, None)
