"""A stand-in for the parts of Stripe's API that Cards.py uses. No real payment happens anywhere in the tests.

In the server tests:   anvil.http.REPLIES["https://api.stripe.com/"] = Fake().reply
As a small web server: python tools/testing/fake_stripe.py 8899   (then point a test copy of Cards.API at it)
It is strict where Stripe is: forms for v1, JSON for v2, known fields only, one object per idempotency key, and objects
belong to one connected account.
"""
import itertools
import json
import re
import time
import urllib.parse

DAY = 86400


class Refuse(Exception):
    def __init__(self, status, message):
        Exception.__init__(self, message)
        self.status, self.body = status, json.dumps({"error": {"type": "invalid_request_error", "message": message}})


class Fake(object):
    def __init__(self):
        self.n = itertools.count(1)
        self.accounts, self.sessions, self.subs, self.intents, self.customers, self.idem, self.invoices = {}, {}, {}, {}, {}, {}, {}
        self.log, self.down = [], False

    def id(self, kind):
        return "%s_%s%d" % (kind, "x" * 8, next(self.n))

    # ---------------------------------------------------------------- what a person or a studio does on Stripe's own pages
    def finish_onboarding(self, acct):
        self.accounts[acct]["configuration"]["merchant"]["capabilities"]["card_payments"]["status"] = "active"

    def pay(self, sid, amount=None, unpaid=False):
        s = self.sessions[sid]
        assert s["status"] == "open", s["status"]
        s["status"], s["payment_status"] = "complete", "unpaid" if unpaid else "paid"
        if amount is not None:
            s["amount_total"] = amount
        pi = self.id("pi")
        self.intents[pi] = {"id": pi, "_acct": s["_acct"], "status": "succeeded", "latest_charge": {"id": self.id("ch"), "refunded": False, "amount": s["amount_total"], "amount_refunded": 0}}
        if s["mode"] == "payment":
            s["payment_intent"] = pi
        else:
            sub = self.id("sub")
            self.subs[sub] = {"id": sub, "_acct": s["_acct"], "status": "active", "cancel_at_period_end": False, "items": {"data": [{"current_period_end": int(time.time()) + 30 * DAY}]}}
            s["subscription"] = sub
            self._invoice(sub, pi, s["amount_total"])
        return s

    def _invoice(self, sub, pi, amount):
        i = self.id("in")
        self.invoices[i] = {"id": i, "_acct": self.subs[sub]["_acct"], "status": "paid", "amount_paid": amount, "_pi": pi, "parent": {"subscription_details": {"subscription": sub}}}
        self.subs[sub]["latest_invoice"] = i

    def renew(self, sub, amount, days=30):
        pi = self.id("pi")
        self.intents[pi] = {"id": pi, "_acct": self.subs[sub]["_acct"], "status": "succeeded", "latest_charge": {"id": self.id("ch"), "refunded": False, "amount": amount, "amount_refunded": 0}}
        self._invoice(sub, pi, amount)
        self.subs[sub]["items"]["data"][0]["current_period_end"] += days * DAY
        return pi

    def refund(self, pi, amount=None):
        ch = self.intents[pi]["latest_charge"]
        ch["amount_refunded"] = ch["amount"] if amount is None else amount
        ch["refunded"] = ch["amount_refunded"] >= ch["amount"]

    # ---------------------------------------------------------------- the API
    def handle(self, method, url, headers, data):
        h = {k.lower(): v for k, v in (headers or {}).items()}
        path, _, query = url.partition("?")
        path = re.sub(r"^https?://[^/]+/", "", path)
        self.log.append((method, path, h.get("stripe-account")))
        if self.down:
            raise Refuse(503, "Stripe is having a bad moment")
        if not re.fullmatch(r"Bearer (sk|rk)_(test|live)_\w+", h.get("authorization", "")):
            raise Refuse(401, "Invalid API Key provided")
        if method == "GET":
            f = dict(urllib.parse.parse_qsl(query))
        elif path.startswith("v2/"):
            if h.get("content-type") != "application/json":
                raise Refuse(400, "v2 wants JSON")
            f = json.loads(data)
        else:
            if data and h.get("content-type") != "application/x-www-form-urlencoded":
                raise Refuse(400, "Invalid request (check that your POST content type is application/x-www-form-urlencoded)")
            if data and str(data).startswith('"'):
                raise Refuse(400, "That is a JSON string, not a form")
            f = dict(urllib.parse.parse_qsl(data or ""))
        idem = h.get("idempotency-key")
        if idem and idem in self.idem:
            was, reply = self.idem[idem]
            if was != f:
                raise Refuse(409, "Keys for idempotent requests can only be used with the same parameters")
            return reply
        out = self.route(method, path, f, h.get("stripe-account"), "_live_" in h["authorization"])
        out = {k: v for k, v in out.items() if not k.startswith("_")}
        if idem:
            self.idem[idem] = (f, out)
        return out

    def own(self, box, oid, acct):
        o = box.get(oid)
        if o is None or o.get("_acct") != acct:
            raise Refuse(404, "No such object: %s" % oid)
        return o

    def route(self, method, path, f, acct, live):
        if path == "v2/core/accounts" and method == "POST":
            assert f["defaults"]["responsibilities"] == {"fees_collector": "stripe", "losses_collector": "stripe"} and f["dashboard"] == "full"
            a = self.id("acct")
            self.accounts[a] = {"id": a, "defaults": {"currency": f["defaults"]["currency"]}, "configuration": {"merchant": {"capabilities": {"card_payments": {"status": "restricted"}}}}}
            return self.accounts[a]
        if path.startswith("v2/core/accounts/"):
            if path.split("/")[-1] not in self.accounts:
                raise Refuse(404, "No such account")
            return self.accounts[path.split("/")[-1]]
        if path == "v2/core/account_links":
            u = f["use_case"]["account_onboarding"]
            assert f["account"] in self.accounts and u["return_url"].startswith("http") and u["refresh_url"].startswith("http")
            return {"url": "https://connect.stripe.example/setup/%s" % self.id("link")}
        if not acct or acct not in self.accounts:
            raise Refuse(403, "The provided key does not have access to account %r" % acct)
        if path == "v1/customers":
            c = self.id("cus")
            self.customers[c] = {"id": c, "_acct": acct}
            return self.customers[c]
        if path == "v1/checkout/sessions":
            assert "application_fee_amount" not in str(f) and f["payment_method_types[0]"] == "card"
            self.own(self.customers, f["customer"], acct)
            if self.accounts[acct]["configuration"]["merchant"]["capabilities"]["card_payments"]["status"] != "active":
                raise Refuse(400, "Your account cannot currently make live charges.")
            if (f["mode"] == "subscription") != ("line_items[0][price_data][recurring][interval]" in f) or (f["mode"] == "subscription" and "payment_intent_data[metadata][arvibook]" in f):
                raise Refuse(400, "mode and price don't fit")
            sid = "cs_%s_%s%d" % ("live" if live else "test", "y" * 10, next(self.n))
            self.sessions[sid] = {"id": sid, "_acct": acct, "mode": f["mode"], "status": "open", "payment_status": "unpaid", "url": "https://checkout.stripe.example/" + sid,
                                  "client_reference_id": f["client_reference_id"], "amount_total": int(f["line_items[0][price_data][unit_amount]"]),
                                  "currency": f["line_items[0][price_data][currency]"], "livemode": live, "payment_intent": None, "subscription": None, "_form": f}
            return self.sessions[sid]
        m = re.fullmatch(r"v1/checkout/sessions/(\w+)(/expire)?", path)
        if m:
            s = self.own(self.sessions, m.group(1), acct)
            if m.group(2):
                if s["status"] != "open":
                    raise Refuse(400, "Only Checkout Sessions with a status in [\"open\"] can be expired.")
                s["status"] = "expired"
            return s
        m = re.fullmatch(r"v1/subscriptions/(\w+)", path)
        if m:
            s = self.own(self.subs, m.group(1), acct)
            if method == "POST":
                s["cancel_at_period_end"] = f["cancel_at_period_end"] == "true"
            if f.get("expand[0]") == "latest_invoice":
                return dict(s, latest_invoice={k: v for k, v in self.invoices[s["latest_invoice"]].items() if not k.startswith("_")})
            return s
        m = re.fullmatch(r"v1/payment_intents/(\w+)", path)
        if m:
            return self.own(self.intents, m.group(1), acct)
        if path == "v1/invoice_payments":
            hits = [i for i in self.invoices.values() if i["_acct"] == acct and (i["id"] == f.get("invoice") or i["_pi"] == f.get("payment[payment_intent]", "-"))]
            return {"data": [{"invoice": i["id"], "payment": {"type": "payment_intent", "payment_intent": i["_pi"]}} for i in hits]}
        m = re.fullmatch(r"v1/invoices/(\w+)", path)
        if m:
            return self.own(self.invoices, m.group(1), acct)
        if path == "v1/billing_portal/configurations":
            return {"id": self.id("bpc")}
        if path == "v1/billing_portal/sessions":
            self.own(self.customers, f["customer"], acct)
            return {"url": "https://billing.stripe.example/" + self.id("bps")}
        raise Refuse(404, "Unrecognized request URL (%s: /%s)" % (method, path))


def serve(port):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    fake = Fake()

    class H(BaseHTTPRequestHandler):
        def _do(self):
            data = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode("utf-8")
            try:
                if self.path.startswith("/test/"):  # /test/pay?sid=..., /test/onboard?acct=...
                    q = dict(urllib.parse.parse_qsl(self.path.partition("?")[2]))
                    out = fake.pay(q["sid"]) if "sid" in q else fake.finish_onboarding(q["acct"]) or {"ok": True}
                    out = {k: v for k, v in out.items() if not k.startswith("_")}
                else:
                    out = fake.handle(self.command, self.path.lstrip("/"), dict(self.headers), data)
                status, body = 200, json.dumps(out)
            except Refuse as e:
                status, body = e.status, e.body
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body.encode("utf-8"))
        do_GET = do_POST = _do

        def log_message(self, *a):
            print(self.command, self.path.split("?")[0], self.headers.get("Stripe-Account") or "", a[1] if len(a) > 1 else "", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()


if __name__ == "__main__":
    import sys
    serve(int(sys.argv[1]) if len(sys.argv) > 1 else 8899)
