"""Delivery terms chosen from the Incoterms master table (SIT-06).

Suppliers and purchase orders hold the same three values: the rule's code, its
version and the named place. The code and version are a foreign key to
``incoterm``, so only listed rules can be stored.
"""

from __future__ import annotations

import builtins
from typing import NamedTuple, Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import UnprocessableError
from app.domains.partners.models import INCOTERM_LOCATION_MAX_LENGTH, Incoterm

INCOTERM_FIELDS = frozenset({"incoterm_code", "incoterm_version", "incoterm_location"})


class IncotermChoice(NamedTuple):
    """The delivery terms on one record; all three are None when there are none."""

    code: str | None = None
    version: str | None = None
    location: str | None = None

    @property
    def printed(self) -> str | None:
        """The form printed on documents, such as ``DAP Crewe (Incoterms 2020)``."""

        if self.code is None:
            return None
        return f"{' '.join(filter(None, (self.code, self.location)))} (Incoterms {self.version})"


NO_INCOTERM = IncotermChoice()


class _HoldsIncoterm(Protocol):
    @property
    def incoterm_code(self) -> str | None: ...
    @property
    def incoterm_version(self) -> str | None: ...
    @property
    def incoterm_location(self) -> str | None: ...


def incoterm_choice(record: _HoldsIncoterm) -> IncotermChoice:
    return IncotermChoice(record.incoterm_code, record.incoterm_version, record.incoterm_location)


class IncotermService:
    def __init__(self, session: Session) -> None:
        self._session = session

    def list(self) -> builtins.list[Incoterm]:
        """Every rule, newest version first, in the order the ICC publishes them."""

        return builtins.list(
            self._session.execute(
                select(Incoterm).order_by(Incoterm.version.desc(), Incoterm.sort_order)
            ).scalars()
        )

    def validate(
        self, choice: IncotermChoice, *, current: IncotermChoice | None = None
    ) -> IncotermChoice:
        """Return the cleaned terms, or refuse anything not on the active list.

        Terms the record already holds are kept as they are, so a rule that has
        since been deactivated does not block other changes.
        """

        clean = IncotermChoice(
            (choice.code or "").strip().upper() or None,
            (choice.version or "").strip() or None,
            (choice.location or "").strip() or None,
        )
        if clean == current:
            return clean
        if clean.code is None or clean.version is None:
            if any(clean):
                raise UnprocessableError(
                    "Choose the delivery term and its version from the list.",
                    details={"field": "incoterm_code"},
                )
            return clean
        rule = self._session.get(Incoterm, (clean.code, clean.version))
        same_rule = current is not None and clean[:2] == current[:2]
        if rule is None or not (rule.is_active or same_rule):
            raise UnprocessableError(
                f"{clean.code} {clean.version} is not an active delivery term.",
                details={"field": "incoterm_code"},
            )
        if rule.requires_named_place and clean.location is None:
            raise UnprocessableError(
                f"{clean.code} needs a named place.", details={"field": "incoterm_location"}
            )
        if clean.location is not None and len(clean.location) > INCOTERM_LOCATION_MAX_LENGTH:
            raise UnprocessableError(
                f"incoterm_location must be at most {INCOTERM_LOCATION_MAX_LENGTH} characters.",
                details={"field": "incoterm_location"},
            )
        return clean
