"""Accounts foundation: users, roles, password hashing, API tokens.

Run with pytest, or directly: python3 tests/test_accounts.py
"""

import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from echowatch.accounts import Accounts, check_password, effective_role, hash_password, role_at_least


def _acc() -> Accounts:
    return Accounts(sqlite3.connect(":memory:"))


def test_password_hashing():
    h = hash_password("correct horse battery")
    assert h.startswith("scrypt$") and check_password("correct horse battery", h)
    assert not check_password("wrong", h) and not check_password("x", "garbage")
    assert hash_password("same password!") != hash_password("same password!")  # salted


def test_users_roles_and_last_admin_guard():
    acc = _acc()
    admin = acc.create("Ops@Example.com", "long enough pw", role="admin")
    assert acc.by_email("ops@example.com").id == admin.id  # case-insensitive
    for bad in (("not-an-email", "long enough pw", "viewer"), ("a@b.co", "short", "viewer"),
                ("a@b.co", "long enough pw", "owner"), ("ops@example.com", "long enough pw", "viewer")):
        try:
            acc.create(*bad)
        except ValueError:
            continue
        raise AssertionError(bad)
    try:
        acc.update(admin.id, role="viewer")
        raise AssertionError("last admin demoted")
    except ValueError:
        pass
    editor = acc.create("ed@example.com", "long enough pw", role="editor")
    assert acc.authenticate("ed@example.com", "long enough pw").role == "editor"
    assert acc.authenticate("ed@example.com", "wrong password") is None
    acc.update(editor.id, disabled=True)
    assert acc.authenticate("ed@example.com", "long enough pw") is None
    assert role_at_least("admin", "editor") and not role_at_least("viewer", "editor")


def test_tokens_are_hashed_scoped_and_revocable():
    acc = _acc()
    user = acc.create("ed@example.com", "long enough pw", role="editor")
    plain, tok = acc.create_token(user.id, "ci bot", scope="read")
    assert plain.startswith("ew_") and tok.prefix == plain[:10]
    stored = acc.conn.execute("SELECT token_hash FROM api_tokens").fetchone()[0]
    assert plain not in stored
    owner, t = acc.resolve_token(plain)
    assert owner.id == user.id and effective_role(owner, t) == "viewer"  # read scope caps the role
    _, wtok = acc.create_token(user.id, "agent", scope="write")
    assert effective_role(user, wtok) == "editor"
    assert acc.resolve_token("ew_nope") is None and acc.resolve_token(plain + "x") is None
    acc.revoke_token(tok.id)
    assert acc.resolve_token(plain) is None
    plain2, _ = acc.create_token(user.id, "agent 2", scope="write")
    acc.update(user.id, disabled=True)
    assert acc.resolve_token(plain2) is None  # disabled owner stops every token


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for fn in tests:
        fn()
    print(f"test_accounts: {len(tests)}/{len(tests)} PASS")
