from app.core import clock
from tests.conftest import EMAILS, PASSWORD, Api


def test_login_and_me(api):
    a = api("sm1")
    me = a.ok("get", "/auth/me")
    assert me["role"] == "SM" and {s["code"] for s in me["studios"]} == {"NOI", "SUR"}
    assert "visit.create" in me["permissions"] and "dd.view" not in me["permissions"]


def test_wrong_password_is_generic_and_locks_after_five(client):
    for _ in range(5):
        r = client.post("/api/auth/login", json={"email": EMAILS["sm2"], "password": "wrong-Password1"})
        assert r.status_code == 401
        assert r.json()["error"]["messages"] == ["Email or password is incorrect."]
    r = client.post("/api/auth/login", json={"email": EMAILS["sm2"], "password": PASSWORD})
    assert r.status_code == 401 and r.json()["error"]["code"] == "locked"
    r = client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "x"})
    assert r.json()["error"]["messages"] == ["Email or password is incorrect."]


def test_no_token_and_bad_token(client):
    assert client.get("/api/visits").status_code == 401
    assert client.get("/api/visits", headers={"Authorization": "Bearer abc"}).status_code == 401


def test_refresh_rotates_and_reuse_ends_session(client):
    r = client.post("/api/auth/login", json={"email": EMAILS["sa"], "password": PASSWORD})
    old = r.cookies.get("fcv_refresh")
    client.cookies.set("fcv_refresh", old, path="/api/auth")
    r2 = client.post("/api/auth/refresh")
    assert r2.status_code == 200
    new = r2.cookies.get("fcv_refresh")
    assert new and new != old
    # Replaying the old refresh token ends the whole session, so the new one stops working too.
    client.cookies.clear()
    client.cookies.set("fcv_refresh", old, path="/api/auth")
    assert client.post("/api/auth/refresh").status_code == 401
    client.cookies.clear()
    client.cookies.set("fcv_refresh", new, path="/api/auth")
    assert client.post("/api/auth/refresh").status_code == 401


def test_idle_timeout(client):
    r = client.post("/api/auth/login", json={"email": EMAILS["sa"], "password": PASSWORD})
    client.cookies.set("fcv_refresh", r.cookies.get("fcv_refresh"), path="/api/auth")
    clock.shift(days=31 / (24 * 60))  # 31 minutes
    r2 = client.post("/api/auth/refresh")
    assert r2.status_code == 401 and r2.json()["error"]["code"] == "idle"


def test_deactivation_and_access_change_apply_immediately(api):
    sa, sm = api("sa"), api("sm3")
    assert sm.get("/visits").status_code == 200
    users = sa.ok("get", "/users")
    lak = next(u for u in users if u["email"] == EMAILS["sm3"])
    noi = next(s for s in sa.ok("get", "/studios") if s["code"] == "NOI")
    sa.ok("put", f"/users/{lak['id']}", {"name": lak["name"], "email": lak["email"], "role": "SM", "studio_ids": [noi["id"]]})
    assert sm.get("/visits").status_code == 401  # access changed: must sign in again
    sa.ok("post", f"/users/{lak['id']}/active", {"active": False})


def test_cannot_deactivate_self_or_drop_own_admin_role(api):
    sa = api("sa")
    me = sa.ok("get", "/auth/me")
    assert sa.post(f"/users/{me['id']}/active", {"active": False}).status_code == 422
    r = sa.put(f"/users/{me['id']}", {"name": me["name"], "email": me["email"], "role": "STA", "studio_ids": []})
    assert r.status_code == 422


def test_new_user_must_change_temporary_password(client, api):
    sa = api("sa")
    u = sa.ok("post", "/users", {"name": "New Manager", "email": "new.manager@example.com", "role": "SM",
                                 "studio_ids": [sa.ok("get", "/studios")[0]["id"]]})
    r = client.post("/api/auth/login", json={"email": "new.manager@example.com", "password": u["temporary_password"]})
    assert r.status_code == 200 and r.json()["must_change_password"]
    h = {"Authorization": "Bearer " + r.json()["access_token"]}
    assert client.get("/api/visits", headers=h).status_code == 403
    bad = client.post("/api/auth/change-password", headers=h, json={"current_password": u["temporary_password"], "new_password": "short"})
    assert bad.status_code == 422
    ok = client.post("/api/auth/change-password", headers=h, json={"current_password": u["temporary_password"], "new_password": "Better-Pass-2026"})
    assert ok.status_code == 204
    assert client.get("/api/visits", headers=h).status_code == 200


def test_sm_cannot_manage_users_or_settings(api):
    sm = api("sm1")
    assert sm.get("/users").status_code == 403
    assert sm.put("/settings", {"link_days": 30, "reminder_days": [3], "session_minutes": 30, "max_back_days": 30, "auto_retry_max": 3,
                                "dd_follow_up_days": 7}).status_code == 403
    assert sm.post("/users", {"name": "X Y", "email": "xy@example.com", "role": "SA"}).status_code == 403
