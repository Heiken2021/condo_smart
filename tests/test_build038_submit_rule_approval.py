import pytest

import services.financial_governance_commands as commands


class _FakeCursor:
    def __init__(self, row, updated_row=None):
        self.row = row
        self.updated_row = updated_row
        self.executed = []

    def execute(self, query, params=None):
        self.executed.append((query, params))

    def fetchone(self):
        if self.executed and "UPDATE financial_rule_versions" in self.executed[-1][0]:
            return self.updated_row
        return self.row

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class _FakeConnection:
    def __init__(self, cursor):
        self._cursor = cursor
        self.committed = False
        self.rolled_back = False

    def cursor(self):
        return self._cursor

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class _FakePool:
    def __init__(self, connection):
        self._connection = connection

    def connection(self):
        return self._connection


def _patch_common(monkeypatch, connection, *, audit_id=99):
    monkeypatch.setattr(
        commands,
        "_require_actor",
        lambda actor_id, perm, prop_id: {"id": actor_id, "nombre": "Admin Demo"},
    )
    monkeypatch.setattr(commands, "pool", lambda: _FakePool(connection))
    monkeypatch.setattr(commands, "new_trace_id", lambda: "trace-test-038")
    monkeypatch.setattr(
        commands,
        "_validate_rule_dependencies_for_approval",
        lambda cursor, property_id, current: [],
    )
    monkeypatch.setattr(
        commands,
        "_insert_audit",
        lambda cursor, **kwargs: {"id": audit_id},
    )


def test_submit_rule_version_success_and_mail(monkeypatch):
    current = {
        "id": 11,
        "rule_id": 13,
        "version_num": 1,
        "estado_codigo": "BORRADOR",
        "vigente_desde": "2026-12-01",
        "vigente_hasta": None,
        "condominio_id": 1,
        "rule_code": "MO-2026-RN002",
    }
    updated = {**current, "estado_codigo": "PENDIENTE_APROBACION"}
    cursor = _FakeCursor(current, updated)
    conn = _FakeConnection(cursor)
    _patch_common(monkeypatch, conn)

    sent = []
    import services.mail as mail_mod

    monkeypatch.setattr(
        mail_mod,
        "send_rule_approval_request_email",
        lambda **kwargs: sent.append(kwargs),
    )

    result = commands.submit_rule_version_for_approval(
        property_id=1,
        version_id=11,
        actor_id=5,
        submission_reason="Revision mensual",
        notify_emails=["revisor@ejemplo.com"],
        property_name="Las Misiones I",
    )

    assert conn.committed is True
    assert result["estado_codigo"] == "PENDIENTE_APROBACION"
    assert result["already_pending"] is False
    assert result["trace_id"] == "trace-test-038"
    assert result["audit_event_id"] == 99
    assert result["notifications"]["sent"] == ["revisor@ejemplo.com"]
    assert len(sent) == 1


def test_submit_rule_version_idempotent_when_already_pending(monkeypatch):
    current = {
        "id": 11,
        "rule_id": 13,
        "version_num": 1,
        "estado_codigo": "PENDIENTE_APROBACION",
        "condominio_id": 1,
        "rule_code": "MO-2026-RN002",
    }
    cursor = _FakeCursor(current)
    conn = _FakeConnection(cursor)
    _patch_common(monkeypatch, conn)

    result = commands.submit_rule_version_for_approval(
        property_id=1,
        version_id=11,
        actor_id=5,
        submission_reason="Reintento doble clic",
        notify_emails=["revisor@ejemplo.com"],
    )

    assert result["already_pending"] is True
    assert result["notifications"]["skipped"] is True
    assert result["notifications"]["sent"] == []


def test_submit_rule_version_mail_failure_does_not_rollback(monkeypatch):
    current = {
        "id": 11,
        "rule_id": 13,
        "version_num": 1,
        "estado_codigo": "BORRADOR",
        "vigente_desde": "2026-12-01",
        "vigente_hasta": None,
        "condominio_id": 1,
        "rule_code": "MO-2026-RN002",
    }
    updated = {**current, "estado_codigo": "PENDIENTE_APROBACION"}
    cursor = _FakeCursor(current, updated)
    conn = _FakeConnection(cursor)
    _patch_common(monkeypatch, conn)

    import services.mail as mail_mod

    def _boom(**kwargs):
        raise RuntimeError("SMTP_TIMEOUT")

    monkeypatch.setattr(mail_mod, "send_rule_approval_request_email", _boom)

    result = commands.submit_rule_version_for_approval(
        property_id=1,
        version_id=11,
        actor_id=5,
        submission_reason="Revision con fallo SMTP",
        notify_emails=["revisor@ejemplo.com"],
    )

    assert conn.committed is True
    assert conn.rolled_back is False
    assert result["estado_codigo"] == "PENDIENTE_APROBACION"
    assert len(result["notifications"]["failed"]) == 1
    assert "SMTP_TIMEOUT" in result["notifications"]["failed"][0]["error"]


def test_submit_rule_version_cross_property_not_found(monkeypatch):
    cursor = _FakeCursor(None)
    conn = _FakeConnection(cursor)
    _patch_common(monkeypatch, conn)

    with pytest.raises(ValueError, match="FINANCIAL_RULE_VERSION_NOT_FOUND"):
        commands.submit_rule_version_for_approval(
            property_id=999,
            version_id=11,
            actor_id=5,
            submission_reason="Intento cruzado",
        )

    assert conn.rolled_back is True
