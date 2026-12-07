from datetime import timedelta

import pytest
from sqlalchemy import text

from app.core import clock
from tests.conftest import issue_visit, make_customer


def today():
    return clock.local_date("Asia/Kolkata")


def test_dd_and_studio_are_separate(api, ids):
    sm, dd, sa = api("sm1"), api("dd1"), api("sa")
    c = make_customer(sa, "Shared Buyer", "shared@shop.example", "+91 90000 00101", home=ids["studio"]["NOI"])
    e = dd.ok("post", "/dd/engagements", {"customer_id": c["id"], "date": today().isoformat(), "type": "Customer visit"})
    for url in ["/dd/engagements", f"/dd/engagements/{e['id']}", "/dd/dashboard", "/couriers"]:
        assert sm.get(url).status_code == 403, url
    assert sm.post("/dd/engagements", {"customer_id": c["id"], "date": today().isoformat(), "type": "Customer visit"}).status_code == 403
    for url in ["/visits", "/reports/studio-wise", "/emails"]:
        r = dd.get(url)
        assert r.status_code == 403, url
    assert dd.post("/visits", {"customer_id": c["id"], "studio_id": str(ids["studio"]["NOI"]), "visit_date": today().isoformat(),
                               "purpose": "Seasonal sourcing"}).status_code == 403
    # Customer profile: each side sees only its own history
    prof_sm = sm.ok("get", f"/customers/{c['id']}")
    prof_dd = dd.ok("get", f"/customers/{c['id']}")
    assert "dd_engagements" not in prof_sm and "visits" in prof_sm
    assert "visits" not in prof_dd and len(prof_dd["dd_engagements"]) == 1
    assert not any(a["entity"] == "D&D" for a in prof_sm["activity"])


def test_blacklist_rules(api, ids):
    sm3, dd, sa = api("sm3"), api("dd1"), api("sa")
    c = make_customer(sa, "Risky Buyer", "risky@shop.example", "+91 90000 00102", home=ids["studio"]["JAI"])
    assert sm3.put(f"/dd/customers/{c['id']}/blacklist", {"status": "Blacklisted", "category": "A", "reason": "Payment overdue"}).status_code == 403
    assert dd.put(f"/dd/customers/{c['id']}/blacklist", {"status": "Blacklisted", "category": "Z", "reason": "Payment overdue"}).status_code == 422
    dd.ok("put", f"/dd/customers/{c['id']}/blacklist", {"status": "Blacklisted", "category": "B", "reason": "Samples not returned"})
    r = dd.post("/dd/engagements", {"customer_id": c["id"], "date": today().isoformat(), "type": "Customer visit"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "blacklisted"
    r = sa.post("/dd/engagements", {"customer_id": c["id"], "date": today().isoformat(), "type": "Customer visit"})
    assert r.json()["error"]["code"] == "blacklist_reason"
    e = sa.ok("post", "/dd/engagements", {"customer_id": c["id"], "date": today().isoformat(), "type": "Customer visit", "override_reason": "MD approved"})
    acts = sa.ok("get", f"/dd/engagements/{e['id']}/activity")
    assert any(a["action"] == "Created for blacklisted customer" for a in acts)
    # Studio still sees the status (warning) but not the reason, and can issue samples
    cs = sm3.ok("get", f"/customers/{c['id']}")
    assert cs["dd_status"] == "Blacklisted" and "bl_reason" not in cs
    issue_visit(sm3, c["id"], ids["studio"]["JAI"], ids["swatch"][20:21])


def test_dispatch_follow_up_and_lifecycle(api, ids):
    dd, sa = api("dd1"), api("sa")
    c = make_customer(sa, "Ship Buyer", "ship@shop.example", "+91 90000 00103", home=ids["studio"]["SUR"])
    e = dd.ok("post", "/dd/engagements", {"customer_id": c["id"], "date": today().isoformat(), "type": "Sample dispatch"})
    eid, bd = e["id"], str(ids["courier"]["Blue Dart"])
    base = {"courier_id": bd, "tracking_no": "bd7788991", "address": "Plot 4, Ring Road, Surat 395002", "dispatch_date": today().isoformat()}
    assert dd.put(f"/dd/engagements/{eid}/dispatch", base).status_code == 422  # no samples yet
    dd.ok("post", f"/dd/engagements/{eid}/samples", {"sample_id": str(ids["swatch"][0])})
    assert dd.put(f"/dd/engagements/{eid}/dispatch", {**base, "tracking_no": "BD 77"}).status_code == 422
    assert dd.put(f"/dd/engagements/{eid}/dispatch", {**base, "dispatch_date": (today() + timedelta(days=2)).isoformat()}).status_code == 422
    delivered = today() - timedelta(days=1)
    x = dd.ok("put", f"/dd/engagements/{eid}/dispatch", {**base, "dispatch_date": (today() - timedelta(days=3)).isoformat(), "delivered_date": delivered.isoformat()})
    assert x["dispatch"]["tracking_no"] == "BD7788991"
    assert x["dispatch"]["follow_up"]["due"] == (delivered + timedelta(days=7)).isoformat()
    assert x["dispatch"]["tracking_url"].startswith("https://")
    assert dd.post(f"/dd/engagements/{eid}/samples", {"sample_id": str(ids["swatch"][1])}).status_code == 422  # locked after dispatch
    # same tracking number on another engagement is refused
    e2 = dd.ok("post", "/dd/engagements", {"customer_id": c["id"], "date": today().isoformat(), "type": "Sample dispatch"})
    dd.ok("post", f"/dd/engagements/{e2['id']}/samples", {"sample_id": str(ids["swatch"][2])})
    assert dd.put(f"/dd/engagements/{e2['id']}/dispatch", base).status_code == 422
    owner = next(u for u in dd.ok("get", "/users/owners") if u["name"] == "Sneha Kulkarni")
    x = dd.ok("post", f"/dd/engagements/{eid}/follow-up", {"outcome": "Received in good condition", "next_action": {
        "text": "Call for bulk quantity", "due": (today() + timedelta(days=2)).isoformat(), "owner_id": owner["id"]}})
    assert x["dispatch"]["follow_up"]["done_at"] and x["next_action"]["text"] == "Call for bulk quantity"
    line = x["sample_items"][0]["id"]
    dd.ok("post", f"/dd/engagements/{eid}/samples/{line}/feedback", {"rating": 4, "interest": "Interested", "channel": "Phone"})
    dd.ok("put", f"/dd/engagements/{eid}/order", {"order_ref": "PO-1", "order_details": "400 m"})
    dd.ok("post", f"/dd/engagements/{eid}/next-action/done", {"note": "Confirmed 400 m"})
    dd.ok("post", f"/dd/engagements/{eid}/contacts", {"type": "Call", "note": "Sent price list"})
    x = dd.ok("post", f"/dd/engagements/{eid}/close", {"outcome": "Order placed"})
    assert x["status"] == "Closed"
    assert dd.post(f"/dd/engagements/{eid}/reopen", {"reason": "Need to add more"}).status_code == 403
    assert sa.ok("post", f"/dd/engagements/{eid}/reopen", {"reason": "Customer asked for more"})["status"] == "Open"


def test_courier_placeholder(api):
    sa = api("sa")
    c = sa.ok("post", "/couriers", {"name": "Shree Maruti", "url": "https://www.shreemaruti.com/track?awb={tracking}"})
    from app.services.catalogue import tracking_url
    from app.models import Courier
    assert tracking_url(Courier(url=c["url"]), "SM 12").endswith("awb=SM%2012")
    assert sa.post("/couriers", {"name": "Bad", "url": "http://insecure.example"}).status_code == 422
    assert api("sta").post("/couriers", {"name": "Rapid", "url": ""}).status_code == 403


def test_audit_log_is_append_only(db):
    from sqlalchemy.exc import DBAPIError
    db.execute(text("INSERT INTO audit_log (at, actor, entity, entity_id, ref, action, detail, scope) VALUES (now(), 't', 't', '1', '', 't', '', 'admin')"))
    with pytest.raises(DBAPIError):
        with db.begin_nested():
            db.execute(text("UPDATE audit_log SET actor = 'x'"))
    with pytest.raises(DBAPIError):
        with db.begin_nested():
            db.execute(text("DELETE FROM audit_log"))


def test_views_are_logged_once_a_minute(api, ids):
    sa = api("sa")
    c = make_customer(sa, "Viewed Buyer", "viewed@shop.example", "+91 90000 00104", home=ids["studio"]["NOI"])
    sa.ok("get", f"/customers/{c['id']}")
    sa.ok("get", f"/customers/{c['id']}")
    rows = sa.ok("get", "/audit", params={"entity_id": c["id"], "q": "Viewed"})["items"]
    assert len([r for r in rows if r["action"] == "Viewed"]) == 1


def test_studio_admin_audit_excludes_dd(api, ids):
    dd, sta = api("dd1"), api("sta")
    c = make_customer(api("sa"), "Audit Buyer", "audit@shop.example", "+91 90000 00105", home=ids["studio"]["NOI"])
    dd.ok("post", "/dd/engagements", {"customer_id": c["id"], "date": today().isoformat(), "type": "Customer visit"})
    rows = sta.ok("get", "/audit", params={"limit": 500})["items"]
    assert not any(r["entity"] == "D&D" for r in rows)


def test_studio_manager_audit_scoped_to_own_studios(api, ids):
    sa, sm1, sm2 = api("sa"), api("sm1"), api("sm2")
    c1 = make_customer(sa, "Noida Audit Buyer", "noida-audit@shop.example", "+91 90000 00107", home=ids["studio"]["NOI"])
    c2 = make_customer(sa, "NY Audit Buyer", "ny-audit@shop.example", "+1 212 555 0107", home=ids["studio"]["NYC"])
    v1 = issue_visit(sm1, c1["id"], ids["studio"]["NOI"], ids["swatch"][30:31])
    v2 = issue_visit(sm2, c2["id"], ids["studio"]["NYC"], ids["swatch"][31:32])
    dd = api("dd1")
    dd.ok("post", "/dd/engagements", {"customer_id": c1["id"], "date": today().isoformat(), "type": "Customer visit"})
    rows = sm1.ok("get", "/audit", params={"limit": 500})["items"]
    refs = {r["ref"] for r in rows}
    assert v1["no"] in refs                      # own studio's visit is visible
    assert v2["no"] not in refs                  # another studio's visit is not
    assert not any(r["entity"] in ("D&D", "Courier") for r in rows)
    assert not any(r["entity"] == "User" and r["actor"] != "Arjun Batra" for r in rows)


def test_reports_scope_and_csv(api, ids):
    sm1, sa = api("sm1"), api("sa")
    c = make_customer(sa, "=HYPERLINK(\"x\") Buyer", "csv@shop.example", "+91 90000 00106", home=ids["studio"]["NOI"])
    issue_visit(sm1, c["id"], ids["studio"]["NOI"], ids["swatch"][25:26])
    studios = {r["studio"] for r in sm1.ok("get", "/reports/studio-wise")}
    assert studios <= {"Noida Studio", "Surat Studio"}
    assert sm1.get("/reports/studio-wise", params={"studio_id": str(ids["studio"]["NYC"])}).status_code == 403
    r = sa.get("/reports/customer-wise", params={"format": "csv"})
    assert r.status_code == 200 and "'=HYPERLINK" in r.text
    assert sa.get("/reports/studio-wise", params={"date_from": "2026-12-01", "date_to": "2026-11-01"}).status_code == 422


def test_settings_validation(api):
    sa = api("sa")
    s = sa.ok("get", "/settings")
    assert sa.put("/settings", {**s, "reminder_days": [7, 3]}).status_code == 422
    assert sa.put("/settings", {**s, "link_days": 10, "reminder_days": [3, 14]}).status_code == 422
    assert sa.ok("put", "/settings", {**s, "link_days": 45})["link_days"] == 45


def test_audit_grouped_by_customer_with_filters(api, ids):
    sa, sm1, sm2 = api("sa"), api("sm1"), api("sm2")
    c1 = make_customer(sa, "Group Buyer One", "group1@shop.example", "+91 90000 00211", home=ids["studio"]["NOI"])
    c2 = make_customer(sa, "Group Buyer Two", "group2@shop.example", "+1 212 555 0211", home=ids["studio"]["NYC"])
    v1 = issue_visit(sm1, c1["id"], ids["studio"]["NOI"], ids["swatch"][40:42])
    issue_visit(sm2, c2["id"], ids["studio"]["NYC"], ids["swatch"][42:43])

    groups = sa.ok("get", "/audit/customers", params={"limit": 200})["items"]
    by_name = {g["customer"]["name"]: g for g in groups if g["customer"]}
    g1 = by_name["Group Buyer One"]
    assert g1["customer"]["email"] == "group1@shop.example" and g1["customer"]["mobile"]
    assert groups[-1]["customer"] is None            # sign-ins, settings and jobs come last, in one group
    # cart changes were written without a customer link; they are still found under the customer
    rows = sa.ok("get", "/audit", params={"customer_id": g1["customer"]["id"], "limit": 500})["items"]
    actions = {r["action"] for r in rows}
    assert {"Visit started", "Sample added", "Checked out and issued", "Email queued"} <= actions
    assert len(rows) == g1["count"]

    # search by phone digits, email or name finds the customer
    for q in ("00211", "group1@shop", "Buyer One"):
        names = [g["customer"]["name"] for g in sa.ok("get", "/audit/customers", params={"q": q})["items"] if g["customer"]]
        assert names == ["Group Buyer One"], q
    # studio and person filters
    noida = sa.ok("get", "/audit/customers", params={"studio_id": str(ids["studio"]["NYC"])})["items"]
    assert "Group Buyer One" not in {g["customer"]["name"] for g in noida if g["customer"]}
    people = {p["name"]: p["id"] for p in sa.ok("get", "/audit/people")}
    mine = sa.ok("get", "/audit", params={"customer_id": g1["customer"]["id"], "user_id": people["Arjun Batra"]})["items"]
    assert mine and all(r["actor"] == "Arjun Batra" for r in mine)
    # date range: nothing tomorrow
    tomorrow = (today() + timedelta(days=1)).isoformat()
    assert sa.ok("get", "/audit/customers", params={"date_from": tomorrow})["items"] == []
    assert sa.get("/audit/customers", params={"date_from": tomorrow, "date_to": today().isoformat()}).status_code == 422

    # a manager only sees customers of their own studios
    sm_names = {g["customer"]["name"] for g in sm1.ok("get", "/audit/customers", params={"limit": 200})["items"] if g["customer"]}
    assert "Group Buyer One" in sm_names and "Group Buyer Two" not in sm_names
    assert sm1.get("/audit", params={"studio_id": str(ids["studio"]["NYC"])}).status_code == 403
    assert v1["no"]
