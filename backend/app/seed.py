"""Load starting data: studios, users, sample types, catalogue, couriers and settings.

    python -m app.seed            # masters only (safe for a new production database)
    python -m app.seed --demo     # plus demo customers, visits and D&D engagements (development only)

Users get a temporary password printed once; they must change it at first sign-in.
In development (FCV_ENV=development) every demo user gets the password  Studio@2026  instead.
"""
import random
import sys
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import select

from app.core import clock
from app.core.config import get_settings
from app.core.db import session
from app.core.security import hash_password, new_opaque_token
from app.models import Courier, Sample, SampleType, Studio, User
from app.services.context import Ctx
from app.services.rules import norm_email

DEV_PASSWORD = "Studio@2026"

STUDIOS = [("NOI", "Noida Studio", "Noida", "Asia/Kolkata"), ("SUR", "Surat Studio", "Surat", "Asia/Kolkata"),
           ("JAI", "Jaipur Studio", "Jaipur", "Asia/Kolkata"), ("TIR", "Tirupur Studio", "Tirupur", "Asia/Kolkata"),
           ("NYC", "New York Studio", "New York", "America/New_York")]
USERS = [("Rohan Mehta", "rohan.mehta@example.com", "SA", []), ("Kavita Iyer", "kavita.iyer@example.com", "STA", []),
         ("Arjun Batra", "arjun.batra@example.com", "SM", ["NOI", "SUR"]), ("Emily Carter", "emily.carter@example.com", "SM", ["NYC"]),
         ("Lakshmi Raman", "lakshmi.raman@example.com", "SM", ["TIR", "JAI"]),
         ("Sneha Kulkarni", "sneha.kulkarni@example.com", "DD", []), ("Farhan Qureshi", "farhan.qureshi@example.com", "DD", [])]
TYPES = [("Swatch", "pcs", "1", "10"), ("Yardage", "m", "0.5", "25"), ("Hanger", "pcs", "1", "5"), ("Garment", "pcs", "1", "3"),
         ("Collection book", "pcs", "1", "2"), ("Other", "pcs", "1", "5")]
# Tracking pages (editable in Settings). {tracking} is replaced by the tracking number where the courier supports it.
COURIERS = [("Blue Dart", "https://www.bluedart.com/tracking"), ("DTDC", "https://www.dtdc.com/track"),
            ("Delhivery", "https://www.delhivery.com/tracking"), ("Other / hand delivery", "")]

FIBRES = [("Modal", "Modal 100%"), ("Viscose", "Viscose 100%"), ("Lyocell", "Lyocell 100%"), ("Viscose-Linen", "Viscose 70% Linen 30%"),
          ("Modal-Cotton", "Modal 50% Cotton 50%"), ("Lyocell-Silk", "Lyocell 80% Silk 20%"), ("Viscose-Elastane", "Viscose 95% Elastane 5%")]
CONSTRUCTIONS = [("Twill", "twill"), ("Crepe", "plain"), ("Satin", "satin"), ("Poplin", "plain"), ("Jersey", "knit"), ("Dobby", "twill"),
                 ("Georgette", "plain"), ("Rib Knit", "knit"), ("Printed Rayon", "print")]
COLOURS = [("Indigo", "#2f3f86"), ("Marigold", "#e0a526"), ("Sage", "#8fa58a"), ("Madder", "#a8323c"), ("Ecru", "#e7dfcc"),
           ("Charcoal", "#3b3d42"), ("Teal", "#1f6f73"), ("Blush", "#e3b3ad"), ("Olive", "#6b6b34"), ("Sky", "#8fb6d8"),
           ("Plum", "#5e2f55"), ("Rust", "#a6522c"), ("Black", "#1c1c1e"), ("White", "#f6f5f1")]
COLLECTIONS = ["Monsoon SS27", "Resort SS27", "Heritage Weaves", "Knit Lab", "Everyday Essentials"]


def seed_masters(db) -> dict[str, str]:
    dev = get_settings().env in ("development", "test")
    passwords = {}
    if db.scalar(select(Studio.id).limit(1)):
        print("Masters already present; nothing to do.")
        return passwords
    studios = {}
    for code, name, city, tz in STUDIOS:
        studios[code] = Studio(code=code, name=name, city=city, timezone=tz)
        db.add(studios[code])
    for name, email, role, sts in USERS:
        pw = DEV_PASSWORD if dev else new_opaque_token()[:14] + "Aa1"
        u = User(name=name, email=email, email_norm=norm_email(email), role=role, password_hash=hash_password(pw), must_change_password=not dev)
        u.studios = [studios[s] for s in sts]
        db.add(u)
        passwords[email] = pw
    types = {}
    for name, unit, step, mx in TYPES:
        types[name] = SampleType(name=name, unit=unit, step=Decimal(step), max_qty=Decimal(mx))
        db.add(types[name])
    db.flush()
    r = random.Random(42)
    weights = ["Swatch"] * 3 + ["Yardage"] * 2 + ["Hanger"] * 2 + ["Garment", "Collection book", "Other"]
    for i in range(72):
        f, c, col, coll = r.choice(FIBRES), r.choice(CONSTRUCTIONS), r.choice(COLOURS), r.choice(COLLECTIONS)
        t = "Collection book" if i in (20, 33, 46, 61) else r.choice(weights)
        name = f"{f[0]} {c[0]} – {col[0]}"
        if t == "Garment":
            name = f"{col[0]} {['shirt dress', 'kurta', 'wrap top', 'co-ord set'][i % 4]} in {f[0]} {c[0]}"
        if t == "Collection book":
            name = f"{coll} collection book"
        db.add(Sample(code=f"LV-{24000 + (i + 1) * 7}", name=name, type_id=types[t].id, collection=coll,
                      season="SS27" if "SS27" in coll else r.choice(["SS27", "AW27", "Core"]), composition=f[1],
                      gsm=(160 + r.randrange(80)) if c[1] == "knit" else (80 + r.randrange(140)), colour=col[1], colour_name=col[0],
                      weave="book" if t == "Collection book" else c[1], active=i not in (17, 51)))
    for name, url in COURIERS:
        db.add(Courier(name=name, url=url))
    db.commit()
    return passwords


def seed_demo(db) -> None:
    """Demo history built through the real services, so every rule and audit entry applies."""
    from app.services import customers, dd, visits
    users = {u.email.split(".")[0]: u for u in db.scalars(select(User))}
    st = {s.code: s for s in db.scalars(select(Studio))}
    smp = list(db.scalars(select(Sample).where(Sample.active).order_by(Sample.code)))
    cour = {c.name: c for c in db.scalars(select(Courier))}

    def as_(who):
        return Ctx(db, user=users[who])

    cust = {}
    for name, comp, email, mob, city, home in [
        ("Neha Kapoor", "Kesar Apparel Exports", "neha.kapoor@kesar-apparel.example", "+91 98201 44521", "Noida", "NOI"),
        ("Imran Shaikh", "Meher Fashions", "imran@meherfashions.example", "+91 99300 11872", "Surat", "SUR"),
        ("Priya Nair", "Threadline Knits", "priya.nair@threadline.example", "+91 94430 66218", "Tirupur", "TIR"),
        ("Daniel Brooks", "Hudson & Pike Apparel", "dbrooks@hudsonpike.example", "+1 212 555 0148", "New York", "NYC"),
        ("Sunita Rathore", "Rangrez Handlooms", "sunita@rangrez.example", "+91 98290 31045", "Jaipur", "JAI"),
        ("Karthik Subramanian", "Coimbatore Garment Co.", "karthik@cbegarments.example", "+91 94422 50981", "Coimbatore", "TIR"),
        ("Rahul Jain", "Jain Prints", "", "+91 99820 66014", "Jaipur", "JAI")]:
        cust[name.split()[0]] = customers.save_customer(as_("rohan"), {"name": name, "company": comp, "email": email, "mobile": mob,
                                                                     "city": city, "home_studio_id": st[home].id})
    today = clock.local_date("Asia/Kolkata")
    v = visits.start_visit(as_("arjun"), {"customer_id": cust["Neha"].id, "studio_id": st["NOI"].id, "visit_date": today - timedelta(days=2),
                                          "purpose": "Seasonal sourcing"})
    for s in smp[:4]:
        visits.add_line(as_("arjun"), v.id, s.id)
    visits.checkout(as_("arjun"), v.id)
    visits.record_feedback(as_("arjun"), v.id, v.lines[0].id, {"rating": 4, "interest": "Interested", "channel": "Phone", "comment": "Wants 400 m"})
    v2 = visits.start_visit(as_("arjun"), {"customer_id": cust["Imran"].id, "studio_id": st["SUR"].id, "visit_date": today, "purpose": "New collection development"})
    for s in smp[5:8]:
        visits.add_line(as_("arjun"), v2.id, s.id)
    visits.save_draft(as_("arjun"), v2.id)
    v3 = visits.start_visit(as_("emily"), {"customer_id": cust["Daniel"].id, "studio_id": st["NYC"].id,
                                           "visit_date": clock.local_date("America/New_York"), "purpose": "Seasonal sourcing"})
    for s in smp[10:12]:
        visits.add_line(as_("emily"), v3.id, s.id)
    visits.checkout(as_("emily"), v3.id)

    e = dd.create(as_("sneha"), {"customer_id": cust["Neha"].id, "date": today - timedelta(days=10), "type": "Sample dispatch",
                                 "purpose": "AW27 development swatches"})
    for s in smp[20:23]:
        dd.add_sample(as_("sneha"), e.id, s.id)
    dd.save_dispatch(as_("sneha"), e.id, {"courier_id": cour["Blue Dart"].id, "tracking_no": "41208813377",
                                          "address": "Kesar Apparel Exports, Plot 22, Sector 63, Noida 201301",
                                          "dispatch_date": today - timedelta(days=9), "delivered_date": today - timedelta(days=8)})
    dd.set_blacklist(as_("sneha"), cust["Rahul"].id, "Blacklisted", "B", "Unresponsive after repeated dispatches; samples not returned.")


def main(argv):
    with session() as db:
        pw = seed_masters(db)
        for email, p in pw.items():
            print(f"{email:32} {p}")
        if "--demo" in argv:
            if get_settings().is_production:
                print("Refusing to load demo data in production.")
                return 1
            seed_demo(db)
            print("Demo data loaded.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
