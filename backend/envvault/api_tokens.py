"""API_Token generation and hashing helpers.

Implements the raw<->hash pattern used elsewhere in the codebase
(Admin_Session's `generate_session_id`/`hash_session_id`,
`auth_dependencies.hash_admin_token`): a cryptographically random raw
token value is generated, returned to the caller exactly once, and only
its SHA-256 hash is ever persisted (Req 7.5, 7.6).

Token format (fixed, matches design.md's auth middleware section: "`evt_`
prefix + 43 url-safe base64 chars"): the literal prefix `evt_` followed by
`secrets.token_urlsafe(32)` (32 random bytes base64url-encoded without
padding, which is always 43 characters), for a 47-character total raw
token value.
"""

from __future__ import annotations

import hashlib
import secrets

#: Fixed literal prefix for every generated API_Token value, matching the
#: format design.md's External_API auth middleware validates against.
TOKEN_VALUE_PREFIX = "evt_"

#: Number of random bytes fed to `secrets.token_urlsafe`; produces exactly
#: 43 URL-safe base64 characters (no padding), matching design.md's fixed
#: API_Token format.
_RANDOM_BYTES = 32

#: Length of the unhashed `token_prefix` stored alongside the hash: the
#: `evt_` literal (4 chars) plus the first 8 characters of the random
#: part, enough to be recognizable in the Admin_UI without persisting a
#: meaningful fraction of the secret.
_DISPLAY_PREFIX_LENGTH = 12


def generate_api_token() -> str:
    """Generate a new raw API_Token value: `evt_` + 43 URL-safe base64 chars."""

    return TOKEN_VALUE_PREFIX + secrets.token_urlsafe(_RANDOM_BYTES)


def hash_api_token(raw_token: str) -> str:
    """Return the SHA-256 hex digest of `raw_token`, for storage/lookup."""

    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def token_display_prefix(raw_token: str) -> str:
    """Return the first `_DISPLAY_PREFIX_LENGTH` characters of `raw_token`.

    Stored unhashed as `APIToken.token_prefix` so the Admin_UI list view
    can show a recognizable identifier (e.g. `evt_a1b2...`) without
    persisting enough of the secret to be useful to an attacker.
    """

    return raw_token[:_DISPLAY_PREFIX_LENGTH]
