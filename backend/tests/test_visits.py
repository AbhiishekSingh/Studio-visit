import threading
from datetime import timedelta

from app.core import clock
from tests.conftest import issue_visit, make_customer


def today():
    return clock.local_date("Asia/Kolkata")


def test_customer_scoping_for_managers(api, ids):
    sa, sm1, sm2 = api("sa"), api("sm1"), api("sm2")
    noi = make_customer(sa, "Noida Buyer", "noida.buyer@shop.example", "+91 90000 00011", home=ids["studio"]["NOI"])
    nyc = make_customer(sa, "Hudson Buyer", "hudson.buyer@shop.example", "+1 212 555 0101", home=ids["studio"]["NYC"])
    names = {c["name"] for c in sm1.ok("get", "/customers", params={"status": "All", "limit": 200})["items"]}
    assert "Noida Buyer" in names and "Hudson Buyer" not in names
    assert sm1.get(f"/customers/{nyc['id']}").status_code == 403
    assert sm1.put(f"/customers/{nyc['id']}", {"name": "Hacked", "mobile": "+1 212 555 0101"}).status_code == 403
    # Start-a-visit search finds the other studio's customer but withholds contact details.
    hit = next(x for x in sm1.ok("get", "/customers/search", params={"q": "Hudson"}) if x["name"] == "Hudson Buyer")
    assert hit["linked"] is False and hit["email"] is None and hit["mobile"] is None
    assert sm2.ok("get", f"/customers/{nyc['id']}")["name"] == "Hudson Buyer"
    assert sa.ok("get", f"/customers/{noi['id']}")["home_studio"]["name"] == "Noida Studio"


def test_duplicate_customer_needs_reason(api):
    sa = api("sa")
    make_customer(sa, "Dup One", "dup@shop.example", "+91 90000 00021")
    r = sa.post("/customers", {"name": "Dup Two", "email": "DUP@shop.example ", "mobile": "+91 90000 00099"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "duplicate"
    r = sa.post("/customers", {"name": "Dup Two", "email": "dup@shop.example", "mobile": "+91 90000 00099", "duplicate_reason": "Sister company"})
    assert r.status_code == 201


def test_visit_lifecycle_and_rules(api, ids, db):
    sm = api("sm1")
    c = make_customer(sm, "Cycle Buyer", "cycle@shop.example", "+91 90000 00031", home=ids["studio"]["NOI"])
    base = {"customer_id": c["id"], "studio_id": str(ids["studio"]["NOI"]), "purpose": "Seasonal sourcing"}
    assert sm.post("/visits", {**base, "visit_date": (today() + timedelta(days=1)).isoformat()}).status_code == 422
    assert sm.post("/visits", {**base, "visit_date": (today() - timedelta(days=31)).isoformat()}).status_code == 422
    assert sm.post("/visits", {**base, "studio_id": str(ids["studio"]["NYC"]), "visit_date": today().isoformat()}).status_code == 422
    v = sm.ok("post", "/visits", {**base, "visit_date": today().isoformat()})
    assert v["status"] == "Draft" and v["no"].startswith("V-NOI-")
    # second draft for the same customer and studio needs confirmation
    r = sm.post("/visits", {**base, "visit_date": today().isoformat()})
    assert r.status_code == 422 and r.json()["error"]["code"] == "open_draft"
    s0, y0 = ids["swatch"][0], ids["yardage"][0]
    v = sm.ok("post", f"/visits/{v['id']}/lines", {"sample_id": str(s0)})
    v = sm.ok("post", f"/visits/{v['id']}/lines", {"sample_id": str(s0)})  # same sample again: qty + step
    assert v["line_items"][0]["qty"] == "2.00"
    v = sm.ok("post", f"/visits/{v['id']}/lines", {"sample_id": str(y0)})
    yl = next(l for l in v["line_items"] if l["sample_id"] == str(y0))
    assert sm.put(f"/visits/{v['id']}/lines/{yl['id']}", {"qty": "0.7"}).status_code == 422   # step 0.5
    assert sm.put(f"/visits/{v['id']}/lines/{yl['id']}", {"qty": "999"}).status_code == 422   # max 25
    v = sm.ok("put", f"/visits/{v['id']}/lines/{yl['id']}", {"qty": "2.5"})
    # stale version is refused
    r = sm.put(f"/visits/{v['id']}/lines/{yl['id']}", {"qty": "3", "version": v["version"] - 1})
    assert r.status_code == 409
    v = sm.ok("delete", f"/visits/{v['id']}/lines/{yl['id']}")
    assert len(v["line_items"]) == 1
    v = sm.ok("post", f"/visits/{v['id']}/lines/{yl['id']}/restore")
    assert len(v["line_items"]) == 2
    v = sm.ok("post", f"/visits/{v['id']}/save", {})
    assert v["saved_at"]
    v = sm.ok("post", f"/visits/{v['id']}/checkout", {})
    assert v["status"] == "Issued" and v["issue"]["no"].startswith(f"SIN-NOI-{today().year}-")
    assert v["issue"]["link"]["state"] == "open" and len(v["issue"]["versions"]) == 1
    # locked after issue
    r = sm.post(f"/visits/{v['id']}/lines", {"sample_id": str(ids["swatch"][1])})
    assert r.status_code == 422 and r.json()["error"]["code"] == "locked"
    # the summary email is queued, not sent inside the request
    em = sm.ok("get", f"/visits/{v['id']}/emails")
    assert [e["kind"] for e in em] == ["Issue summary"] and em[0]["status"] == "Queued"


def test_checkout_blocked_without_email(api, ids):
    sm = api("sm1")
    c = make_customer(sm, "No Mail", "", "+91 90000 00041", home=ids["studio"]["NOI"])
    v = sm.ok("post", "/visits", {"customer_id": c["id"], "studio_id": str(ids["studio"]["NOI"]), "visit_date": today().isoformat(), "purpose": "Walk-in enquiry"})
    sm.ok("post", f"/visits/{v['id']}/lines", {"sample_id": str(ids["swatch"][2])})
    r = sm.post(f"/visits/{v['id']}/checkout", {})
    assert r.status_code == 422 and r.json()["error"]["code"] == "checkout_invalid"
    assert any(e["field"] == "email" for e in r.json()["error"]["errors"])


def test_pending_alert_across_studios(api, ids):
    sm1, sm2, sa = api("sm1"), api("sm2"), api("sa")
    c = make_customer(sa, "Roaming Buyer", "roam@shop.example", "+91 90000 00051", home=ids["studio"]["NOI"])
    issue_visit(sm1, c["id"], ids["studio"]["NOI"], ids["swatch"][3:6])
    # same manager at Surat: lines visible; continuing needs acknowledgement
    r = sm1.post("/visits", {"customer_id": c["id"], "studio_id": str(ids["studio"]["SUR"]), "visit_date": today().isoformat(), "purpose": "Seasonal sourcing"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "pending_feedback"
    assert r.json()["error"]["alert"]["total"] == 3 and len(r.json()["error"]["alert"]["visible"]) == 1
    v = sm1.ok("post", "/visits", {"customer_id": c["id"], "studio_id": str(ids["studio"]["SUR"]), "visit_date": today().isoformat(),
                                   "purpose": "Seasonal sourcing", "alert_acknowledged": True})
    assert len(v["override"]["lines"]) == 3
    # New York manager: count and studio name only
    alert = sm2.ok("get", f"/visits/pending/{c['id']}")
    assert alert["total"] == 3 and alert["visible"] == [] and alert["hidden_studios"] == {"Noida Studio": 3}
    # with the setting on, a reason is mandatory
    s = sa.ok("get", "/settings")
    sa.ok("put", "/settings", {**s, "require_override_reason": True})
    r = sm1.post("/visits", {"customer_id": c["id"], "studio_id": str(ids["studio"]["NOI"]), "visit_date": today().isoformat(),
                             "purpose": "Seasonal sourcing", "alert_acknowledged": True, "open_draft_ack": True})
    assert r.status_code == 422 and r.json()["error"]["code"] == "override_reason"


def test_other_studio_visit_is_denied(api, ids):
    sm1, sm2 = api("sm1"), api("sm2")
    c = make_customer(sm1, "Private Buyer", "private@shop.example", "+91 90000 00061", home=ids["studio"]["NOI"])
    v = issue_visit(sm1, c["id"], ids["studio"]["NOI"], ids["swatch"][6:7])
    assert sm2.get(f"/visits/{v['id']}").status_code == 403
    assert all(x["id"] != v["id"] for x in sm2.ok("get", "/visits")["items"])
    assert api("dd1").get(f"/visits/{v['id']}").status_code == 403


def test_correction_void_and_staff_feedback(api, ids, db):
    sm, sa = api("sm1"), api("sa")
    c = make_customer(sa, "Fix Buyer", "fix@shop.example", "+91 90000 00071", home=ids["studio"]["NOI"])
    c2 = make_customer(sa, "Other Buyer", "other@shop.example", "+91 90000 00072", home=ids["studio"]["NOI"])
    v = issue_visit(sm, c["id"], ids["studio"]["NOI"], ids["swatch"][7:10])
    l0, l1, l2 = [l["id"] for l in v["line_items"]]
    sm.ok("post", f"/visits/{v['id']}/lines/{l0}/feedback", {"rating": 4, "interest": "Interested", "channel": "Phone"})
    assert sm.post(f"/visits/{v['id']}/lines/{l0}/feedback", {"rating": 4, "interest": "Interested", "channel": "Phone"}).status_code == 422
    assert sm.post(f"/visits/{v['id']}/correct", {"reason": "Manager tries", "remove": [l2]}).status_code == 403
    v2 = sa.ok("post", f"/visits/{v['id']}/correct", {"reason": "Wrong sample picked", "remove": [l2], "qty": {l1: "2"}, "resend": True})
    assert v2["issue"]["version"] == 2 and len(v2["issue"]["versions"]) == 2 and len(v2["line_items"]) == 2
    assert v2["line_items"][0]["feedback"]["status"] == "Received"
    assert sa.post(f"/visits/{v['id']}/correct", {"reason": "Nothing really"}).status_code == 422
    from tests.conftest import token_of
    old = token_of(db, v["id"])
    v3 = sa.ok("post", f"/visits/{v['id']}/correct", {"reason": "Issued to the wrong customer", "customer_id": c2["id"]})
    assert v3["customer"]["name"] == "Other Buyer"
    assert api("sa").c.get(f"/api/public/feedback/{old}").json()["code"] == "revoked"
    assert sm.post(f"/visits/{v['id']}/void", {"reason": "Manager void"}).status_code == 403
    v4 = sa.ok("post", f"/visits/{v['id']}/void", {"reason": "Customer returned all samples"})
    assert v4["status"] == "Voided"


def test_double_checkout_issues_once(engine, ids):
    """Two real connections issue the same draft at the same time: exactly one issue and one email."""
    from sqlalchemy import func, select
    from sqlalchemy.orm import Session
    from app.models import Email, Issue, User
    from app.services import customers, visits
    from app.services.context import Ctx
    with Session(engine) as s:
        u = s.scalar(select(User).where(User.email == "arjun.batra@example.com"))
        ctx = Ctx(s, user=u)
        c = customers.save_customer(ctx, {"name": "Race Buyer", "email": "race@shop.example", "mobile": "+91 90000 00081", "home_studio_id": ids["studio"]["NOI"]})
        v = visits.start_visit(ctx, {"customer_id": c.id, "studio_id": ids["studio"]["NOI"], "visit_date": today(), "purpose": "Seasonal sourcing"}, True)
        visits.add_line(ctx, v.id, ids["swatch"][11])
        vid = v.id
    results = []

    def go():
        with Session(engine) as s2:
            u2 = s2.scalar(select(User).where(User.email == "arjun.batra@example.com"))
            try:
                visits.checkout(Ctx(s2, user=u2), vid)
                results.append("ok")
            except Exception as e:  # noqa: BLE001
                results.append(type(e).__name__)
    ts = [threading.Thread(target=go) for _ in range(2)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(results) == ["Invalid", "ok"]
    with Session(engine) as s:
        i = s.scalar(select(Issue).where(Issue.visit_id == vid))
        assert s.scalar(select(func.count()).select_from(Email).where(Email.issue_id == i.id)) == 1


def test_new_york_uses_its_own_calendar(api, ids):
    sm2, sa = api("sm2"), api("sa")
    c = make_customer(sa, "NY Buyer", "ny@shop.example", "+1 646 555 0111", home=ids["studio"]["NYC"])
    ny_today = clock.local_date("America/New_York")
    v = sm2.ok("post", "/visits", {"customer_id": c["id"], "studio_id": str(ids["studio"]["NYC"]), "visit_date": ny_today.isoformat(), "purpose": "Seasonal sourcing"})
    assert v["visit_date"] == ny_today.isoformat()
    r = sm2.post("/visits", {"customer_id": c["id"], "studio_id": str(ids["studio"]["NYC"]), "visit_date": (ny_today + timedelta(days=1)).isoformat(),
                             "purpose": "Seasonal sourcing", "open_draft_ack": True})
    assert r.status_code == 422


def test_visit_list_filters_and_paging(api, ids):
    sm = api("sm1")
    c = make_customer(sm, "List Buyer", "list@shop.example", "+91 90000 00111", home=ids["studio"]["SUR"])
    v = issue_visit(sm, c["id"], ids["studio"]["SUR"], ids["swatch"][30:32])
    waiting = sm.ok("get", "/visits", params={"feedback": "Waiting"})
    assert any(x["id"] == v["id"] for x in waiting["items"])
    page = sm.ok("get", "/visits", params={"limit": 1})
    assert len(page["items"]) == 1 and page["total"] >= 1
    assert sm.ok("get", "/visits", params={"q": v["issue"]["no"]})["items"][0]["id"] == v["id"]
    assert sm.get("/visits", params={"studio_id": str(ids["studio"]["NYC"])}).status_code == 403


def _draft(a, customer_id, studio_id, samples):
    v = a.ok("post", "/visits", {"customer_id": customer_id, "studio_id": str(studio_id), "visit_date": today().isoformat(),
                                  "purpose": "Seasonal sourcing", "alert_acknowledged": True, "override_reason": "x", "open_draft_ack": True})
    for s in samples:
        v = a.ok("post", f"/visits/{v['id']}/lines", {"sample_id": str(s)})
    return v


def test_drafts_page_filters_and_scope(api, ids):
    sa, sm1, sm2 = api("sa"), api("sm1"), api("sm2")
    c1 = make_customer(sa, "Draft Buyer Noida", "draft-noida@shop.example", "+91 90000 00311", home=ids["studio"]["NOI"])
    c2 = make_customer(sa, "Draft Buyer Surat", "draft-surat@shop.example", "+91 90000 00312", home=ids["studio"]["SUR"])
    c3 = make_customer(sa, "Draft Buyer NY", "draft-ny@shop.example", "+1 212 555 0313", home=ids["studio"]["NYC"])
    d1 = _draft(sm1, c1["id"], ids["studio"]["NOI"], ids["swatch"][43:45])
    d2 = _draft(sm1, c2["id"], ids["studio"]["SUR"], ids["swatch"][45:46])
    d3 = _draft(sm2, c3["id"], ids["studio"]["NYC"], ids["swatch"][46:47])
    sm1.ok("post", f"/visits/{d2['id']}/cancel", {"reason": "Duplicate visit"})
    issued = issue_visit(sm1, c1["id"], ids["studio"]["NOI"], ids["swatch"][47:48])

    def nos(a, **params):
        return [r["no"] for r in a.ok("get", "/visits/drafts", params={"limit": 200, **params})["items"]]

    mine = nos(sm1)
    assert d1["no"] in mine and d2["no"] not in mine and issued["no"] not in mine   # open drafts only, no issued visits
    assert d3["no"] not in mine                                                       # New York is not Arjun's studio
    assert d2["no"] in nos(sm1, state="cancelled") and d1["no"] not in nos(sm1, state="cancelled")
    assert {d1["no"], d2["no"]} <= set(nos(sm1, state="all"))
    row = sm1.ok("get", "/visits/drafts", params={"q": "draft-noida@shop"})["items"]
    assert [r["no"] for r in row] == [d1["no"]]
    assert row[0]["customer"]["mobile"] and row[0]["lines"] == 2 and row[0]["last_change_at"]
    assert nos(sm1, q="00311") == [d1["no"]]                                          # phone digits
    assert nos(sm1, studio_id=str(ids["studio"]["SUR"])) == []
    assert sm1.get("/visits/drafts", params={"studio_id": str(ids["studio"]["NYC"])}).status_code == 403
    people = {p["name"]: p["id"] for p in sm1.ok("get", "/visits/drafts/people")}
    assert "Arjun Batra" in people and "Emily Carter" not in people
    assert d1["no"] in nos(sm1, person_id=people["Arjun Batra"])
    assert nos(sm1, idle_days=7) == [] or d1["no"] not in nos(sm1, idle_days=7)       # just touched, so not idle
    clock.shift(days=10)
    try:
        assert d1["no"] in nos(sm1, idle_days=7)
    finally:
        clock.shift(reset=True)
    tomorrow = (today() + timedelta(days=1)).isoformat()
    assert nos(sm1, date_from=tomorrow) == []
    assert sm1.get("/visits/drafts", params={"state": "bogus"}).status_code == 422
    assert d3["no"] in nos(sa)


def test_review_page_data(api, ids):
    sa, sm1, sm2 = api("sa"), api("sm1"), api("sm2")
    c = make_customer(sa, "Review Buyer", "review@shop.example", "+91 90000 00511", home=ids["studio"]["NOI"])
    d = _draft(sm1, c["id"], ids["studio"]["NOI"], ids["swatch"][36:38])
    r = sm1.ok("get", f"/visits/{d['id']}/review")
    assert r["status"] == "Draft" and all(x["ok"] for x in r["checks"]) and r["errors"] == []
    assert r["email"]["to"] == "review@shop.example" and r["email"]["cc"] == "arjun.batra@example.com"
    body = r["email"]["body"]
    assert "Hello Review," in body and d["line_items"][0]["code"] in body and r["expires_on"] in body
    assert r["issue_no_pattern"].startswith("SIN-NOI-") and len(r["reminder_dates"]) == len(r["reminder_days"])
    assert sm2.get(f"/visits/{d['id']}/review").status_code in (403, 404)       # another studio's draft
    sm1.ok("post", f"/visits/{d['id']}/checkout", {"version": sm1.ok("get", f"/visits/{d['id']}")["version"]})
    assert sm1.ok("get", f"/visits/{d['id']}/review")["status"] == "Issued"


def test_review_flags_missing_email(api, ids):
    sa, sm1 = api("sa"), api("sm1")
    c = make_customer(sa, "No Mail Buyer", "", "+91 90000 00512", home=ids["studio"]["NOI"])
    d = _draft(sm1, c["id"], ids["studio"]["NOI"], ids["swatch"][38:39])
    r = sm1.ok("get", f"/visits/{d['id']}/review")
    email_check = next(x for x in r["checks"] if x["key"] == "email")
    assert email_check["ok"] is False and any(e["field"] == "email" for e in r["errors"])
