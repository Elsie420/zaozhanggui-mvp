import pytest

from app.security import csrf_for, hash_password, verify_password, valid_origin


def test_password_hash_salted_and_wrong_password_rejected():
    one = hash_password("correct horse battery staple")
    two = hash_password("correct horse battery staple")
    assert one != two
    assert verify_password("correct horse battery staple", one)
    assert not verify_password("wrong", one)
    assert not verify_password("correct horse battery staple", "damaged")


def test_csrf_changes_with_session_and_secret():
    assert csrf_for("session-A", "secret") == csrf_for("session-A", "secret")
    assert csrf_for("session-A", "secret") != csrf_for("session-B", "secret")
    assert csrf_for("session-A", "secret") != csrf_for("session-A", "other")


@pytest.mark.parametrize("origin", ["http://localhost:8080.evil.test", "null", "http://localhost:5173", None])
def test_origin_is_exact_not_prefix(origin):
    assert not valid_origin(origin, "http://localhost:8080")


def test_origin_accepts_configured_origin():
    assert valid_origin("http://localhost:8080", "http://localhost:8080/")
