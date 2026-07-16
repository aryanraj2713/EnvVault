"""Unit tests for SensitiveDataLogFilter (envvault.logging_filters).

Validates: Requirements 4.4, 14.1, 14.2, 15.5
"""

from __future__ import annotations

import logging

import pytest

from envvault.logging_filters import (
    SensitiveDataLogFilter,
    SensitiveValueDetectedInLogs,
)


def _make_record(message: str) -> logging.LogRecord:
    return logging.LogRecord(
        name="envvault.test",
        level=logging.INFO,
        pathname="test",
        lineno=1,
        msg=message,
        args=(),
        exc_info=None,
    )


def test_filter_raises_on_registered_sensitive_value_in_raise_mode():
    filt = SensitiveDataLogFilter(raise_on_match=True)
    filt.register_sensitive_value("super-secret-master-key")

    record = _make_record("startup complete, key=super-secret-master-key loaded")

    with pytest.raises(SensitiveValueDetectedInLogs):
        filt.filter(record)


def test_filter_raises_on_pattern_match_in_raise_mode():
    filt = SensitiveDataLogFilter(patterns=[r"evt_[A-Za-z0-9]+"], raise_on_match=True)

    record = _make_record("issued token evt_abc123 to client")

    with pytest.raises(SensitiveValueDetectedInLogs):
        filt.filter(record)


def test_filter_does_not_raise_when_no_pattern_or_value_matches():
    filt = SensitiveDataLogFilter(patterns=[r"evt_[A-Za-z0-9]+"], raise_on_match=True)
    filt.register_sensitive_value("super-secret-master-key")

    record = _make_record("project 'Acme' created by admin-user-1")

    assert filt.filter(record) is True


def test_filter_redacts_instead_of_raising_when_raise_on_match_is_false():
    filt = SensitiveDataLogFilter(raise_on_match=False)
    filt.register_sensitive_value("super-secret-master-key")

    record = _make_record("startup complete, key=super-secret-master-key loaded")

    assert filt.filter(record) is True
    assert "super-secret-master-key" not in record.getMessage()


def test_unregister_sensitive_value_stops_future_matches():
    filt = SensitiveDataLogFilter(raise_on_match=True)
    filt.register_sensitive_value("temp-secret")
    filt.unregister_sensitive_value("temp-secret")

    record = _make_record("value was temp-secret during this request")

    assert filt.filter(record) is True


def test_clear_sensitive_values_removes_all_registered_values():
    filt = SensitiveDataLogFilter(raise_on_match=True)
    filt.register_sensitive_value("secret-a")
    filt.register_sensitive_value("secret-b")
    filt.clear_sensitive_values()

    assert filt.filter(_make_record("secret-a and secret-b appear here")) is True


def test_register_sensitive_value_ignores_empty_string():
    filt = SensitiveDataLogFilter(raise_on_match=True)
    filt.register_sensitive_value("")

    # An empty registered value must not cause every message to match.
    assert filt.filter(_make_record("perfectly normal log line")) is True


def test_exception_message_does_not_leak_the_matched_value():
    filt = SensitiveDataLogFilter(raise_on_match=True)
    filt.register_sensitive_value("super-secret-master-key")

    record = _make_record("key=super-secret-master-key")

    with pytest.raises(SensitiveValueDetectedInLogs) as exc_info:
        filt.filter(record)

    assert "super-secret-master-key" not in str(exc_info.value)
