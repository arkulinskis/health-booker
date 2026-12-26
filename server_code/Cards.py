"""Card payments: students pay a studio by card, and the money goes straight to that studio's own Stripe account.

How the money moves (Stripe Connect, direct charges, as Stripe's documentation described it in December 2026):
  - every studio connects its OWN Stripe account (Accounts v2, full Stripe Dashboard). The studio is the seller: it pays
    Stripe's fees, receives the payouts and answers refunds and disputes. ArviBook takes no fee and never holds money.
  - paying happens on Stripe's own page (Checkout). Card numbers never touch this app; a card is only ever saved at
    Stripe, on the studio's account, if the student ticks the box there.

Off until the App Secret `stripe_connect_key` exists (it is NOT the key of the Studio pack). Without it, or while a studio
hasn't connected, everything works as before: the pass says "pay at the studio" and the desk marks it paid.

One payment = one row in card_payments, written BEFORE the buyer leaves for Stripe, with the price and what it buys frozen.
_grant() is the only place that hands out a pass. It asks Stripe for the session every time (nothing the browser says is
believed), checks the account, the reference, the amount and the currency, and flips the row from open to paid inside a
transaction. So a reload, a closed tab, two phones and the webhook together still give exactly one pass.

Webhook (needed for refunds to show by themselves; renewals also work without it, when the student opens the app):
  <app address>/_/api/connect/stripe, "Events from: Connected accounts", signing secret in `stripe_connect_webhook_secret`:
  checkout.session.completed, checkout.session.async_payment_succeeded, checkout.session.async_payment_failed,
  checkout.session.expired, invoice.paid, invoice.payment_failed, customer.subscription.updated,
  customer.subscription.deleted, charge.refunded, charge.dispute.created, account.updated, account.application.deauthorized
"""
import datetime as dt
import json
import re
import secrets
import urllib.parse

import anvil.server
import anvil.tables as tables
from anvil.tables import app_tables

from . import common as C
from . import Lifetime
from . import Model as Mo

API = "https://api.stripe.com/"
VERSION = "2026-12-16.endive"
COUNTRIES = {"CA": ("Canada", "cad"), "US": ("United States", "usd"), "LV": ("Latvia", "eur"), "EE": ("Estonia", "eur"), "LT": ("Lithuania", "eur"),
             "FR": ("France", "eur"), "BE": ("Belgium", "eur"), "DE": ("Germany", "eur"), "ES": ("Spain", "eur"), "IE": ("Ireland", "eur"),
             "IT": ("Italy", "eur"), "NL": ("Netherlands", "eur"), "PT": ("Portugal", "eur"), "GB": ("United Kingdom", "gbp")}
MIN_CENTS = 100
REUSE = dt.timedelta(hours=22)   # Stripe keeps a payment page open for 24 hours


class StripeError(Exception):
    pass


# ------------------------------------------------------------------------------------------------ talking to Stripe

def key():
    k = Lifetime._secret("stripe_connect_key")
    return k if re.match(r"^(sk|rk)_(live|test)_\w+", k) else ""


def live():
    return "_live_" in key()


def _call(method, path, fields=None, account=None, body=None, idem=None):
    """One request to Stripe -> dict. fields: form values (API v1); body: JSON (API v2). Raises StripeError."""
    import anvil.http
    h = {"Authorization": "Bearer " + key(), "Stripe-Version": VERSION}
    url, data = API + path, None
    if account:
        h["Stripe-Account"] = account
    if idem:
        h["Idempotency-Key"] = idem
    if body is not None:
        data = json.dumps(body)
        h["Content-Type"] = "application/json"
    elif fields:
        form = urllib.parse.urlencode([(k, v) for k, v in fields if v not in ("", None)])
        if method == "GET":
            url += "?" + form
        else:
            data = form
            h["Content-Type"] = "application/x-www-form-urlencoded"
    try:
        # not json=True: that would turn the form into a JSON string, which Stripe refuses
        r = anvil.http.request(url, method=method, data=data, headers=h, timeout=20)
    except Exception as e:
        content = getattr(e, "content", "")
        try:
            content = content.get_bytes().decode("utf-8") if hasattr(content, "get_bytes") else str(content)
            err = json.loads(content).get("error") or {}
            why = "%s %s" % (err.get("code") or err.get("type") or "", err.get("message") or "")
        except Exception:
            why = content or repr(e)
        raise StripeError(("%s %s -> %s %s" % (method, path.split("?")[0], getattr(e, "status", ""), why))[:400])
    if hasattr(r, "get_bytes"):
        r = json.loads(getattr(r, "get_bytes")().decode("utf-8"))
    if not isinstance(r, dict):
        raise StripeError("Stripe sent something unexpected for " + path)
    return r


def _origin():
    return (anvil.server.get_app_origin() or "").rstrip("/")


def _payments():
    return Mo.table("card_payments")


# ------------------------------------------------------------------------------------------------ a studio's account

def _mode():
    return "live" if live() else "test"


def _status(s):
    """"" (not connected with this key), "active" or "waiting" (Stripe still wants something)."""
    v = Mo.flag(s, "pay_status", "") or ""
    return v.split(":", 1)[1] if v.startswith(_mode() + ":") else ""


def ready(s):
    return bool(key()) and _payments() is not None and bool(Mo.flag(s, "pay_account", "")) and _status(s) == "active"


def offer(s):
    """What a buyer's page needs to know, nothing more."""
    on = ready(s)
    return {"on": on, "currency": (Mo.flag(s, "pay_currency", "") or "cad").upper() if on else "", "test": on and not live()}


def _refresh(s, force=False):
    """Ask Stripe whether this studio may take cards (at most every 10 minutes unless forced)."""
    acct, at = Mo.flag(s, "pay_account", ""), Mo.flag(s, "pay_checked")
    if not key() or not acct:
        return
    if not force and at is not None and C.now() - C.aware(at) < dt.timedelta(minutes=10):
        return
    a = _call("GET", "v2/core/accounts/" + acct, [("include[0]", "configuration.merchant"), ("include[1]", "defaults")])
    cap = (((a.get("configuration") or {}).get("merchant") or {}).get("capabilities") or {}).get("card_payments") or {}
    cur = (a.get("defaults") or {}).get("currency")
    s.update(pay_status="%s:%s" % (_mode(), "active" if cap.get("status") == "active" else "waiting"), pay_checked=C.now(),
             pay_currency=cur if cur in {c for _, c in COUNTRIES.values()} else s["pay_currency"])


def _owner(s, me):
    st = Mo.staff_row(s, me)
    return C.is_admin(me) or s["owner"] == me or bool(st and st["role"] == "owner")


def _studio(slug, me, owner=False):
    from .Manage import _studio_for
    s = _studio_for(slug, me)
    if owner and not _owner(s, me):
        raise anvil.server.PermissionDenied("Only the studio's owner can change how the studio is paid.")
    return s


def _pay_dict(r):
    return {"id": r.get_id(), "who": C.name_of(r["user"]), "name": r["name"] or "", "amount": C.dollars(r["cents"]), "currency": (r["currency"] or "").upper(),
            "status": r["status"], "kind": r["kind"], "note": r["note"] or "", "created": C.iso(r["created"])}


@anvil.server.callable(require_user=True)
def cards_state(slug, check=False):
    """Pricing > Card payments, for the studio's owner and desk."""
    me = C.require_user()
    s = _studio(slug, me)
    on = bool(key()) and _payments() is not None and Mo.has_col("studios", "pay_account")
    note = ""
    if on and Mo.flag(s, "pay_account", ""):
        try:
            _refresh(s, bool(check))
        except StripeError as e:
            print("Cards: %s" % e)
            note = "Stripe didn't answer just now, so this is how it was at the last check."
    rows = sorted(_payments().search(studio=s), key=lambda r: C.aware(r["created"]), reverse=True) if on else []
    rows = [r for r in rows if r["status"] != "open"]
    return {"on": on, "connected": bool(on and Mo.flag(s, "pay_account", "") and _status(s)), "status": _status(s) if on else "", "owner": _owner(s, me),
            "demo": bool(s["is_demo"]), "test": on and not live(), "note": note, "currency": (Mo.flag(s, "pay_currency", "") or "").upper(),
            "countries": [[k, v[0]] for k, v in COUNTRIES.items()], "payments": [_pay_dict(r) for r in rows[:50]],
            "webhook": bool(Lifetime._secret("stripe_connect_webhook_secret"))}


@anvil.server.callable(require_user=True)
def cards_connect(slug, country="CA"):
    """{url}: Stripe's own form, where the owner opens or finishes the studio's account. The link works once and is only
    ever given to the signed-in owner."""
    me = C.require_user()
    s = _studio(slug, me, owner=True)
    if s["is_demo"]:
        return C.fail("This is an example studio, so it can't take real cards.")
    if not key() or not Mo.has_col("studios", "pay_account") or _payments() is None:
        return C.fail("Card payments aren't switched on yet. For now, people pay at the studio.")
    if C.rate_limited("connect", 15, 3600):
        return C.fail("That's a lot of tries in an hour. Please try again later.")
    try:
        acct = s["pay_account"] if _status(s) else ""
        if not acct:
            country = country if country in COUNTRIES else "CA"
            a = _call("POST", "v2/core/accounts", idem="arvibook-studio-%s-%s-%s" % (_mode(), re.sub(r"\D+", "_", s.get_id()).strip("_"), country), body={
                "contact_email": me["email"], "display_name": s["name"], "dashboard": "full", "identity": {"country": country.lower()},
                "configuration": {"merchant": {"capabilities": {"card_payments": {"requested": True}}}},
                "defaults": {"currency": COUNTRIES[country][1], "responsibilities": {"fees_collector": "stripe", "losses_collector": "stripe"}},
                "include": ["configuration.merchant", "defaults"]})
            acct = C.text(a.get("id"), 60)
            if not re.fullmatch(r"acct_\w+", acct):
                raise StripeError("no account id came back")
            s.update(pay_account=acct, pay_currency=COUNTRIES[country][1], pay_status=_mode() + ":waiting", pay_checked=None)
        back = "%s/#manage/%s/cards" % (_origin(), s["slug"])
        r = _call("POST", "v2/core/account_links", body={"account": acct, "use_case": {"type": "account_onboarding", "account_onboarding": {
            "collection_options": {"fields": "eventually_due"}, "return_url": back + "-done", "refresh_url": back + "-again"}}})
    except StripeError as e:
        print("Cards connect: %s" % e)
        return C.fail("Stripe couldn't open the form just now. Please try again in a minute.")
    url = str(r.get("url") or "")
    return C.ok(url=url) if url.startswith("https://") else C.fail("Stripe couldn't open the form just now.")


@anvil.server.callable(require_user=True)
def cards_stop(slug):
    """Stop taking cards in ArviBook. The Stripe account stays the studio's; running memberships are cancelled there."""
    me = C.require_user()
    s = _studio(slug, me, owner=True)
    s.update(pay_status=None)
    return C.ok()


# ------------------------------------------------------------------------------------------------ paying

def _item_from_pass(p):
    return {"studio": p["studio"], "name": p["name"], "kind": p["kind"], "credits": p["credits_total"], "days": 0, "price": p["price"] or 0,
            "product": p["product"], "neighbour": Mo.flag(p, "neighbour"), "renews": False}


def can_pay(p):
    return not p["paid"] and bool(p["price"]) and Mo.pass_state(p) != "refunded" and ready(p["studio"])


def _interval(days):
    """How often a membership renews, in Stripe's words."""
    if 28 <= days <= 31:
        return "month", 1
    if 360 <= days <= 366:
        return "year", 1
    if days % 7 == 0:
        return "week", days // 7
    return "day", days


@tables.in_transaction
def _claim(me, s, item, p):
    """The row for this purchase: an open one from before (so a double click or a second phone lands on the same payment
    page), or a new one with today's price frozen."""
    name, kind = item["name"], "membership" if item["renews"] else "desk" if p is not None else "pass"
    cents = C.cents(item["price"])
    for r in _payments().search(user=me, studio=s, status="open"):
        if (r["name"], r["kind"], r["cents"], r["account"], r["pass_row"], r["currency"]) == (name, kind, cents, s["pay_account"], p, s["pay_currency"]) \
                and C.now() - C.aware(r["created"]) < REUSE:
            return r
    return _payments().add_row(
        user=me, studio=s, product=item["product"], neighbour=item["neighbour"], pass_row=p, ref="ab" + secrets.token_hex(12), account=s["pay_account"],
        session=None, intent=None, subscription=None, invoice=None, kind=kind, status="open", name=name, cents=cents, currency=s["pay_currency"] or "cad",
        terms={k: item[k] for k in ("kind", "credits", "days", "renews")}, live=live(), note="", created=C.now(), updated=C.now(), is_demo=False)


def _customer(me, s):
    """This person at this studio's Stripe account, so Stripe can offer their saved card there next time."""
    k = "cus:%s:%s" % (s["pay_account"], me.get_id())
    cid = C.get_setting(k)
    if not cid:
        fields = [("email", me["email"]), ("name", me["display_name"] or ""), ("metadata[arvibook]", "1")]
        cid = _call("POST", "v1/customers", fields, account=s["pay_account"],
                    idem="cus-%s-%s" % (s["pay_account"], re.sub(r"\D+", "_", me.get_id()).strip("_"))).get("id")
        if not re.fullmatch(r"cus_\w+", str(cid)):
            raise StripeError("no customer id came back")
        C.set_setting(k, cid)
    return cid


@anvil.server.callable(require_user=True)
def card_checkout(what, slug=None, pass_id=None):
    """{url}: Stripe's payment page for a pass, a membership, or a pass that was going to be paid at the desk."""
    me = C.require_user()
    p = None
    if pass_id:
        p = C.row_by_id(app_tables.passes, pass_id)
        if p is None or p["user"] != me:
            return C.fail("That pass isn't yours.")
        if p["paid"]:
            return C.fail("This pass is paid already.")
        item = _item_from_pass(p)
    else:
        from .Booking import for_sale
        item, err = for_sale(me, what, slug)
        if err:
            return C.fail(err)
    s = item["studio"]
    if not ready(s):
        return C.fail("%s doesn't take cards here yet. Choose \"pay at the studio\"." % s["name"])
    if C.cents(item["price"]) < MIN_CENTS:
        return C.fail("This is too small for a card payment. Choose \"pay at the studio\".")
    if C.rate_limited("card", 20, 3600):
        return C.fail("That's a lot of payment pages in an hour. Please try again later.")
    row = _claim(me, s, item, p)
    try:
        if row["session"]:
            old = _call("GET", "v1/checkout/sessions/" + row["session"], account=row["account"])
            if old.get("status") == "open" and str(old.get("url") or "").startswith("https://"):
                return C.ok(url=old["url"])
            if old.get("status") == "complete":
                state, note = _grant(row, old)
                return C.fail("You've paid for this already: it's in your wallet.") if state == "paid" else C.fail(note)
            row.update(status="expired", updated=C.now())
            row = _claim(me, s, item, p)
        url = _open_session(me, s, row, item)
    except StripeError as e:
        print("Cards checkout: %s" % e)
        return C.fail("We couldn't open the payment page. Nothing was charged. Try again in a minute, or pay at the studio.")
    return C.ok(url=url)


def _open_session(me, s, row, item):
    recurring = bool(row["terms"]["renews"])
    fields = [("mode", "subscription" if recurring else "payment"), ("customer", _customer(me, s)), ("client_reference_id", row["ref"]),
              ("success_url", _origin() + "/#paid/{CHECKOUT_SESSION_ID}"), ("cancel_url", "%s/#studio/%s" % (_origin(), s["slug"])),
              ("payment_method_types[0]", "card"), ("metadata[arvibook]", row["ref"]), ("line_items[0][quantity]", "1"),
              ("line_items[0][price_data][currency]", row["currency"]), ("line_items[0][price_data][unit_amount]", str(int(row["cents"]))),
              ("line_items[0][price_data][product_data][name]", "%s: %s" % (s["name"], row["name"]))]
    if recurring:
        unit, n = _interval(int(item["days"]))
        fields += [("line_items[0][price_data][recurring][interval]", unit), ("line_items[0][price_data][recurring][interval_count]", str(n)),
                   ("subscription_data[metadata][arvibook]", row["ref"])]
    else:
        fields += [("saved_payment_method_options[payment_method_save]", "enabled"), ("payment_intent_data[metadata][arvibook]", row["ref"])]
    r = _call("POST", "v1/checkout/sessions", fields, account=row["account"], idem=row["ref"])
    sid, url = C.text(r.get("id"), 200), str(r.get("url") or "")
    if not re.fullmatch(r"cs_\w+", sid) or not url.startswith("https://"):
        raise StripeError("no payment page came back")
    row.update(session=sid, updated=C.now())
    return url


# ------------------------------------------------------------------------------------------------ handing out the pass (once)

def _id(v):
    return C.text(v.get("id") if isinstance(v, dict) else v, 120)


def _grant(row, session):
    """(state, message) for a payment, from what STRIPE says. `session` must come from _call, never from a browser."""
    if row["status"] != "open":
        return row["status"], "This payment is already in your wallet." if row["status"] == "paid" else "This payment was %s." % row["status"]
    if _id(session) != row["session"] or session.get("client_reference_id") != row["ref"]:
        return "wrong", "That payment belongs to something else."
    if session.get("status") == "expired":
        row.update(status="expired", updated=C.now())
        return "expired", "That payment page expired. Nothing was charged."
    if session.get("status") != "complete" or session.get("payment_status") != "paid":
        return "open", "Stripe hasn't confirmed this payment yet. If you paid, your pass appears here as soon as it does."
    if session.get("amount_total") != int(row["cents"]) or str(session.get("currency")).lower() != row["currency"] or bool(session.get("livemode")) != bool(row["live"]):
        row.update(status="check", note="Stripe reports a different amount or currency. Compare it in the Stripe dashboard.", updated=C.now())
        C.notify(row["studio"]["owner"], row["studio"], "card", "A card payment needs a look",
                 "Stripe reports another amount than %s should cost. No pass was given. Compare it in your Stripe dashboard." % row["name"], "#manage/%s/cards" % row["studio"]["slug"])
        return "check", "The amount doesn't match, so the studio will look at it. Please talk to them."
    sub, until = _id(session.get("subscription") or ""), None
    if sub:
        until = _period_end(_call("GET", "v1/subscriptions/" + sub, account=row["account"]))
    _finish(row, _id(session.get("payment_intent") or ""), sub, until)
    return ("paid", "") if row["status"] == "paid" else (row["status"], "This payment was %s." % row["status"])


@tables.in_transaction
def _finish(row, intent, sub, until):
    """The one place a paid pass is made. Read again inside the transaction: whoever comes second finds it done."""
    if row["status"] != "open":
        return False
    from .Booking import make_pass
    p, t, note = row["pass_row"], row["terms"], ""
    if p is not None:  # it was going to be paid at the desk
        if p["paid"]:
            note = "The desk had marked this pass paid too. If it was paid twice, refund one."
        p.update(paid=True, pay_method="card online")
    else:
        item = {"studio": row["studio"], "product": row["product"], "name": row["name"], "kind": t["kind"], "credits": t["credits"], "days": int(t["days"]),
                "price": C.dollars(row["cents"]), "neighbour": row["neighbour"]}
        p = make_pass(row["user"], item, True, "card online", expires=until)
        if sub:
            p.update(renews=True, card_state="active")
    row.update(status="paid", pass_row=p, intent=intent or None, subscription=sub or None, note=note, updated=C.now())
    if note:
        C.notify(row["studio"]["owner"], row["studio"], "card", "A pass may have been paid twice", "%s: %s" % (row["name"], note), "#manage/%s/cards" % row["studio"]["slug"])
    return True


@anvil.server.callable(require_user=True)
def card_confirm(session_id):
    """The buyer is back from Stripe (or reloads the page, or opens it on another device)."""
    me = C.require_user()
    sid = C.text(session_id, 200)
    row = _payments().get(session=sid) if re.fullmatch(r"cs_\w+", sid) and _payments() is not None else None
    if row is None or row["user"] != me:
        return C.fail("That payment isn't in your account. Sign in with the account you paid from.")
    state, note = row["status"], ""
    if state == "open":
        try:
            state, note = _grant(row, _call("GET", "v1/checkout/sessions/" + sid, account=row["account"]))
        except StripeError as e:
            print("Cards confirm: %s" % e)
            return C.fail("Stripe didn't answer yet. Your payment is safe: open My practice in a minute.")
    if state != "paid" or row["pass_row"] is None:
        return dict(C.fail(note or "This payment was %s." % state), state=state)
    return C.ok(state="paid", pass_=Mo.pass_dict(row["pass_row"]), amount=C.dollars(row["cents"]), currency=row["currency"].upper(), test=not row["live"])


# ------------------------------------------------------------------------------------------------ memberships that renew

def _when(v):
    return dt.datetime.fromtimestamp(int(v), dt.timezone.utc) if isinstance(v, (int, float)) and v else None


def _period_end(sub):
    """The day this subscription is paid until (Stripe keeps it on the item; older versions on the subscription)."""
    items = ((sub.get("items") or {}).get("data") or [{}])
    return _when(items[0].get("current_period_end") or sub.get("current_period_end"))


def _sub_row(sub_id, account):
    t = _payments()
    rows = [r for r in t.search(subscription=sub_id, kind="membership") if r["account"] == account] if t is not None and sub_id else []
    return rows[0] if rows else None


def _sync(row):
    """Bring a membership in line with Stripe. It only gets longer when Stripe says the new period is paid (active)."""
    if row["pass_row"] is None or row["status"] != "paid":
        return "nothing"
    sub = _call("GET", "v1/subscriptions/" + row["subscription"], [("expand[0]", "latest_invoice")], account=row["account"])
    inv = sub.get("latest_invoice") if isinstance(sub.get("latest_invoice"), dict) else {}
    return _apply(row, str(sub.get("status")), _period_end(sub), bool(sub.get("cancel_at_period_end") or sub.get("cancel_at")), _id(inv),
                  int(inv.get("amount_paid") or 0) if inv.get("status") == "paid" else 0)


@tables.in_transaction
def _apply(row, status, until, ending, invoice, paid_cents):
    p, was = row["pass_row"], Mo.flag(row["pass_row"], "card_state", "")
    if was == "refunded":
        return "refunded"
    if status == "active":
        if until is not None and (p["expires"] is None or C.aware(p["expires"]) < until):
            first = C.now() - C.aware(row["created"]) < dt.timedelta(days=1)
            p["expires"] = until
            if invoice and paid_cents and not first and not len(_payments().search(invoice=invoice)):
                _payments().add_row(user=row["user"], studio=row["studio"], product=row["product"], neighbour=None, pass_row=p, ref=None, account=row["account"],
                                    session=None, intent=None, subscription=row["subscription"], invoice=invoice, kind="renewal", status="paid", name=row["name"],
                                    cents=paid_cents, currency=row["currency"], terms=None, live=row["live"], note="", created=C.now(), updated=C.now(), is_demo=False)
        new = "ending" if ending else "active"
    elif status in ("past_due", "unpaid", "incomplete"):
        new = "past_due"
    else:
        new = "ended"
    if new != was:
        p["card_state"] = new
        if new == "past_due":
            C.notify(row["user"], row["studio"], "card", "Your card didn't go through",
                     "%s couldn't be renewed. It works until the day it was paid for. Update your card in My practice, under Wallet." % row["name"], "#practice/wallet")
        elif new == "ended":
            C.notify(row["user"], row["studio"], "card", "%s has ended" % row["name"], "It won't renew or charge your card again.", "#practice/wallet")
    return new


def refresh_mine(me):
    """Opening My practice: finish a payment whose tab was closed, and check memberships whose paid time is running out.
    This is what makes it work even if a webhook never arrives. At most a few questions to Stripe, each at most hourly."""
    if not key() or _payments() is None:
        return
    now, asked = C.now(), 0
    for r in _payments().search(user=me):
        if asked >= 3:
            break
        if C.now() - C.aware(r["updated"]) < dt.timedelta(minutes=2 if r["status"] == "open" else 60) or bool(r["live"]) != live():
            continue
        due = r["status"] == "open" and r["session"]
        p = r["pass_row"]
        due_sub = r["status"] == "paid" and r["kind"] == "membership" and p is not None and Mo.flag(p, "card_state") not in ("ended", "refunded") \
            and p["expires"] is not None and C.aware(p["expires"]) < now + dt.timedelta(hours=12)
        if not due and not due_sub:
            continue
        asked += 1
        try:
            if due:
                _grant(r, _call("GET", "v1/checkout/sessions/" + r["session"], account=r["account"]))
            else:
                _sync(r)
            r["updated"] = now
        except StripeError as e:
            print("Cards refresh: %s" % e)
            return


def _my_membership(me, pass_id):
    p = C.row_by_id(app_tables.passes, pass_id)
    if p is None or p["user"] != me or _payments() is None:
        return None
    rows = [r for r in _payments().search(pass_row=p, kind="membership") if r["subscription"]]
    return rows[0] if rows else None


@anvil.server.callable(require_user=True)
def membership_renewal(pass_id, on):
    """Stop (or start again) the renewal of my own membership. Stopping keeps it until the day it is paid for."""
    me = C.require_user()
    row = _my_membership(me, pass_id)
    if row is None or not key():
        return C.fail("That isn't a membership that renews by card.")
    try:
        _call("POST", "v1/subscriptions/" + row["subscription"], [("cancel_at_period_end", "false" if on else "true")], account=row["account"])
        _sync(row)
    except StripeError as e:
        print("Cards renewal: %s" % e)
        return C.fail("Stripe didn't answer, so nothing changed. Please try again in a minute.")
    return C.ok(pass_=Mo.pass_dict(row["pass_row"]))


@anvil.server.callable(require_user=True)
def card_portal(pass_id):
    """{url}: Stripe's page where a member changes the card their membership renews with."""
    me = C.require_user()
    row = _my_membership(me, pass_id)
    if row is None or not key():
        return C.fail("That isn't a membership that renews by card.")
    acct, k = row["account"], "portal:" + row["account"]
    try:
        conf = C.get_setting(k)
        if not conf:
            conf = _call("POST", "v1/billing_portal/configurations", [("features[payment_method_update][enabled]", "true"),
                                                                      ("features[invoice_history][enabled]", "true")], account=acct, idem="portal-" + acct).get("id")
            C.set_setting(k, conf)
        r = _call("POST", "v1/billing_portal/sessions", [("customer", _customer(me, row["studio"]) if row["studio"]["pay_account"] == acct else C.get_setting("cus:%s:%s" % (acct, me.get_id()))),
                                                         ("configuration", conf), ("return_url", _origin() + "/#practice/wallet")], account=acct)
    except StripeError as e:
        print("Cards portal: %s" % e)
        return C.fail("Stripe couldn't open the card page just now. Please try again in a minute.")
    url = str(r.get("url") or "")
    return C.ok(url=url) if url.startswith("https://") else C.fail("Stripe couldn't open the card page just now.")


# ------------------------------------------------------------------------------------------------ refunds, disputes, webhook

@tables.in_transaction
def _refunded(row):
    if row["status"] == "refunded":
        return False
    row.update(status="refunded", updated=C.now())
    p = row["pass_row"]
    if p is not None and row["kind"] != "renewal":
        p.update(card_state="refunded", paid=False, pay_method="refunded")
        left = len([b for b in app_tables.bookings.search(pass_used=p) if b["status"] in ("booked", "waitlist") and C.aware(b["start"]) > C.now()])
        C.notify(row["user"], row["studio"], "card", "%s was refunded" % row["name"], "The money goes back to your card, and the pass is closed.", "#practice/wallet")
        C.notify(row["studio"]["owner"], row["studio"], "card", "Refund done: %s" % row["name"],
                 "The pass is closed." + (" %d upcoming booking%s made with it stay on the class list until you or the student cancel." % (left, "" if left == 1 else "s") if left else ""),
                 "#manage/%s/cards" % row["studio"]["slug"])
    return True


def _check_refund(row):
    """Ask Stripe whether the money went back. Whole refund = pass closed; part of it = a note for the studio."""
    if row["status"] not in ("paid", "disputed"):
        return row["status"]
    intent, still = row["intent"], False
    if row["kind"] == "membership":  # its money is on the subscription's invoices: look at the newest one
        sub = _call("GET", "v1/subscriptions/" + row["subscription"], account=row["account"])
        still = sub.get("status") in ("active", "past_due", "unpaid", "trialing")
        paid = _call("GET", "v1/invoice_payments", [("invoice", _id(sub.get("latest_invoice"))), ("status", "paid")], account=row["account"]).get("data") or []
        intent = _id((paid[0].get("payment") or {}).get("payment_intent") or "") if paid else ""
    if not intent:
        return row["status"]
    pi = _call("GET", "v1/payment_intents/" + intent, [("expand[0]", "latest_charge")], account=row["account"])
    ch = pi.get("latest_charge") if isinstance(pi.get("latest_charge"), dict) else {}
    back = int(ch.get("amount_refunded") or 0)
    if back and still:
        row.update(note="%s was refunded, but this membership still renews. Cancel it in the Stripe dashboard too, then check again to close the pass." % Mo.money(C.dollars(back)), updated=C.now())
    elif ch.get("refunded") or (back and back >= int(row["cents"])):
        _refunded(row)
    elif back:
        row.update(note="%s of it was refunded. The pass still works." % Mo.money(C.dollars(back)), updated=C.now())
    return row["status"]


@anvil.server.callable(require_user=True)
def card_check(payment_id):
    """The studio's "Check with Stripe" button: for a refund made in the Stripe dashboard while no webhook is set up."""
    me = C.require_user()
    row = C.row_by_id(_payments(), payment_id) if _payments() is not None else None
    if row is None:
        return C.fail("That payment doesn't exist.")
    _studio(row["studio"]["slug"], me)
    try:
        if row["kind"] == "membership" and row["subscription"]:
            _sync(row)
        _check_refund(row)
    except StripeError as e:
        print("Cards check: %s" % e)
        return C.fail("Stripe didn't answer. Please try again in a minute.")
    return C.ok(payment=_pay_dict(row))


def close_open(p):
    """The desk marks a pass paid while the student has a payment page open: close that page, so it isn't paid twice."""
    if _payments() is None or not key():
        return
    for r in _payments().search(pass_row=p, status="open"):
        if not r["session"]:
            continue
        try:
            _call("POST", "v1/checkout/sessions/%s/expire" % r["session"], account=r["account"])
            r.update(status="expired", updated=C.now())
        except StripeError as e:  # already paid or expired: _grant sorts it out and tells the owner if it was paid twice
            print("Cards close: %s" % e)


def handle(event):
    """One webhook event. The event only says WHERE to look: what happened is always read from Stripe again."""
    kind, acct = str(event.get("type")), C.text(event.get("account"), 60)
    obj = (event.get("data") or {}).get("object") or {}
    if bool(event.get("livemode")) != live() or not acct or _payments() is None:
        return "not for this key"
    if kind.startswith("checkout.session."):
        row = _payments().get(session=_id(obj))
        if row is None or row["account"] != acct:
            return "unknown"
        return _grant(row, _call("GET", "v1/checkout/sessions/" + row["session"], account=acct))[0]
    if kind.startswith("invoice.") or kind.startswith("customer.subscription."):
        parent = ((obj.get("parent") or {}).get("subscription_details") or {}).get("subscription")
        row = _sub_row(_id(obj) if kind.startswith("customer.") else _id(parent or obj.get("subscription") or ""), acct)
        return _sync(row) if row is not None else "unknown"
    if kind.startswith("charge."):
        intent = _id(obj.get("payment_intent") or "")
        row = next((r for r in _payments().search(intent=intent) if r["account"] == acct), None) if intent else None
        if row is None and intent:  # a membership: Stripe knows which invoice, and so which subscription, it paid
            found = _call("GET", "v1/invoice_payments", [("payment[type]", "payment_intent"), ("payment[payment_intent]", intent), ("status", "paid")], account=acct).get("data") or []
            if found:
                inv = _call("GET", "v1/invoices/" + _id(found[0].get("invoice")), account=acct)
                row = _sub_row(_id((((inv.get("parent") or {}).get("subscription_details") or {}).get("subscription")) or ""), acct)
        if row is None:
            return "unknown"
        if kind == "charge.dispute.created" and row["status"] == "paid":
            row.update(status="disputed", updated=C.now())
            C.notify(row["studio"]["owner"], row["studio"], "card", "A card payment is disputed", "%s. Answer it in your Stripe dashboard before the date shown there." % row["name"],
                     "#manage/%s/cards" % row["studio"]["slug"])
            return "disputed"
        return _check_refund(row)
    if kind in ("account.updated", "account.application.deauthorized"):
        for s in app_tables.studios.search(pay_account=acct):
            if kind.endswith("deauthorized"):
                s.update(pay_status=None, pay_account=None)
            else:
                _refresh(s, True)
        return "account"
    return "ignored"


@anvil.server.http_endpoint("/connect/stripe", methods=["POST"])
def connect_webhook(**kw):
    b = anvil.server.request.body
    raw = b"" if b is None else getattr(b, "get_bytes")() if hasattr(b, "get_bytes") else b.encode("utf-8") if isinstance(b, str) else bytes(b)
    headers = {str(k).lower(): v for k, v in (anvil.server.request.headers or {}).items()}
    secret = Lifetime._secret("stripe_connect_webhook_secret")

    def reply(status, data):
        return anvil.server.HttpResponse(status, json.dumps(data), headers={"Content-Type": "application/json"})
    if not secret or not key():
        return reply(503, {"error": "card payments aren't set up"})
    if not Lifetime.verify(raw, headers.get("stripe-signature"), secret):
        return reply(400, {"error": "bad signature"})
    try:
        event = json.loads(raw.decode("utf-8"))
    except ValueError:
        return reply(400, {"error": "bad json"})
    try:
        return reply(200, {"received": True, "result": str(handle(event))})
    except Exception as e:  # Stripe or the database had a bad moment: a non-2xx answer makes Stripe send it again
        print("Connect webhook %s failed: %r" % (event.get("type"), e))
        return reply(503, {"error": "temporary failure, please retry"})
