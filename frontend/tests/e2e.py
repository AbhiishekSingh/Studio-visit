"""Browser test of the React app against the real FastAPI backend and PostgreSQL.

Prerequisites: API on :8000 with demo data (python -m app.seed --demo), `npx vite preview --port 4173`.
Run:  python tests/e2e.py [base_url]
"""
import json
import os
import subprocess
import sys
import time

from playwright.sync_api import expect, sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:4173"
PW = "Studio@2026"
RESULTS, ERRORS = [], []
SHOTS = os.environ.get("SHOTS", "/tmp/fe-shots")
os.makedirs(SHOTS, exist_ok=True)


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok), str(detail)[:200]))
    print(("PASS " if ok else "FAIL ") + name + (f" :: {detail}" if detail and not ok else ""))


def newpage(b, viewport=(1360, 900)):
    ctx = b.new_context(viewport={"width": viewport[0], "height": viewport[1]})
    ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin=BASE)
    p = ctx.new_page()
    p.on("pageerror", lambda e: ERRORS.append(f"pageerror: {e}"))
    p.on("console", lambda m: ERRORS.append(f"console: {m.text}") if m.type == "error" and "401" not in m.text and "403" not in m.text and "422" not in m.text and "fonts" not in m.text else None)
    return ctx, p


def login(p, email):
    p.goto(BASE + "/")
    p.get_by_label("Work email").fill(email)
    p.get_by_label("Password").fill(PW)
    p.get_by_role("button", name="Sign in").click()
    p.wait_for_selector(".shell", timeout=10000)


def token_for(issue_no):
    """Read the customer's link token from the database (as the email would carry it)."""
    code = f"""
from sqlalchemy import select
from app.core.db import session
from app.core.security import decrypt
from app.models import Issue
with session() as db:
    i = db.scalar(select(Issue).where(Issue.no == {issue_no!r}))
    db.refresh(i)
    print(decrypt(i.token.token_enc))
"""
    out = subprocess.run([sys.executable, "-c", code], cwd=os.environ.get("BACKEND_DIR", "/home/claude/backend"), capture_output=True, text=True,
                         env={**os.environ, "FCV_DATABASE_URL": os.environ.get("FCV_DATABASE_URL", "postgresql+psycopg://postgres@localhost:5432/fcvisit")})
    return out.stdout.strip().splitlines()[-1]


with sync_playwright() as pw:
    b = pw.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])

    # ---------------- Studio Manager: start a visit, cart, checkout ----------------
    ctx, p = newpage(b)
    p.goto(BASE + "/")
    p.get_by_label("Work email").fill("arjun.batra@example.com")
    p.get_by_label("Password").fill("wrong-password")
    p.get_by_role("button", name="Sign in").click()
    check("wrong password shows a generic error", p.get_by_text("Email or password is incorrect.").is_visible() or p.wait_for_selector("text=Email or password is incorrect.", timeout=5000))
    login(p, "arjun.batra@example.com")
    p.wait_for_selector("h1:has-text('Today')")
    check("manager lands on Today", p.get_by_role("heading", name="Today").is_visible())
    nav = p.locator("nav").inner_text()
    check("manager menu has Audit trail but no D&D or admin items", "D&D" not in nav and "Studios & users" not in nav and "Audit trail" in nav, nav)
    p.screenshot(path=f"{SHOTS}/01-today.png", full_page=True)

    p.get_by_role("link", name="Customers").click()
    p.wait_for_selector("table.tbl")
    names = p.locator("table.tbl tbody").inner_text()
    check("manager sees only customers linked to Noida/Surat", "Neha Kapoor" in names and "Imran Shaikh" in names and "Daniel Brooks" not in names and "Priya" not in names, names[:200])

    p.get_by_role("link", name="Start a visit").first.click()
    p.get_by_label("Search customers").fill("Neha")
    p.locator(".cres-i", has_text="Neha Kapoor").click()
    p.wait_for_selector(".ovr")
    check("pending-feedback alert shown before selecting samples", "awaiting feedback" in p.locator(".ovr").inner_text())
    start_btn = p.get_by_role("button", name="Start visit and pick samples")
    check("cannot continue until the alert is acknowledged", start_btn.is_disabled())
    p.get_by_label("I have reviewed the pending feedback and want to continue.").check()
    p.get_by_label("Reason for continuing (optional)").fill("Customer asked for more options")
    p.get_by_label("Studio").select_option(label="Noida Studio")
    p.get_by_label("Purpose").select_option("Seasonal sourcing")
    p.screenshot(path=f"{SHOTS}/02-start-visit.png", full_page=True)
    start_btn.click()
    try:
        p.wait_for_selector(".ws, .modal:has-text('A draft is already open')", timeout=10000)
        if p.locator(".modal:has-text('A draft is already open')").count():
            p.get_by_role("button", name="Start a new visit anyway").click()
        p.wait_for_selector(".ws", timeout=10000)
    except Exception:
        p.screenshot(path=f"{SHOTS}/err-start.png", full_page=True)
        print("START ERROR:", p.locator(".callout.bad").all_inner_texts())
        raise
    check("visit started, workspace open", "V-NOI-" in p.locator(".ws-head h1").inner_text())
    visit_url = p.url

    tiles = p.locator(".tile")
    tiles.nth(0).get_by_role("button").click()
    p.wait_for_selector(".cl")
    tiles.nth(1).get_by_role("button").click()
    expect(p.locator(".cl")).to_have_count(2)
    check("two samples added to cart", p.locator(".cl").count() == 2)
    before = p.locator(".cl").first.locator("input.qty").input_value()
    p.locator(".cl").first.get_by_label("Increase").click()
    expect(p.locator(".cl").first.locator("input.qty")).not_to_have_value(before)
    check("quantity increased by the type's step", float(p.locator(".cl").first.locator("input.qty").input_value()) > float(before))
    p.locator(".cl").nth(1).locator(".rm").click()
    expect(p.locator(".cl")).to_have_count(1)
    p.get_by_role("button", name="Undo").click()
    expect(p.locator(".cl")).to_have_count(2)
    check("remove and undo work", p.locator(".cl").count() == 2)
    p.get_by_role("button", name="Save draft").click()
    p.wait_for_selector("text=Draft saved")
    p.reload()
    p.wait_for_selector(".cl")
    check("cart survives a page reload (session refreshed from cookie)", p.locator(".cl").count() == 2)
    p.screenshot(path=f"{SHOTS}/03-workspace.png", full_page=True)
    p.locator(".cart").screenshot(path=f"{SHOTS}/03b-cart.png")
    cart_txt = p.locator(".cart").inner_text()
    check("cart has no step/max or 'not saved' text", "steps of" not in cart_txt and "Not saved yet" not in cart_txt and "saved" in cart_txt)
    b1, b2 = p.get_by_role("button", name="Save draft").bounding_box(), p.locator(".cart").get_by_role("link", name="Review and issue").bounding_box()
    check("cart buttons sit in one row and are small", abs(b1["y"] - b2["y"]) < 2 and b1["height"] <= 34 and b2["height"] <= 34)
    check("visit page has no Activity tab", p.get_by_role("tab", name="Activity").count() == 0 and p.locator(".tabs >> text=Activity").count() == 0)

    p.locator(".cart").get_by_role("link", name="Review and issue").click()
    p.wait_for_selector(".rv-sum >> text=Ready to issue?")
    check("Review and issue opens as a full page, not a popup", "/review" in p.url and p.locator(".modal").count() == 0)
    p.screenshot(path=f"{SHOTS}/04-checkout.png", full_page=True)
    rtxt = p.locator("main").inner_text()
    check("review page shows customer, samples, email preview and issue note preview",
          all(x in rtxt for x in ("Neha Kapoor", "neha.kapoor@kesar-apparel.example", "Samples being issued", "Email the customer will receive", "Sample Issue Note preview", "SIN-NOI-")))
    check("review page lists the checks, all passing", p.locator(".rv-checks li.ok").count() == p.locator(".rv-checks li").count() > 0)
    check("review page shows earlier samples still awaiting feedback", "Earlier samples still awaiting feedback" in rtxt)
    q0 = p.locator(".rv-lines input.qty").first.input_value()
    p.locator(".rv-lines").get_by_role("button", name="More", exact=False).first.click()
    expect(p.locator(".rv-lines input.qty").first).not_to_have_value(q0)
    check("quantity can be changed on the review page", float(p.locator(".rv-lines input.qty").first.input_value()) > float(q0))
    p.locator(".rv-lines").get_by_role("button", name="Less", exact=False).first.click()
    expect(p.locator(".rv-lines input.qty").first).to_have_value(q0)
    p.get_by_role("button", name="Issue samples").dblclick()
    p.wait_for_url(lambda u: "/review" not in u, timeout=10000)
    p.wait_for_selector(".tabs >> text=Issue note", timeout=10000)
    head = p.locator(".page-head h1").inner_text()
    check("checkout issues the visit", "SIN-NOI-" in head and "Issued" in head, head)
    issue_no = head.split()[0]
    p.get_by_role("tab", name="Emails").click()
    p.wait_for_selector("table.tbl")
    em = p.locator("table.tbl tbody tr")
    check("double click sent exactly one summary email", em.count() == 1 and "Issue summary" in em.first.inner_text(), em.count())
    p.get_by_role("tab", name="Issue note").click()
    check("Sample Issue Note shows the number", issue_no in p.locator("#note").inner_text())
    p.get_by_role("tab", name="Samples & feedback").click()
    p.get_by_role("button", name="Copy customer link").click()
    p.wait_for_selector("text=Customer feedback link copied.")
    link = p.evaluate("navigator.clipboard.readText()")
    check("staff can copy the customer link", "/feedback/" in link, link)

    # staff records feedback for line 2
    p.get_by_role("button", name="Record feedback").nth(1).click()
    m = p.locator(".modal")
    m.locator(".rate label").nth(3).click()
    m.get_by_text("Interested", exact=True).click()
    m.get_by_text("Phone", exact=True).click()
    m.get_by_role("button", name="Save feedback").click()
    p.wait_for_selector("text=Feedback recorded.")
    check("staff feedback recorded", "Recorded by staff" in p.locator("table.tbl").inner_text())

    # direct URL to another studio's customer
    p.goto(BASE + "/customers")
    p.wait_for_selector("table.tbl")
    ctx.close()

    # ---------------- Customer: public feedback page ----------------
    tok = token_for(issue_no)
    cctx, cp = newpage(b, (390, 844))
    cp.goto(f"{BASE}/feedback/{tok}")
    cp.wait_for_selector(".fb-item")
    check("customer page shows no staff navigation", cp.locator("nav").count() == 0)
    item = cp.locator(".fb-item:not(.done)").first
    item.locator(".rate label").nth(4).click()
    item.locator(".seg label", has_text="Interested").first.click()
    item.get_by_role("button").click()
    cp.wait_for_selector("text=2 of 2 answered")
    check("customer feedback saved; all answered", cp.get_by_text("Thank you!").is_visible())
    cp.screenshot(path=f"{SHOTS}/05-public-feedback.png", full_page=True)
    cp.goto(f"{BASE}/feedback/not-a-real-token")
    cp.wait_for_selector(".fb-msg")
    check("invalid link shows a clear message", "not valid" in cp.locator(".fb-msg").inner_text())
    cctx.close()

    # ---------------- Super Admin: correct, settings, users ----------------
    ctx, p = newpage(b)
    login(p, "rohan.mehta@example.com")
    p.get_by_role("link", name="Studio visits").click()
    p.get_by_label("Search visits").fill(issue_no)
    p.wait_for_selector(f"text={issue_no}")
    p.get_by_role("link", name=issue_no).click()
    p.get_by_role("button", name="Correct issue").click()
    m = p.locator(".modal")
    m.get_by_label("Quantity for", exact=False).first.fill("3")
    m.get_by_label("Reason for the correction").fill("Customer took one more piece")
    m.get_by_role("button", name="Save correction").click()
    p.wait_for_selector("text=Issue note is now version 2")
    p.get_by_role("tab", name="Issue note").click()
    check("correction creates note version 2", "Version 2" in p.locator("#note").inner_text())
    p.screenshot(path=f"{SHOTS}/06-issued.png", full_page=True)

    p.get_by_role("link", name="Studios & users").click()
    p.get_by_role("button", name="New user").click()
    m = p.locator(".modal")
    m.get_by_label("Name").fill("Meera Shah")
    m.get_by_label("Work email").fill("meera.shah@example.com")
    m.get_by_text("Studio Manager", exact=True).click()
    m.get_by_label("Surat Studio").check()
    m.get_by_role("button", name="Create user").click()
    p.wait_for_selector(".temp-pw")
    temp = p.locator(".temp-pw").inner_text()
    check("new user gets a one-time temporary password", len(temp) >= 12)
    p.get_by_role("button", name="Done").click()

    p.get_by_role("link", name="Settings").click()
    p.get_by_label("Reminder days after issue").fill("7, 3")
    p.get_by_role("button", name="Save settings").click()
    p.wait_for_selector(".callout.bad")
    check("settings validation message shown", "increasing order" in p.locator(".callout.bad").inner_text())
    p.get_by_label("Reminder days after issue").fill("3, 7, 14")
    p.get_by_role("button", name="Save settings").click()
    p.wait_for_selector("text=Settings saved.")
    check("settings saved", True)

    p.get_by_role("link", name="Emails").click()
    p.wait_for_selector(".callout")
    em_txt = p.locator("main").inner_text()
    check("Emails page says plainly that email is not set up", "Email is not set up on the server" in em_txt)
    check("unsent emails show why they are waiting", "Not sent yet: email is not set up" in em_txt)
    p.get_by_role("link", name="Reports").click()
    p.wait_for_selector("table.tbl")
    with p.expect_download() as dl:
        p.get_by_role("button", name="Export CSV").click()
    check("report CSV downloads through the authenticated client", dl.value.suggested_filename.endswith(".csv"))
    p.get_by_role("link", name="Audit trail").click()
    p.wait_for_selector(".ag-head")
    check("audit trail starts grouped by customer, collapsed", p.locator(".ag-head").count() > 1 and p.locator(".ag-body").count() == 0)
    neha = p.locator(".ag-head", has_text="Neha Kapoor")
    check("customer row shows company, phone and email", "neha.kapoor@kesar-apparel.example" in neha.inner_text() and "Kesar" in neha.inner_text())
    check("entries with no customer are grouped last", "Other activity" in p.locator(".ag-head").last.inner_text())
    neha.click()
    p.wait_for_selector(".ag-body table.tbl")
    body = p.locator(".ag-body").inner_text()
    check("opening a customer shows their visits, cart, emails and corrections", all(x in body for x in ("Sample added", "Checked out and issued", "Email queued", "Administrative correction")))
    p.get_by_role("button", name="Collapse all").click()
    p.get_by_label("Search audit").fill("kesar-apparel")
    p.wait_for_timeout(700)
    check("search by email finds the customer", p.locator(".ag-head").count() == 1 and "Neha Kapoor" in p.locator(".ag-head").inner_text())
    p.get_by_label("Done by").select_option(label="Rohan Mehta")
    p.wait_for_timeout(500)
    p.locator(".ag-head").first.click()
    p.wait_for_selector(".ag-body table.tbl")
    rows = p.locator(".ag-body tbody tr")
    check("Done by filter keeps only that person's entries", rows.count() > 0 and all("Rohan Mehta" in rows.nth(i).inner_text() for i in range(rows.count())))
    p.get_by_role("button", name="Clear filters").click()
    p.get_by_label("View").select_option("person")
    p.wait_for_selector(".ag-head")
    check("group by person still available", p.locator(".ag-head", has_text="Rohan Mehta").count() == 1)
    p.get_by_label("View").select_option("time")
    p.wait_for_selector("table.tbl")
    check("audit trail lists the correction", "Administrative correction" in p.locator("table.tbl").inner_text())
    p.get_by_role("button", name="Rohan Mehta").click() if p.get_by_role("button", name="Rohan Mehta").count() else p.locator(".who-btn").click()
    p.get_by_role("button", name="Sign out").click()
    p.wait_for_selector(".si-card")
    p.reload()
    p.wait_for_selector(".si-card")
    check("sign out ends the session (reload stays signed out)", p.locator(".si-card").is_visible())
    ctx.close()

    # temporary password must be changed
    ctx, p = newpage(b)
    p.goto(BASE + "/")
    p.get_by_label("Work email").fill("meera.shah@example.com")
    p.get_by_label("Password").fill(temp)
    p.get_by_role("button", name="Sign in").click()
    p.wait_for_selector("text=Choose a new password")
    p.get_by_label("Temporary password").fill(temp)
    p.get_by_label("New password", exact=True).fill("Surat-Studio-2026")
    p.get_by_label("Repeat new password").fill("Surat-Studio-2026")
    p.get_by_role("button", name="Change password").click()
    p.wait_for_selector("h1:has-text('Today')", timeout=10000)
    check("first sign-in forces a password change, then opens the app", p.get_by_role("heading", name="Today").is_visible())
    ctx.close()

    # ---------------- D&D user ----------------
    ctx, p = newpage(b)
    login(p, "sneha.kulkarni@example.com")
    p.wait_for_selector("text=Delivery follow-ups")
    nav = p.locator("nav").inner_text()
    check("D&D user lands on D&D; no Studio menu items", "/dd" in p.url and "Studio visits" not in nav and "Start a visit" not in nav, nav)
    p.goto(BASE + "/visits")
    p.wait_for_selector("text=can’t open this page")
    check("D&D user is refused the Studio visits page", True)
    p.goto(BASE + "/dd")
    p.locator("table.tbl a").first.click()
    p.wait_for_selector("text=Dispatch")
    trk = p.get_by_role("link", name="Open Blue Dart tracking")
    check("tracking link opens the courier page in a new tab", trk.get_attribute("target") == "_blank" and trk.get_attribute("href").startswith("https://"))
    p.get_by_role("button", name="Complete follow-up").click()
    m = p.locator(".modal")
    m.get_by_label("Outcome").fill("Received in good condition; buyer reviewing")
    m.get_by_label("Set a next action").check()
    m.locator("input[maxlength='300']").fill("Call for bulk quantity")
    m.get_by_role("button", name="Complete follow-up").click()
    p.wait_for_selector("text=Follow-up completed.")
    check("follow-up completed with a next action", "Call for bulk quantity" in p.locator(".na-t").inner_text())
    p.screenshot(path=f"{SHOTS}/07-dd.png", full_page=True)
    p.goto(BASE + "/dd")
    p.get_by_role("button", name="New engagement").click()
    m = p.locator(".modal")
    m.get_by_placeholder("Search name, company, email or mobile").fill("Rahul")
    m.locator(".cres-i", has_text="Rahul Jain").click()
    check("blacklisted customer warning shown to D&D user", "Only a Super Admin" in m.inner_text())
    m.get_by_role("combobox").first.select_option("Customer visit")
    m.get_by_role("button", name="Create engagement").click()
    p.wait_for_selector(".modal .callout.bad >> nth=1")
    check("server refuses the blacklisted engagement", "blacklisted" in m.inner_text().lower())
    ctx.close()

    # ---------------- studio manager audit trail ----------------
    ctx, p = newpage(b)
    login(p, "arjun.batra@example.com")
    p.get_by_role("link", name="Audit trail").click()
    p.wait_for_selector(".ag-head")
    p.screenshot(path=f"{SHOTS}/09-audit-customers-collapsed.png", full_page=True)
    p.locator(".ag-head", has_text="Neha Kapoor").click()
    p.wait_for_selector(".ag-body table.tbl")
    p.screenshot(path=f"{SHOTS}/10-audit-customer-open.png", full_page=True)
    heads = p.locator(".ag-list").inner_text()
    check("manager sees the Audit trail page", "Neha Kapoor" in heads and "Checked out and issued" in heads)
    check("manager audit hides New York customers and D&D activity", "Daniel Brooks" not in heads and "DD-" not in heads)
    p.get_by_role("link", name="Customers").click()
    p.locator("text=Neha Kapoor").first.click()
    p.wait_for_selector("text=Studio samples issued")
    check("customer page has no Activity tab", p.locator(".tabs >> text=Activity").count() == 0)

    # ---------------- drafts page ----------------
    p.get_by_role("link", name="Drafts").click()
    p.wait_for_selector("table.draft-tbl")
    p.screenshot(path=f"{SHOTS}/11-drafts.png", full_page=True)
    dtxt = p.locator("table.draft-tbl").inner_text()
    check("drafts page lists open drafts with customer contact", "Imran Shaikh" in dtxt and "imran@meherfashions.example" in dtxt)
    check("drafts page shows no issued visits", "SIN-" not in dtxt)
    p.get_by_label("Search drafts").fill("99300")
    p.wait_for_timeout(600)
    check("draft search by phone", p.locator("table.draft-tbl tbody tr").count() == 1)
    p.get_by_label("Search drafts").fill("")
    p.wait_for_timeout(600)
    p.locator("table.draft-tbl tbody tr", has_text="Imran Shaikh").click()
    p.wait_for_selector(".modal >> text=Samples in the cart")
    p.screenshot(path=f"{SHOTS}/12-draft-detail.png", full_page=True)
    mtxt = p.locator(".modal").inner_text()
    check("clicking a draft shows its full details", all(x in mtxt for x in ("Imran Shaikh", "Meher Fashions", "imran@meherfashions.example", "LV-24042", "Started by")))
    p.locator(".modal").get_by_role("button", name="Open draft").click()
    p.wait_for_selector(".cart")
    check("Open draft goes to the cart", "/visit/" in p.url)
    p.go_back()
    p.wait_for_selector("table.draft-tbl")
    p.get_by_label("Status").select_option("cancelled")
    p.wait_for_timeout(600)
    check("cancelled filter hides open drafts", "Imran Shaikh" not in (p.locator("main").inner_text()))
    ctx.close()

    # ---------------- mobile layout smoke ----------------
    ctx, p = newpage(b, (390, 844))
    login(p, "arjun.batra@example.com")
    p.goto(visit_url)
    p.wait_for_selector(".page-head")
    p.screenshot(path=f"{SHOTS}/08-mobile-visit.png", full_page=True)
    check("mobile visit page renders", p.locator(".page-head h1").is_visible())
    ctx.close()
    b.close()

fails = [r for r in RESULTS if not r[1]]
print(json.dumps({"passed": len(RESULTS) - len(fails), "failed": len(fails), "errors": ERRORS[:10]}, indent=1))
sys.exit(1 if fails else 0)
