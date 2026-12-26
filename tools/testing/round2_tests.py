"""The ten board ideas (Dec 2026), tested against the strict mock. Run by test_server.py, which hands over its helpers."""
import datetime as dt
import hashlib
import hmac
import json
import time

import anvil
import anvil.http
import anvil.secrets
import anvil.server
import fake_stripe


def run(M, T, call, as_user, ok, bad, denied, person):
    C, Mo, Cards = M["common"], M["Model"], M["Cards"]
    now = C.now()
    A, B = person("own-a@example.com", "Olive Owner"), person("own-b@example.com", "Bruno Owner")
    tea, tom, tia = person("tea@example.com", "Tea Teacher"), person("tom@example.com", "Tom Teacher"), person("tia@example.com", "Tia Teacher")
    s1, s2, s3 = person("s1@example.com", "Sol One"), person("s2@example.com", "Sam Two"), person("s3@example.com", "Sky Three")
    stranger = person("zed@example.com")
    studios = {}
    for u, name in ((A, "Alder Yoga"), (B, "Birch Yoga")):
        as_user(u)
        slug = ok(call("create_studio", {"name": name, "neighbourhood": "Villeray", "styles": ["Yin", "Vinyasa"], "rows": 3, "cols": 3}))["slug"]
        studios[slug] = T.studios.get(slug=slug)
        studios[slug]["status"] = "live"
    a, b = studios["alder-yoga"], studios["birch-yoga"]
    as_user(A)
    for u, styles in ((tea, ["Yin"]), (tom, ["Yin"]), (tia, ["Vinyasa"])):
        ok(call("save_staff", "alder-yoga", {"email": u["email"], "name": u["display_name"], "styles": styles, "pay_base": 40, "pay_per_head": 2.55, "pay_after": 1, "pay_hour": 10.1}))
    staff = {t["name"]: t for t in T.staff.search(studio=a)}
    room = T.rooms.search(studio=a)[0]

    def klass(s=a, title="Evening Yin", hours=30, cap=2, teacher=None, **kw):
        r = T.rooms.search(studio=s)[0]
        t = teacher or (staff["Tea Teacher"] if s is a else T.staff.search(studio=s)[0])
        at = now + dt.timedelta(hours=hours)
        return T.classes.add_row(studio=s, series="x", title=title, style="Yin", level="all", intensity=2, heated=False, tags=[], about="", teacher=t, orig_teacher=t, room=r,
                                 start=at, minutes=75, capacity=cap, booked=0, waiting=0, kind="class", price=0, status="scheduled", cancel_note="", is_demo=False, **kw)

    def wallet(u, s, **kw):
        d = dict(user=u, studio=s, product=None, name="10-class pack", kind="pack", credits_total=10, credits_left=10, starts=now - dt.timedelta(days=100),
                 expires=now + dt.timedelta(days=200), paused_until=None, paid=True, pay_method="card", price=100, source="buy", created=now, is_demo=False)
        return T.passes.add_row(**dict(d, **kw))
    for u in (s1, s2, s3):
        for s in (a, b):
            as_user(u)
            ok(call("sign_waiver", s["slug"], u["display_name"]))
    P = {u["display_name"]: wallet(u, a) for u in (s1, s2, s3)}

    # ------------------------------------------------------------------ late-cancel rules
    as_user(A)
    st = call("manage_settings", "alder-yoga")["studio"]
    assert "owed" not in st["rule_text"]
    ok(call("save_studio", "alder-yoga", dict(st, rule={"late_fee": 10, "noshow_fee": 12.5}, cancel_hours=12)))
    c = klass(hours=5, cap=1)
    as_user(None)
    txt = call("get_class", c.get_id())["class"]["studio"]["rule_text"]
    assert "12 hours" in txt and "$10" in txt and "$12.50" in txt and "No card is ever charged" in txt, txt
    as_user(s1)
    k1 = ok(call("book_class", c.get_id()))["booking"]
    assert k1["terms"]["late_fee"] == 10 and k1["terms_text"] == txt
    as_user(A)
    ok(call("save_studio", "alder-yoga", dict(st, rule={"late_fee": 80, "noshow_fee": 90}, cancel_hours=2)))
    as_user(s1)
    r = ok(call("cancel_booking", k1["id"]))
    assert r["result"] == "late" and r["fee"] == 10, ("the rule of the booking day counts, not today's", r)
    row = T.bookings.get_by_id(k1["id"])
    assert P["Sol One"]["credits_left"] == 9 and row["fee_state"] == "owed"
    bad(call("cancel_booking", k1["id"]), "a second tap changes nothing")
    assert P["Sol One"]["credits_left"] == 9
    as_user(tea)
    assert denied("forgive", k1["id"], "Sick") and denied("fee_paid", k1["id"])
    as_user(A)
    assert [f["amount"] for f in call("manage_day", "alder-yoga")["fees"]] == [10]
    bad(call("forgive", k1["id"], ""), "a reason is needed")
    ok(call("forgive", k1["id"], "Sick child"))
    assert P["Sol One"]["credits_left"] == 10 and row["fee_state"] == "waived" and row["waived"]["reason"] == "Sick child" and row["waived"]["by"] == "Olive Owner"
    bad(call("forgive", k1["id"], "Twice"))
    assert P["Sol One"]["credits_left"] == 10
    det = call("client_detail", "alder-yoga", s1.get_id())
    assert det["bookings"][0]["waived"] == "Sick child"
    as_user(s1)
    assert "Sick child" not in json.dumps(call("inbox")), "the reason stays with the team"
    c = klass(hours=-4)
    nb = T.bookings.add_row(klass=c, user=s2, studio=a, pass_used=P["Sam Two"], start=c["start"], status="booked", created=now, updated=now, is_demo=False, terms={"hours": 12, "late_fee": 10, "noshow_fee": 12.5, "refill_free": True})
    old = T.bookings.add_row(klass=c, user=s3, studio=a, pass_used=P["Sky Three"], start=c["start"], status="booked", created=now, updated=now, is_demo=False)
    as_user(A)
    ok(call("set_attendance", nb.get_id(), "no_show")); assert nb["fee_state"] == "owed" and nb["fee"] == 12.5
    ok(call("set_attendance", nb.get_id(), "checked_in")); assert not nb["fee_state"]
    ok(call("set_attendance", nb.get_id(), "no_show")); ok(call("fee_paid", nb.get_id(), "cash")); assert nb["fee_state"] == "paid"
    bad(call("fee_paid", nb.get_id()))
    ok(call("set_attendance", old.get_id(), "no_show")); assert not old["fee_state"], "a booking from before the fee can't owe one"
    ok(call("save_studio", "alder-yoga", dict(st, rule={"late_fee": 0, "noshow_fee": 0}, cancel_hours=12)))

    # ------------------------------------------------------------------ waitlist that fills itself
    def full(hours, cap=1):
        c = klass(hours=hours, cap=cap)
        as_user(s1); k = ok(call("book_class", c.get_id()))["booking"]
        as_user(s2); w2 = ok(call("book_class", c.get_id(), None, None, 0, True))["booking"]
        as_user(s3); w3 = ok(call("book_class", c.get_id(), None, None, 0, True))["booking"]
        assert (k["status"], w2["status"], w3["status"]) == ("booked", "waitlist", "waitlist") and w2["wl_ask"]
        return c, k, T.bookings.get_by_id(w2["id"]), T.bookings.get_by_id(w3["id"])
    c, k, w2, w3 = full(30)
    before = P["Sam Two"]["credits_left"]
    as_user(s1); assert ok(call("cancel_booking", k["id"]))["result"] == "refunded"
    assert w2["status"] == "waitlist" and w2["offer_until"] is not None and w3["offer_until"] is None and c["booked"] == 1, "the mat is held, not given"
    assert 19 * 60 < (w2["offer_until"] - C.now()).total_seconds() <= 20 * 60
    assert P["Sam Two"]["credits_left"] == before, "an offer costs nothing"
    as_user(stranger); bad(call("offer_answer", w2.get_id(), True))
    as_user(s3); bad(call("offer_answer", w3.get_id(), True), "not your turn")
    w2["offer_until"] = C.now() - dt.timedelta(seconds=1)
    as_user(None); call("get_class", c.get_id())  # anybody opening the app decides it
    assert w2["offer_until"] is None and w2["status"] == "waitlist" and w3["offer_until"] is not None and c["booked"] == 1
    as_user(s2); bad(call("offer_answer", w2.get_id(), True), "the time ran out")
    as_user(s3); assert ok(call("offer_answer", w3.get_id(), True))["booking"]["status"] == "booked"
    ok(call("offer_answer", w3.get_id(), True)); assert P["Sky Three"]["credits_left"] == 9, "two taps, one credit"
    assert c["booked"] == 1 and c["waiting"] == 1
    # passed on by everyone: the mat is free for anybody, nobody is asked over and over
    c, k, w2, w3 = full(31)
    as_user(s1); call("cancel_booking", k["id"])
    as_user(s2); ok(call("offer_answer", w2.get_id(), False))
    as_user(s3); ok(call("offer_answer", w3.get_id(), False))
    assert c["booked"] == 0 and w2["offer_until"] is None and w3["offer_until"] is None
    as_user(s2); assert ok(call("offer_answer", w2.get_id(), True))["booking"]["status"] == "booked", "a free mat can still be taken"
    # late cancel: free once somebody takes the mat, with an offer in between
    as_user(A); ok(call("save_studio", "alder-yoga", dict(st, rule={"late_fee": 10, "noshow_fee": 0}, cancel_hours=12)))
    c, k, w2, w3 = full(6)
    left = P["Sol One"]["credits_left"]
    as_user(s1); assert ok(call("cancel_booking", k["id"]))["result"] == "late"
    late = T.bookings.get_by_id(k["id"])
    assert late["fee_state"] == "owed" and P["Sol One"]["credits_left"] == left and w2["offer_late"] == late
    as_user(s2); ok(call("offer_answer", w2.get_id(), False)); assert w3["offer_late"] == late
    as_user(s3); ok(call("offer_answer", w3.get_id(), True))
    assert late["status"] == "cancelled" and not late["fee_state"] and P["Sol One"]["credits_left"] == left + 1, "refilled = free, fee and all"
    # the student's own cut-off: never offered after it, and the offer never outlasts it
    c, k, w2, w3 = full(4.2)
    w2["wl_hours"], w3["wl_hours"] = 12, 4
    as_user(s1); call("cancel_booking", k["id"])
    assert w2["offer_until"] is None and w3["offer_until"] <= c["start"] - dt.timedelta(hours=4)
    # "just move me in" still does, and wins no turn it doesn't have
    c, k, w2, w3 = full(40)
    as_user(s2); ok(call("waitlist_ask", w2.get_id(), False))
    as_user(s1); call("cancel_booking", k["id"]); assert w2["status"] == "booked"

    # ------------------------------------------------------------------ substitute finder
    c = klass(hours=50, cap=5)
    klass(hours=50.5, teacher=staff["Tom Teacher"])  # Tom teaches then
    as_user(stranger); bad(call("request_sub", c.get_id(), "x"))
    as_user(tea); r = ok(call("request_sub", c.get_id(), "Fever"))
    assert r["asked"] == ["Olive Owner"], ("Tia doesn't teach Yin, Tom is busy", r)
    x = [y for y in T.subs.search(klass=c)][0]
    bad(call("request_sub", c.get_id()))
    as_user(tom); assert "at that time" in bad(call("cover_sub", x.get_id()))["error"]
    as_user(tia); assert not call("teach_home")["open_subs"]
    bad(call("cover_sub", x.get_id()))
    as_user(B); bad(call("cover_sub", x.get_id()))
    c2 = klass(hours=60, cap=5)
    as_user(A); r = ok(call("request_sub", c2.get_id(), "She phoned in sick")); assert "Tom Teacher" in r["asked"]
    x2 = T.subs.search(klass=c2)[0]
    as_user(tom); assert len(call("teach_home")["open_subs"]) == 1
    ok(call("decline_sub", x2.get_id())); assert not call("teach_home")["open_subs"]
    ok(call("cover_sub", x2.get_id())); assert c2["teacher"]["name"] == "Tom Teacher" and c2["orig_teacher"]["name"] == "Tea Teacher"
    as_user(A); bad(call("cover_sub", x2.get_id()), "the first yes won")
    c2["start"] = now - dt.timedelta(hours=3)

    # ------------------------------------------------------------------ teacher pay run
    for u in (s1, s2, s3):
        T.bookings.add_row(klass=c2, user=u, studio=a, pass_used=None, start=c2["start"], status="checked_in", created=now, updated=now, is_demo=False)
    want = 4000 + 2 * 255 + 1263  # base + 2 heads above 1 + 75 minutes at 10.10 (12.625 -> 12.63)
    assert M["Manage"].pay_cents(staff["Tom Teacher"], 3, 75) == want
    d1, d2 = (now - dt.timedelta(days=2)).date().isoformat(), (now + dt.timedelta(days=1)).date().isoformat()
    as_user(tom); assert denied("pay_preview", "alder-yoga", d1, d2) and denied("pay_csv", "alder-yoga", d1, d2) and denied("pay_close", "alder-yoga", d1, d2)
    as_user(A)
    bad(call("pay_preview", "alder-yoga", d2, d1)); bad(call("pay_preview", "alder-yoga", "x", d1))
    pv = ok(call("pay_preview", "alder-yoga", d1, d2))
    toms = [x for x in pv["people"] if x["name"] == "Tom Teacher"][0]
    assert toms["cents"] == want and toms["classes"] == 1, "the class and its pay followed the sub"
    assert C.cents(pv["total"]) == sum(x["cents"] for x in pv["people"])
    csv_ = ok(call("pay_csv", "alder-yoga", d1, d2))["csv"]
    assert "%d.%02d" % divmod(want, 100) in csv_ and "Tea Teacher" in csv_
    run_ = ok(call("pay_close", "alder-yoga", d1, d2))["run"]
    staff["Tom Teacher"]["pay_base"] = 999
    bad(call("pay_close", "alder-yoga", d1, d2), "nothing is paid twice")
    assert ok(call("pay_preview", "alder-yoga", d1, d2))["already"] == pv["classes"]
    assert ok(call("pay_csv", "alder-yoga", d1, d2, run_["id"]))["csv"] == csv_, "a closed run never changes"
    as_user(tom)
    mine = call("my_pay_runs"); assert len(mine) == 1 and C.cents(mine[0]["total"]) == want
    raw = json.dumps([mine, call("teach_home")]); assert "Tea Teacher" not in json.dumps(mine).replace('"sub_for": "Tea Teacher"', "") and "Olive" not in raw
    assert str(pv["total"]) not in json.dumps(mine), "not the studio's total either"
    as_user(stranger); assert call("my_pay_runs") == [] and denied("pay_reopen", run_["id"])
    as_user(A); ok(call("pay_reopen", run_["id"])); assert ok(call("pay_preview", "alder-yoga", d1, d2))["classes"] == pv["classes"]
    staff["Tom Teacher"]["pay_base"] = 40

    # ------------------------------------------------------------------ online class links
    base = {"title": "Online Yin", "style": "Yin", "level": "all", "teacher_id": staff["Tea Teacher"].get_id(), "room_id": room.get_id(), "minutes": 60, "capacity": 5,
            "start": (now + dt.timedelta(hours=3)).isoformat()}
    LINK = "https://video.example.com/j/1234?pwd=abc"
    for x in ("http://video.example.com/x", "javascript:alert(1)", "https://bad link", "https://user:pw@evil.com/x"):
        bad(call("save_class", "alder-yoga", dict(base, online_link=x)), x)
    ok(call("save_class", "alder-yoga", dict(base, online_link=LINK, online="only", tags=["Prenatal-safe", "Seated options"])))
    o = T.classes.get(title="Online Yin")
    assert o["tags"] == ["Prenatal options", "Seated options"]
    unpaid = wallet(s2, a, paid=False, name="Drop-in", credits_total=1, credits_left=1, expires=now + dt.timedelta(days=2))
    as_user(s1); bk = ok(call("book_class", o.get_id()))["booking"]
    as_user(s2); ok(call("book_class", o.get_id(), unpaid.get_id()))
    for u in (None, stranger, s1, s2, s3, B):  # nobody's raw answers hold the link
        as_user(u)
        seen = [call("discover", None, 7), call("get_studio", "alder-yoga"), call("get_class", o.get_id()), call("open_room")]
        if u is not None:
            seen += [call("my_practice"), call("inbox"), call("online_link", o.get_id()), call("usual_preview", o.get_id())]
            seen.append(M["Weekly"].feed(u, 60, "https://x"))
        assert "video.example.com" not in json.dumps(seen), u and u["email"]
    assert "video.example.com" not in repr(M["PublicPages"].studio_page("alder-yoga").body if hasattr(M["PublicPages"].studio_page("alder-yoga"), "body") else "")
    as_user(None); assert denied("online_link", o.get_id()) and call("get_class", o.get_id())["class"]["online"] == "only"
    as_user(s1); assert call("online_link", o.get_id())["state"] == "early"
    as_user(tea); assert call("online_link", o.get_id())["url"] == LINK
    o["start"] = C.now() + dt.timedelta(minutes=59)
    as_user(s1); assert call("online_link", o.get_id()) == {"state": "ready", "url": LINK}
    as_user(s2); assert call("online_link", o.get_id()) == {"state": "unpaid"}
    as_user(s3); assert call("online_link", o.get_id()) == {"state": "none"}
    T.bookings.get_by_id(bk["id"])["status"] = "late"; as_user(s1); assert call("online_link", o.get_id()) == {"state": "none"}
    T.bookings.get_by_id(bk["id"])["status"] = "booked"; o["start"] = C.now() - dt.timedelta(hours=2); assert call("online_link", o.get_id()) == {"state": "closed"}

    # ------------------------------------------------------------------ win-back list
    faded, fr, noinv = person("faded@example.com", "Fay Faded"), person("fr@example.com", "Flo French"), person("noinv@example.com", "Ned Private")
    for u, tag in ((faded, []), (fr, ["En français"]), (noinv, [])):
        for w in range(5):
            k_ = klass(hours=-24 * (30 + 7 * w), title="Morning Yin"); k_["tags"] = tag
            T.bookings.add_row(klass=k_, user=u, studio=a, pass_used=None, start=k_["start"], status="checked_in", created=now, updated=now, is_demo=False)
    once = person("once@example.com", "Oz Once")
    T.bookings.add_row(klass=k_, user=once, studio=a, pass_used=None, start=k_["start"], status="checked_in", created=now, updated=now, is_demo=False)
    as_user(noinv); call("invites_allowed", False)
    as_user(stranger); assert denied("win_back", "alder-yoga")
    as_user(B); assert denied("win_back", "alder-yoga")
    as_user(A); n0 = len(T.notices.search())
    wb = call("win_back", "alder-yoga")
    assert {p["name"]: p["lang"] for p in wb["people"]} == {"Fay Faded": "en", "Flo French": "fr"} and wb["hidden"] == 1, wb
    assert len(T.notices.search()) == n0, "nobody is written to"
    bad(call("nudge", "alder-yoga", noinv.get_id(), "Come back please"), "they asked not to be invited")

    # ------------------------------------------------------------------ import
    def media(text, name="clients.csv", enc="utf-8"):
        return anvil.BlobMedia("text/csv", text.encode(enc) if isinstance(text, str) else text, name=name)
    CL = ("Client;Email;Mobile Phone;Pricing Option;Remaining;Expiration Date\n"
          "\"Tremblay, Zoé\";ZOE@Example.com;514 555 0101;Carte 10 cours;6,0;03/04/%d\n"
          "Marc Roy;marc@example.com;;Monthly unlimited;Illimité;28/02/%d\n"
          "Marc Roy;marc@example.com;;Monthly unlimited;Illimité;28/02/%d\n"
          "Ann Lee;ann@@example;;Pack;abc;01/05/%d\n"
          ";;;;;\n"
          ";;555;;;\n"
          "Old Pass;old@example.com;;Pack;3;01/02/2020\n") % ((now.year + 1,) * 4)
    as_user(stranger); assert denied("import_check", "alder-yoga", "clients", media(CL), True) and denied("import_state", "alder-yoga")
    as_user(A)
    bad(call("import_check", "alder-yoga", "clients", media(CL), False), "consent first")
    bad(call("import_check", "alder-yoga", "clients", media(b"PK\x03\x04zzz"), True)); bad(call("import_check", "alder-yoga", "clients", media("x" * 1100000), True)); bad(call("import_check", "alder-yoga", "clients", media("a,b\n" * 2300), True))
    ck = ok(call("import_check", "alder-yoga", "clients", media(CL, enc="cp1252"), True))["check"]
    assert ck["dayfirst"] is True and not ck["unsure"] and ck["good"] == 4, ck
    z = ck["rows"][0]
    assert z["name"] == "Zoé Tremblay" and z["email"] == "zoe@example.com" and z["left"] == 6 and z["expires"][:7] == "%d-04" % (now.year + 1), z
    assert ck["rows"][1]["unlimited"] and ck["rows"][2]["email"] == "" and ck["rows"][2]["pass"] == "" and ck["rows"][3]["pass"] == ""
    assert not T.import_people.search(), "nothing is live before yes"
    users0, notices0 = len(T.users.search()), len(T.notices.search())
    ok(call("import_go", ck["id"])); bad(call("import_go", ck["id"]), "once")
    assert len(T.import_people.search(studio=a)) == 4 and len(T.users.search()) == users0 and len(T.notices.search()) == notices0, "no account, no message"
    assert T.imports.get_by_id(ck["id"])["file"] is None, "the file is deleted"
    again = ok(call("import_check", "alder-yoga", "clients", media(CL, enc="cp1252"), True))["check"]
    assert again["good"] == 0, again["rows"]
    bad(call("import_go", again["id"])); ok(call("import_undo", again["id"]))
    am = ok(call("import_check", "alder-yoga", "clients", media("Name,Email,Pass,Classes left,Expires\nPat,pat@example.com,Pack,4,03/04/%d\n" % (now.year + 1)), True))["check"]
    assert am["unsure"] and am["rows"][0]["expires"][5:7] in ("04",), am
    us = ok(call("import_change", am["id"], None, False))["check"]; assert us["rows"][0]["expires"][5:7] == "03"
    ok(call("import_undo", am["id"]))
    # claiming: only a proven address, once
    zoe = person("zoe@example.com", "Zoé"); zoe["password_hash"] = "x"
    as_user(zoe); assert call("my_practice")["brought"] == [], "an unproven address sees nothing"
    pid = T.import_people.get(email="zoe@example.com").get_id()
    bad(call("brought_claim", pid)); zoe["confirmed_email"] = True
    assert [x["left"] for x in call("my_practice")["brought"]] == ["6 left"]
    as_user(stranger); bad(call("brought_claim", pid)); assert denied("brought_desk", pid, "use")
    as_user(zoe); assert ok(call("brought_claim", pid))["pass_"]["credits_left"] == 6; bad(call("brought_claim", pid))
    ok(call("sign_waiver", "alder-yoga", "Zoe T")); cc = klass(hours=70, cap=5); ok(call("book_class", cc.get_id()))
    as_user(A)
    mid = T.import_people.get(email="marc@example.com").get_id()
    assert ok(call("brought_desk", mid, "use"))["left"] == "Unlimited"; bad(call("brought_desk", mid, "give", "nobody@example.com"))
    assert call("brought_people", "alder-yoga")["total"] == 3
    und = ok(call("import_undo", ck["id"])); assert und["kept"] == 1, "a pass with a booking stays"
    assert len(T.import_people.search(studio=a)) == 1
    d = (now + dt.timedelta(days=9)).date()
    SC = "Class Schedule\nDate,Start Time,End Time,Class,Instructor,Room,Capacity\n%s,6:30 PM,7:45 PM,Gentle Yin,Tea,Main,50\n%s,18h30,,Gentle Yin,Tea,Main,5\n%s,9:00,10:00,Flow,Ghost,Main,4\n%s,,,Flow,Tea,Main,4\n" % (d, d, d, d)
    sc = ok(call("import_check", "alder-yoga", "schedule", media(SC), True))["check"]
    assert sc["good"] == 2 and sc["skipped"] == 2 and sc["rows"][0]["minutes"] == 75 and sc["rows"][0]["teacher_name"] == "Tea Teacher", sc
    assert not T.classes.search(title="Gentle Yin"); ok(call("import_go", sc["id"]))
    g = T.classes.get(title="Gentle Yin"); assert C.aware(g["start"]).astimezone(M["Weekly"].studio_tz(a)[0]).hour == 18 and g["capacity"] == 9
    ok(call("import_undo", sc["id"])); assert not T.classes.search(title="Gentle Yin")

    # ------------------------------------------------------------------ neighbour pass
    sh = M["Neighbours"].shares
    for price, n, keep in ((10000, 6, 10), (9999, 7, 0), (12345, 11, 33), (500, 50, 50)):
        kept, parts = sh(price, n, keep); assert kept + sum(parts) == price and max(parts) - min(parts) <= 1 and len(parts) == n
    as_user(tea); assert denied("neighbour_create", "alder-yoga", {})
    as_user(A)
    gid = ok(call("neighbour_create", "alder-yoga", {"name": "Villeray pass", "price": 100, "credits": 3, "days": 60, "keep": 10, "studios": ["birch-yoga"]}))["id"]
    as_user(s1); assert not [p for p in call("get_studio", "alder-yoga")["products"] if p["kind"] == "neighbour"], "nothing for sale until both agreed"
    bad(call("buy_product", "nb:" + gid, "alder-yoga"))
    as_user(A); bad(call("neighbour_answer", gid, "birch-yoga", "yes")) if not denied("neighbour_answer", gid, "birch-yoga", "yes") else None
    as_user(B); assert call("neighbour_state", "birch-yoga")["groups"][0]["mine"] == "invited"; ok(call("neighbour_answer", gid, "birch-yoga", "yes"))
    as_user(s1); np = ok(call("buy_product", "nb:" + gid, "alder-yoga"))["pass_"]; assert np["neighbours"] == ["Alder Yoga", "Birch Yoga"] and not np["paid"]
    c1, c3 = klass(b, "Birch Flow", 20, 5), klass(b, "Birch Flow", 44, 5)
    bk1 = ok(call("book_class", c1.get_id()))["booking"]; ok(call("book_class", c3.get_id())); prow = T.passes.get_by_id(np["id"]); assert prow["credits_left"] == 1
    as_user(B); bad(call("neighbour_answer", gid, "birch-yoga", "no")); ok(call("neighbour_answer", gid, "birch-yoga", "leave"))
    as_user(s1); assert call("book_class", klass(b, "Birch Late", 46, 5).get_id()).get("need") == "pass", "a studio that left takes no new bookings"
    assert T.bookings.get_by_id(bk1["id"])["status"] == "booked", "what was booked stands"
    bad(call("buy_product", "nb:" + gid, "alder-yoga"), "one studio alone is no neighbour pass")
    as_user(B); ok(call("neighbour_answer", gid, "birch-yoga", "yes"))
    for x, at in ((c1, now - dt.timedelta(days=33)), (c3, now - dt.timedelta(days=32))):
        x["start"] = at
        for y in T.bookings.search(klass=x):
            y["start"] = at
    N, tz = M["Neighbours"], M["Weekly"].studio_tz(a)[0]
    rows = N.ledger(T.neighbours.get_by_id(gid), c1["start"].astimezone(tz).strftime("%Y-%m")) + ([] if c1["start"].astimezone(tz).month == c3["start"].astimezone(tz).month else N.ledger(T.neighbours.get_by_id(gid), c3["start"].astimezone(tz).strftime("%Y-%m")))
    assert [r["cents"] for r in rows] == [3000, 3000] and not any(r["paid"] for r in rows)
    mon = c3["start"].astimezone(tz).strftime("%Y-%m")
    as_user(B); gs = call("neighbour_state", "birch-yoga", mon)["groups"][0]; assert gs["owed"] == [] and gs["waiting"] >= 30 and "Sol One" not in json.dumps(gs), "unpaid moves nothing; no names"
    assert denied("mark_paid", np["id"]), "only the studio that sold it"
    as_user(A); ok(call("mark_paid", np["id"], "cash"))
    gs = call("neighbour_state", "alder-yoga", mon)["groups"][0]; assert gs["owed"][0]["from"] == "alder-yoga" and gs["owed"][0]["amount"] in (30, 60), gs["owed"]
    bad(call("neighbour_settled", gid, "alder-yoga", mon, "birch-yoga"), "the one who pays can't tick it")
    as_user(B); ok(call("neighbour_settled", gid, "birch-yoga", mon, "alder-yoga")); assert call("neighbour_state", "birch-yoga", mon)["groups"][0]["owed"][0]["settled"]

    # ------------------------------------------------------------------ card payments (against the stand-in; no real payment)
    prod = {p["kind"]: p for p in T.products.search(studio=a)}
    assert call("get_studio", "alder-yoga")["cards"]["on"] is False
    as_user(s1); bad(call("card_checkout", prod["pack"].get_id()), "off without the App Secret")
    F = fake_stripe.Fake()

    def reply(url, method, data):
        try:
            return F.handle(method, url, anvil.http.CALLS[-1]["headers"], data)
        except fake_stripe.Refuse as e:
            return anvil.http.HttpError(e.status, e.body)
    anvil.http.REPLIES["https://api.stripe.com/"] = reply
    anvil.secrets.SECRETS["stripe_connect_key"] = "sk_test_connect"
    assert M["Lifetime"].gate_on() is False, "the card key doesn't switch on the Studio pack's price"
    as_user(tea); assert denied("cards_connect", "alder-yoga", "CA") and denied("cards_state", "alder-yoga")
    as_user(A)
    u1, u2 = ok(call("cards_connect", "alder-yoga", "CA"))["url"], ok(call("cards_connect", "alder-yoga", "CA"))["url"]
    assert u1 != u2 and len(F.accounts) == 1, "a fresh link each time, one account"
    acct = a["pay_account"]
    assert call("cards_state", "alder-yoga", True)["status"] == "waiting"
    as_user(s1); bad(call("card_checkout", prod["pack"].get_id()), "not before Stripe says active")
    F.finish_onboarding(acct)
    as_user(A); cs = call("cards_state", "alder-yoga", True); assert cs["status"] == "active" and "sk_" not in json.dumps(cs)
    as_user(B); ok(call("cards_connect", "birch-yoga", "CA")); F.finish_onboarding(b["pay_account"]); call("cards_state", "birch-yoga", True)

    def buy(u, *args):
        as_user(u); return ok(call("card_checkout", *args))["url"].rsplit("/", 1)[1]
    n = lambda u: len(T.passes.search(user=u, studio=a))
    before = n(s1); sid = buy(s1, prod["pack"].get_id()); assert buy(s1, prod["pack"].get_id()) == sid, "a double click lands on the same page"
    form = F.sessions[sid]["_form"]; assert form["line_items[0][price_data][unit_amount]"] == "21000" and form["line_items[0][price_data][currency]"] == "cad" and F.sessions[sid]["_acct"] == acct
    assert form["saved_payment_method_options[payment_method_save]"] == "enabled" and "{CHECKOUT_SESSION_ID}" in form["success_url"]
    bad(call("card_confirm", sid), "not paid yet"); assert n(s1) == before
    prod["pack"]["price"] = 1  # a new price never changes a page already open
    F.pay(sid)
    as_user(s2); bad(call("card_confirm", sid), "someone else's payment"); assert n(s2) == len(T.passes.search(user=s2, studio=a))
    F.down = True; as_user(s1); bad(call("card_confirm", sid)); F.down = False
    for _ in range(3):
        assert ok(call("card_confirm", sid))["pass_"]["price"] == 210
    assert n(s1) == before + 1, "exactly one pass"
    prod["pack"]["price"] = 210
    for x in ("", "cs_test_nope", "cs_test_x' OR 1", None, 5):
        bad(call("card_confirm", x))
    # the tab was closed: opening My practice finds it; an unpaid or wrong amount never gives a pass
    sid = buy(s2, prod["dropin"].get_id()); F.pay(sid); T.card_payments.get(session=sid)["updated"] = now - dt.timedelta(minutes=5); k0 = n(s2); call("my_practice"); assert n(s2) == k0 + 1; ok(call("card_confirm", sid)); assert n(s2) == k0 + 1
    sid = buy(s2, prod["dropin"].get_id()); F.pay(sid, unpaid=True); bad(call("card_confirm", sid)); assert n(s2) == k0 + 1
    sid = buy(s3, prod["dropin"].get_id()); k0 = n(s3); F.pay(sid, amount=100); bad(call("card_confirm", sid)); assert n(s3) == k0 and T.card_payments.get(session=sid)["status"] == "check"

    # webhook: signature, live/test, another studio's account
    anvil.secrets.SECRETS["stripe_connect_webhook_secret"] = "whsec_x"

    def hook(kind, obj, account=None, live=False, secret="whsec_x", at=None):
        raw = json.dumps({"id": "evt_1", "type": kind, "account": account or acct, "livemode": live, "data": {"object": obj}}).encode()
        t = str(int(at or time.time())); sig = hmac.new(secret.encode(), t.encode() + b"." + raw, hashlib.sha256).hexdigest()
        anvil.server.request.body, anvil.server.request.headers = raw, {"Stripe-Signature": "t=%s,v1=%s" % (t, sig)}
        r = Cards.connect_webhook(); return r.status, json.loads(r.body)
    as_user(None)
    sid = buy(s3, prod["pack"].get_id()); F.pay(sid); as_user(None)
    assert hook("checkout.session.completed", {"id": sid}, secret="wrong")[0] == 400 and hook("checkout.session.completed", {"id": sid}, at=time.time() - 9999)[0] == 400
    assert hook("checkout.session.completed", {"id": sid}, live=True)[1]["result"] == "not for this key" and hook("checkout.session.completed", {"id": sid}, account=b["pay_account"])[1]["result"] == "unknown"
    assert n(s3) == k0; F.down = True; assert hook("checkout.session.completed", {"id": sid})[0] == 503; F.down = False
    for _ in range(3):
        assert hook("checkout.session.completed", {"id": sid}) == (200, {"received": True, "result": "paid"})
    as_user(s3); ok(call("card_confirm", sid)); assert n(s3) == k0 + 1
    pay = T.card_payments.get(session=sid); pp = pay["pass_row"]
    # refunds: part of it leaves the pass, all of it closes the pass
    F.refund(pay["intent"], 500); hook("charge.refunded", {"payment_intent": pay["intent"]}); assert pay["status"] == "paid" and "$5" in pay["note"] and Mo.pass_state(pp) == "active"
    F.refund(pay["intent"]); assert hook("charge.refunded", {"payment_intent": pay["intent"]})[1]["result"] == "refunded"
    assert Mo.pass_state(pp) == "refunded" and not Mo.paid_up(pp) and not Mo.covers(pp, klass(hours=80)); as_user(A); bad(call("mark_paid", pp.get_id()))
    # the desk pass, paid by card later; and the desk marking it paid while the page is open
    as_user(s2); dp = ok(call("buy_product", prod["dropin"].get_id()))["pass_"]; as_user(s3); bad(call("card_checkout", None, None, dp["id"]), "not your pass")
    sid = buy(s2, None, None, dp["id"]); k0 = n(s2); F.pay(sid); ok(call("card_confirm", sid)); assert n(s2) == k0 and T.passes.get_by_id(dp["id"])["paid"]; bad(call("card_checkout", None, None, dp["id"]))
    dp = ok(call("buy_product", prod["dropin"].get_id()))["pass_"]; sid = buy(s2, None, None, dp["id"]); as_user(A); ok(call("mark_paid", dp["id"], "cash")); assert F.sessions[sid]["status"] == "expired"
    # a membership that renews
    as_user(A); m = [x for x in call("manage_products", "alder-yoga")["products"] if x["kind"] == "unlimited"][0]; ok(call("save_product", "alder-yoga", dict(m, renews=True)))
    sid = buy(s1, m["id"]); assert F.sessions[sid]["mode"] == "subscription" and F.sessions[sid]["_form"]["line_items[0][price_data][recurring][interval]"] == "month"
    F.pay(sid); mp = ok(call("card_confirm", sid))["pass_"]; mrow = T.passes.get_by_id(mp["id"]); sub = T.card_payments.get(session=sid)["subscription"]
    assert mp["renews"] and mrow["credits_left"] is None; bad(call("pause_pass", mp["id"], 1)); e0 = mrow["expires"]
    F.subs[sub]["status"] = "past_due"; hook("invoice.payment_failed", {"id": "in_x", "parent": {"subscription_details": {"subscription": sub}}}); assert mrow["card_state"] == "past_due" and mrow["expires"] == e0, "no money, no extra month"
    F.subs[sub]["status"] = "active"; T.card_payments.get(session=sid)["created"] = now - dt.timedelta(days=30); F.renew(sub, 14900)
    for _ in range(3):
        hook("invoice.paid", {"id": "in_x", "parent": {"subscription_details": {"subscription": sub}}})
    assert mrow["card_state"] == "active" and mrow["expires"] > e0 + dt.timedelta(days=29) and len(T.card_payments.search(kind="renewal")) == 1, "one renewal, counted once"
    as_user(s2); bad(call("membership_renewal", mp["id"], False)); bad(call("card_portal", mp["id"]))
    as_user(s1); assert ok(call("card_portal", mp["id"]))["url"].startswith("https://"); assert ok(call("membership_renewal", mp["id"], False))["pass_"]["card_state"] == "ending"; assert ok(call("membership_renewal", mp["id"], True))["pass_"]["card_state"] == "active"
    ms = T.card_payments.get(session=sid); last = F.invoices[F.subs[sub]["latest_invoice"]]["_pi"]; F.refund(last); hook("charge.refunded", {"payment_intent": last}); assert "still renews" in ms["note"] and ms["status"] == "paid"
    F.subs[sub]["status"] = "canceled"; hook("customer.subscription.deleted", {"id": sub}); assert mrow["card_state"] == "ended"; as_user(A); ok(call("card_check", ms.get_id())); assert Mo.pass_state(mrow) == "refunded"
    # no webhook at all: opening the app renews it
    sid = buy(s3, m["id"]); F.pay(sid); mp = ok(call("card_confirm", sid))["pass_"]; mrow = T.passes.get_by_id(mp["id"]); r_ = T.card_payments.get(session=sid); r_.update(created=now - dt.timedelta(days=30), updated=now - dt.timedelta(hours=2)); mrow["expires"] = now + dt.timedelta(hours=1)
    F.renew(r_["subscription"], 14900); call("my_practice"); assert mrow["expires"] > now + dt.timedelta(days=25)
    # raw answers: a stranger and another studio learn nothing about payments
    as_user(B); assert denied("cards_state", "alder-yoga") and denied("card_check", r_.get_id())
    as_user(stranger); raw = json.dumps([call("get_studio", "alder-yoga"), call("get_class", klass(hours=90).get_id())]); assert "acct_" not in raw and "cus_" not in raw and "sk_test" not in raw
    hook("account.application.deauthorized", {"id": "ca_x"}); as_user(s1); assert call("get_studio", "alder-yoga")["cards"]["on"] is False; bad(call("card_checkout", prod["pack"].get_id()))
    del anvil.secrets.SECRETS["stripe_connect_key"], anvil.secrets.SECRETS["stripe_connect_webhook_secret"], anvil.http.REPLIES["https://api.stripe.com/"]
    # a row handed into a transaction must be read again there (C.atomic): on Anvil a row keeps the values it was read with
    import pathlib
    for f in (pathlib.Path(__file__).resolve().parents[2] / "server_code").glob("*.py"):
        assert "@tables.in_transaction" not in f.read_text(encoding="utf-8"), "%s: use @C.atomic, not @tables.in_transaction" % f.name
    print("ROUND 2 OK (cards tested against a stand-in for Stripe, no real payment)")
