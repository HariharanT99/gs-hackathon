from tool_agent.auth import AuthStore, demo_password


def test_login_accepts_demo_users() -> None:
    store = AuthStore()
    assert store.usernames() == ["hariharant", "nazur", "sam"]
    token = store.login("nazur", "nazur@123")
    assert token
    assert store.user_for(token) == "nazur"


def test_login_rejects_bad_password() -> None:
    store = AuthStore()
    assert store.login("sam", "sam") is None
    assert store.login("unknown", "unknown@123") is None


def test_logout_revokes_token() -> None:
    store = AuthStore()
    token = store.login("hariharant", demo_password("hariharant"))
    store.logout(token)
    assert store.user_for(token) is None
