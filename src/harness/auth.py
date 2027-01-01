"""Minimal local bearer-token authentication and RBAC for the single-MacBook MVP control plane.

Derives `org_id`, `principal.id`, and `role` (`operator` vs `approver`) strictly from bearer tokens
loaded from environment variables or explicit configuration — never from the request body.
"""
from __future__ import annotations

import hmac
import json
import os
from dataclasses import dataclass
from typing import Literal

Role = Literal["operator", "approver"]
VALID_ROLES = ("operator", "approver")


@dataclass(frozen=True)
class AuthPrincipal:
    id: str
    org_id: str
    role: Role

    def __post_init__(self) -> None:
        if self.role not in VALID_ROLES:
            raise ValueError(f"unsupported role {self.role!r}; expected one of {VALID_ROLES}")


class TokenStore:
    """In-memory bearer token registry with constant-time comparison."""

    def __init__(self, tokens: dict[str, AuthPrincipal] | None = None) -> None:
        self._tokens: list[tuple[str, AuthPrincipal]] = []
        for token, principal in (tokens or {}).items():
            if not token:
                raise ValueError("bearer token must be non-empty")
            self._tokens.append((token, principal))

    def register(self, token: str, principal: AuthPrincipal) -> None:
        if not token:
            raise ValueError("bearer token must be non-empty")
        self._tokens = [(t, p) for t, p in self._tokens if not hmac.compare_digest(t, token)]
        self._tokens.append((token, principal))

    def resolve(self, authorization_header: str | None) -> AuthPrincipal | None:
        """Validate an `Authorization: Bearer <token>` header and return the matching principal, or None."""
        if not authorization_header:
            return None
        parts = authorization_header.strip().split(" ", 1)
        if len(parts) != 2 or parts[0].lower() != "bearer":
            return None
        candidate = parts[1].strip()
        if not candidate:
            return None
        matched: AuthPrincipal | None = None
        for token, principal in self._tokens:
            if hmac.compare_digest(candidate, token):
                matched = principal
        return matched

    @property
    def configured(self) -> bool:
        return bool(self._tokens)

    @classmethod
    def from_env(cls) -> "TokenStore":
        """Build a TokenStore from environment variables.

        Supported vars:
          * HARNESS_ORG_ID (default: "org-default")
          * HARNESS_OPERATOR_TOKEN / HARNESS_OPERATOR_ID (default id: "operator")
          * HARNESS_APPROVER_TOKEN / HARNESS_APPROVER_ID (default id: "approver")
          * HARNESS_TOKENS_JSON: optional JSON list of {"token", "id", "org_id", "role"}
        """
        store = cls()
        default_org = os.environ.get("HARNESS_ORG_ID", "org-default")
        op_tok = os.environ.get("HARNESS_OPERATOR_TOKEN", "")
        if op_tok:
            op_id = os.environ.get("HARNESS_OPERATOR_ID", "operator")
            store.register(op_tok, AuthPrincipal(id=op_id, org_id=default_org, role="operator"))
        ap_tok = os.environ.get("HARNESS_APPROVER_TOKEN", "")
        if ap_tok:
            ap_id = os.environ.get("HARNESS_APPROVER_ID", "approver")
            store.register(ap_tok, AuthPrincipal(id=ap_id, org_id=default_org, role="approver"))
        raw_json = os.environ.get("HARNESS_TOKENS_JSON", "")
        if raw_json:
            entries = json.loads(raw_json)
            if not isinstance(entries, list):
                raise ValueError("HARNESS_TOKENS_JSON must be a JSON array")
            for entry in entries:
                store.register(
                    str(entry["token"]),
                    AuthPrincipal(
                        id=str(entry["id"]),
                        org_id=str(entry["org_id"]),
                        role=entry["role"],
                    ),
                )
        return store
