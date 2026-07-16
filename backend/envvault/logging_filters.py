"""SensitiveDataLogFilter: defense-in-depth backstop against secrets in logs.

Per design.md's "No-secrets-in-logs enforcement" note:

    the application logger is configured with a custom `logging.Filter`
    that raises in test/CI builds (and best-effort redacts in production)
    if a log record's rendered message matches a small set of known-
    sensitive value patterns (active Fernet tokens, active API_Token
    hashes' corresponding plaintext held only transiently in memory
    during creation, the Master_Key). This filter is a defense-in-depth
    backstop; the primary guarantee is architectural — Plaintext_Value,
    Encrypted_Value, full API_Token values, and the Master_Key are only
    ever passed as function arguments within the Encryption_Service/auth
    dependencies and are never interpolated into any log-formatting call
    in the codebase, verified by Property 12's test sweep of captured log
    output.

WHAT THIS FILTER DOES NOT GUARANTEE:
- It cannot discover a secret value it hasn't been told about. It has no
  way to know a live Master_Key, Fernet ciphertext, or API_Token value
  unless something explicitly registers it (see `register_sensitive_value`)
  or a static pattern is supplied at construction time. It is *not* a
  general-purpose secret scanner.
- It is a backstop, not the primary control. The primary guarantee that
  secrets never reach a log call is architectural: `AuditLogger` (see
  `envvault.audit`) and friends only ever accept structured, pre-sanitized
  fields, so there is no code path that could pass a raw secret into a log
  message in the first place. This filter exists purely to catch mistakes
  (e.g. a future contributor accidentally doing `logger.info(f"...{token}")`)
  before they ship, by failing loudly in test/CI.
- In production (`raise_on_match=False`), a match is redacted best-effort
  rather than raising, so logging never becomes a source of denial-of-
  service; the redaction is not a substitute for the architectural
  guarantee above.

USAGE:
    filt = SensitiveDataLogFilter(raise_on_match=True)
    filt.register_sensitive_value(master_key)
    logging.getLogger("envvault").addFilter(filt)

`register_sensitive_value` / `unregister_sensitive_value` provide an
extension point other code (or tests) can use to register a live secret
value for the duration of a request or a test, without needing a
request-scoped registry to already exist.
"""

from __future__ import annotations

import logging
import re
import threading


class SensitiveValueDetectedInLogs(Exception):
    """Raised (in `raise_on_match=True` mode) when a log record's rendered
    message matches a registered sensitive pattern or value.

    The exception message deliberately does not include the matched value
    or the offending log message, so raising this exception cannot itself
    leak the sensitive material it detected.
    """

    def __init__(self) -> None:
        super().__init__("Sensitive value detected in log output")


class SensitiveDataLogFilter(logging.Filter):
    """A `logging.Filter` that flags log records whose rendered message
    contains a known-sensitive value or matches a known-dangerous pattern.

    Two ways to configure what counts as "sensitive":

    1. `patterns`: a list of compiled regexes (or strings, compiled on
       construction) supplied at construction time — e.g. a Fernet-token
       shape (`^gAAAAA...`) or an `evt_`-prefixed API_Token shape. These
       are static, structural patterns that don't require knowing an
       actual runtime value.
    2. `register_sensitive_value(value)`: a runtime extension point for
       registering a *specific* live secret value (e.g. the current
       Master_Key, or a plaintext value briefly held during a request) so
       the filter can also catch verbatim occurrences of that exact value.
       Call `unregister_sensitive_value(value)` (or
       `clear_sensitive_values()`) once the value is no longer live, e.g.
       at the end of a request or a test, to avoid unbounded growth.

    In `raise_on_match=True` mode (intended for test/CI builds), a match
    raises `SensitiveValueDetectedInLogs` instead of allowing the record
    through — this fails the test/build loudly rather than silently
    shipping a leak. In `raise_on_match=False` mode (intended for
    production), a match's record is passed through with the message
    replaced by a fixed redaction marker instead of the original text, so
    logging failures never escalate into fatal errors in production but
    the sensitive content is still kept out of the final log output.
    """

    _REDACTED_MESSAGE = "[redacted: sensitive value detected in log message]"

    def __init__(
        self,
        patterns: list[str | re.Pattern[str]] | None = None,
        *,
        raise_on_match: bool = False,
    ) -> None:
        super().__init__()
        self._patterns: list[re.Pattern[str]] = [
            pattern if isinstance(pattern, re.Pattern) else re.compile(pattern)
            for pattern in (patterns or [])
        ]
        self._raise_on_match = raise_on_match
        self._lock = threading.Lock()
        self._sensitive_values: set[str] = set()

    def register_sensitive_value(self, value: str) -> None:
        """Register a live secret value to check for verbatim in future
        log records (e.g. the current Master_Key for the duration of the
        process, or a plaintext Variable value for the duration of a
        request/test).

        Ignores empty/`None`-ish values since matching on an empty string
        would flag every log record.
        """

        if not value:
            return
        with self._lock:
            self._sensitive_values.add(value)

    def unregister_sensitive_value(self, value: str) -> None:
        """Stop checking for `value`, e.g. once a request/test completes."""

        with self._lock:
            self._sensitive_values.discard(value)

    def clear_sensitive_values(self) -> None:
        """Remove all registered live sensitive values."""

        with self._lock:
            self._sensitive_values.clear()

    def filter(self, record: logging.LogRecord) -> bool:
        """Check `record`'s rendered message; enforce per `raise_on_match`.

        Returns `True` (allow the record through unchanged) when no match
        is found, or when a match is found and `raise_on_match` is False
        (after redacting the message in place). Raises
        `SensitiveValueDetectedInLogs` when a match is found and
        `raise_on_match` is True.
        """

        message = record.getMessage()

        if self._matches(message):
            if self._raise_on_match:
                raise SensitiveValueDetectedInLogs()
            # Best-effort redaction in production: replace the rendered
            # message so downstream handlers never see the original text.
            record.msg = self._REDACTED_MESSAGE
            record.args = ()

        return True

    def _matches(self, message: str) -> bool:
        with self._lock:
            sensitive_values = tuple(self._sensitive_values)

        for value in sensitive_values:
            if value in message:
                return True

        return any(pattern.search(message) for pattern in self._patterns)
