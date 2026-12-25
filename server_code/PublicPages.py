"""Schedules anyone can read without the app: plain HTML that loads at once, prints on one sheet and that search engines
can read (a booking widget in a frame can't be).

    /schedule/<studio>       one studio's next 14 days, with a Book link per class
    /yoga/<city>             every studio in a city, the next 7 days
    /schedules.xml           a sitemap of those pages (real, live studios only)
    /embed/<studio>.js       Studio pack: the studio's schedule as plain HTML inside its OWN website, from one line of code

Example (demo) studios are labelled and kept out of search engines. Times are in the studio's own zone, named on the page.
"""
import datetime as dt
import html
import json
from urllib.parse import quote

import anvil
import anvil.server
from anvil.tables import app_tables
import anvil.tables.query as q

from . import common as C
from . import Model as Mo
from . import Weekly

e = html.escape


def origin():
    from . import seo_routes
    return seo_routes.origin()


def _classes(studios, days):
    ids = C.by_id(studios)
    now = C.now()
    rows = [c for c in app_tables.classes.search(start=q.between(now, now + dt.timedelta(days=days)), status="scheduled")
            if c["studio"] is not None and c["studio"].get_id() in ids]
    return sorted(rows, key=lambda c: C.aware(c["start"]))


def _clock(d):
    return d.strftime("%I:%M %p").lstrip("0").replace("AM", "am").replace("PM", "pm")


def _day(d):
    return "%s %d %s" % (d.strftime("%A"), d.day, d.strftime("%B"))


def _left(c):
    n = max(0, (c["capacity"] or 0) - (c["booked"] or 0))
    return "Full, waitlist open" if not n else "%d mat%s free" % (n, "" if n == 1 else "s")


def _url(o, c, solo=True):
    return "%s/#class/%s%s" % (o, quote(c.get_id(), safe=""), "/solo" if solo else "")


def _rows(o, classes, with_studio):
    """Grouped by day: a real table per day, so screen readers and printers get it right."""
    out, day = [], None
    for c in classes:
        s = c["studio"]
        at = C.aware(c["start"]).astimezone(Weekly.studio_tz(s)[0])
        if at.date() != day:
            if day is not None:
                out.append("</tbody></table>")
            day = at.date()
            out.append("<h2>%s</h2><table><thead class=\"sr\"><tr><th>Time</th><th>Class</th><th>Places</th><th>Book</th></tr></thead><tbody>" % e(_day(at)))
        who = c["teacher"]["name"] if c["teacher"] is not None else ""
        bits = [x for x in ("%d min" % (c["minutes"] or 60), c["style"], who) if x]
        place = ""
        if with_studio:
            place = "<br><a href=\"%s/schedule/%s\">%s</a>%s%s" % (o, e(s["slug"]), e(s["name"]), ", " + e(s["neighbourhood"]) if s["neighbourhood"] else "",
                                                                    " (example studio)" if s["is_demo"] else "")
        out.append("<tr><td class=\"t\">%s</td><td><b>%s</b><br><span>%s</span>%s</td><td class=\"n\">%s</td><td class=\"b\"><a class=\"book\" href=\"%s\" aria-label=\"Book %s, %s\">Book</a></td></tr>" % (
            e(_clock(at)), e(c["title"]), e(" · ".join(bits)), place, e(_left(c)), e(_url(o, c, not with_studio)), e(c["title"]), e(_day(at) + " " + _clock(at))))
    if day is not None:
        out.append("</tbody></table>")
    return "".join(out)


def _events(o, classes):
    """schema.org events, so a search result can show the date and the place."""
    items = []
    for c in classes[:60]:
        s, start = c["studio"], C.aware(c["start"])
        items.append({"@type": "Event", "name": "%s at %s" % (c["title"], s["name"]), "startDate": start.isoformat(),
                      "endDate": (start + dt.timedelta(minutes=c["minutes"] or 60)).isoformat(), "url": _url(o, c),
                      "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode", "eventStatus": "https://schema.org/EventScheduled",
                      "location": {"@type": "Place", "name": s["name"], "address": ", ".join(x for x in (s["address"], s["city"]) if x)},
                      "organizer": {"@type": "Organization", "name": s["name"], "url": "%s/schedule/%s" % (o, s["slug"])}})
    return json.dumps({"@context": "https://schema.org", "@graph": items}, ensure_ascii=False).replace("</", "<\\/")


STYLE = """<style>
:root{--bg:#f6f1e9;--ink:#2c2a25;--mut:#6b655a;--line:#e0d7c6;--brand:#4f6d53;--on:#fff}
@media (prefers-color-scheme:dark){:root{--bg:#141613;--ink:#ece7dd;--mut:#aba597;--line:#30352e;--brand:#9dbf9f;--on:#11160f}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.5 "DM Sans",system-ui,sans-serif}
main,header,footer{max-width:820px;margin:0 auto;padding:0 20px}header{padding-top:40px}
h1{font:500 clamp(2rem,6vw,3rem)/1.1 Fraunces,Georgia,serif;margin:0 0 10px}h2{font:500 1.35rem/1.2 Fraunces,Georgia,serif;margin:34px 0 4px}
p{margin:0 0 12px}.m,td span,td.n{color:var(--mut)}a{color:var(--brand)}table{width:100%;border-collapse:collapse}
td{padding:13px 12px 13px 0;border-top:1px solid var(--line);vertical-align:top}td.t{width:92px;font-weight:600;white-space:nowrap}
td.n{width:150px;font-size:.92rem}td.b{width:78px;text-align:right;padding-right:0}
.book{display:inline-block;background:var(--brand);color:var(--on);text-decoration:none;font-weight:600;border-radius:99px;padding:7px 17px}
.book:focus-visible{outline:3px solid var(--ink);outline-offset:2px}.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
.demo{border-left:0;background:#f7ead2;color:#6d440c;border-radius:12px;padding:10px 14px}footer{padding:40px 20px 50px;color:var(--mut);font-size:.92rem}
@media (max-width:560px){td.t{width:78px}td.n{display:none}}
@media print{:root{--bg:#fff;--ink:#000;--mut:#333;--line:#bbb}body{font-size:11pt}.b,.np{display:none}h2{break-after:avoid;margin-top:16px}tr{break-inside:avoid}td{padding:5px 10px 5px 0}}
</style>"""


def _page(title, desc, path, body, classes, index=True):
    o = origin()
    page = ("<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
            "<title>%s</title><meta name=\"description\" content=\"%s\"><link rel=\"canonical\" href=\"%s%s\"><meta name=\"robots\" content=\"%s\">"
            "<meta property=\"og:title\" content=\"%s\"><meta property=\"og:description\" content=\"%s\"><meta property=\"og:image\" content=\"%s/_/theme/og-image.png\">"
            "<link rel=\"icon\" href=\"%s/_/theme/icon-512.png\">%s%s</head><body>%s"
            "<footer>Schedule by <a href=\"%s/\">ArviBook</a>. Updated every few minutes. <span class=\"np\">Your browser's Print makes a sheet for the studio door.</span></footer></body></html>") % (
        e(title), e(desc), e(o), e(path), "index, follow" if index else "noindex, follow", e(title), e(desc), e(o), e(o), STYLE,
        "<script type=\"application/ld+json\">%s</script>" % _events(o, classes) if index and classes else "", body, e(o))
    return _send(page, "text/html; charset=utf-8")


def _send(text, ctype, status=200, age=300):
    return anvil.server.HttpResponse(status, anvil.BlobMedia(ctype, text.encode("utf-8")), headers={"Cache-Control": "public, max-age=%d" % age})


def _missing():
    o = origin()
    return _send("<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width\"><meta name=\"robots\" content=\"noindex\">"
                 "<title>No schedule here</title>%s</head><body><header><h1>No schedule here</h1><p>That studio or city isn't on ArviBook (or isn't open yet). "
                 "<a href=\"%s/#discover\">See every class</a>.</p></header></body></html>" % (STYLE, e(o)), "text/html; charset=utf-8", 404)


def studio_page(slug):
    s = Mo.studio_by_slug(C.text(slug, 60))
    if s is None or s["status"] != "live":
        return _missing()
    o, demo = origin(), bool(s["is_demo"])
    rows = _classes([s], 14)
    where = ", ".join(x for x in (s["address"], s["neighbourhood"], s["city"]) if x)
    prices = [p for p in Mo.shop(None, s) if p["active"]]
    body = ["<header><h1>%s</h1>" % e(s["name"]), "<p>%s</p>" % e(s["tagline"] or "") if s["tagline"] else "", "<p class=\"m\">%s</p>" % e(where)]
    if demo:
        body.append("<p class=\"demo\">This is an example studio, here to show how ArviBook works. Its classes aren't real.</p>")
    body.append("<p class=\"np\"><a href=\"%s/#studio/%s/solo\">Teachers, reviews and passes</a>%s</p></header><main>" % (
        e(o), e(s["slug"]), " · <a href=\"%s/yoga/%s\">All of %s</a>" % (e(o), e(Weekly.plain(s["city"])), e(s["city"])) if s["city"] else ""))
    body.append(_rows(o, rows, False) or "<p>No classes on the schedule for the next two weeks.</p>")
    if prices:
        body.append("<h2>Passes</h2><table><tbody>%s</tbody></table>" % "".join(
            "<tr><td><b>%s</b><br><span>%s</span></td><td class=\"b\">%s</td></tr>" % (e(p["name"]), e(p["about"]), "Free" if not p["price"] else "$%g" % p["price"]) for p in prices))
    body.append("<p class=\"m\" style=\"margin-top:26px\">Times are local (%s). Free cancellation until %g hours before class.</p></main>" % (
        e(Weekly.studio_tz(s)[1].split("/")[1].replace("_", " ") + " time"), Mo.cancel_hours(s)))
    return _page("%s: class schedule" % s["name"], "This week's classes at %s, %s. Times, teachers, free mats and prices." % (s["name"], s["neighbourhood"] or s["city"] or ""),
                 "/schedule/" + s["slug"], "".join(body), rows, not demo)


def city_page(city):
    city = Weekly.plain(C.text(city, 60))
    studios = [s for s in app_tables.studios.search(status="live") if city and Weekly.plain(s["city"]) == city]
    if not studios:
        return _missing()
    o, name = origin(), studios[0]["city"]
    real = [s for s in studios if not s["is_demo"]]
    rows = _classes(studios, 7)
    body = ["<header><h1>Yoga in %s this week</h1><p>%d classes at %d studio%s, with the mats still free.</p>" % (e(name), len(rows), len(studios), "" if len(studios) == 1 else "s")]
    if len(real) < len(studios):
        body.append("<p class=\"demo\">Studios marked \"example studio\" show how ArviBook works. Their classes aren't real.</p>")
    body.append("<p class=\"np\"><a href=\"%s/#discover\">Filter by style, level and neighbourhood</a></p></header><main>" % e(o))
    body.append(_rows(o, rows, True) or "<p>No classes on the schedule this week.</p>")
    body.append("<p class=\"m\" style=\"margin-top:26px\">Times are local to %s.</p></main>" % e(name))
    return _page("Yoga in %s this week: every class, every studio" % name, "All yoga classes in %s for the next 7 days: times, studios, teachers and free mats." % name,
                 "/yoga/" + city, "".join(body), [c for c in rows if not c["studio"]["is_demo"]], bool(real))


def sitemap():
    o = origin()
    real = [s for s in app_tables.studios.search(status="live") if not s["is_demo"]]
    paths = ["/schedule/" + s["slug"] for s in real] + sorted(set("/yoga/" + Weekly.plain(s["city"]) for s in real if s["city"]))
    return ("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<urlset xmlns=\"http://www.sitemaps.org/schemas/sitemap/0.9\">\n%s\n</urlset>\n" %
            "\n".join("<url><loc>%s%s</loc><changefreq>daily</changefreq></url>" % (e(o), e(p)) for p in paths))


# ----------------------------------------------------------------------------------------------- on the studio's own website

EMBED_JS = """(function(){var D=%s,me=document.currentScript,box=document.createElement('div');box.className='arvibook-schedule';
function el(t,x,p,c){var n=document.createElement(t);if(x!=null)n.textContent=x;if(c)n.className=c;if(p)p.appendChild(n);return n}
var st=el('style','.arvibook-schedule{font:inherit;color:inherit;text-align:left}.arvibook-schedule h3{margin:1.4em 0 .2em;font:inherit;font-weight:700;font-size:1.15em}.arvibook-schedule ul{list-style:none;margin:0;padding:0}.arvibook-schedule li{display:flex;flex-wrap:wrap;gap:4px 16px;align-items:baseline;padding:.7em 0;border-top:1px solid rgba(128,128,128,.35)}.arvibook-schedule time{font-weight:600;min-width:5.2em}.arvibook-schedule .n{flex:1 1 12em}.arvibook-schedule small{display:block;opacity:.8}.arvibook-schedule .b{color:inherit;font-weight:700}',box);
if(!D.on){var p=el('p','',box),a=el('a','See our class schedule and book',p);a.href=D.page}
else{if(!D.days.length)el('p','No classes on the schedule this week.',box);
D.days.forEach(function(d){el('h3',d.day,box);var u=el('ul',null,box);d.classes.forEach(function(c){var l=el('li',null,u),t=el('time',c.time,l);t.dateTime=c.start;var n=el('span',c.title,l,'n');el('small',c.sub,n);var b=el('a',c.full?'Join waitlist':'Book',l,'b');b.href=c.url;b.setAttribute('aria-label',(c.full?'Join the waitlist for ':'Book ')+c.title+', '+d.day+' '+c.time)})});
var f=el('p',null,box),g=el('a','Passes, teachers and later dates',f);g.href=D.page}
if(me&&me.parentNode)me.parentNode.insertBefore(box,me.nextSibling);else document.body.appendChild(box)})();
"""


def embed_js(slug):
    from . import Grow
    s = Mo.studio_by_slug(C.text(slug, 60))
    if s is None or s["status"] != "live":
        return _send("console.warn('ArviBook: that studio has no public schedule.');", "text/javascript; charset=utf-8", 404)
    o = origin()
    data = {"on": Grow.has_pack(s), "page": "%s/#studio/%s/solo" % (o, s["slug"]), "days": []}
    if data["on"]:
        tz = Weekly.studio_tz(s)[0]
        for c in _classes([s], 7):
            at = C.aware(c["start"]).astimezone(tz)
            if not data["days"] or data["days"][-1]["day"] != _day(at):
                data["days"].append({"day": _day(at), "classes": []})
            who = c["teacher"]["name"] if c["teacher"] is not None else ""
            data["days"][-1]["classes"].append({"time": _clock(at), "start": at.isoformat(), "title": c["title"], "url": _url(o, c),
                                                "sub": " · ".join(x for x in ("%d min" % (c["minutes"] or 60), who, _left(c)) if x),
                                                "full": (c["booked"] or 0) >= (c["capacity"] or 0)})
    body = json.dumps(data, ensure_ascii=True).replace("</", "<\\/")
    return _send(EMBED_JS.replace("%s", body, 1), "text/javascript; charset=utf-8")


ROUTE = getattr(anvil.server, "route", None)
if ROUTE:  # the Python 3.10+ server runtimes have it (same as seo_routes.py)
    @ROUTE("/schedule/:slug")
    def schedule_route(slug=None, **params):
        return studio_page(slug)

    @ROUTE("/yoga/:city")
    def yoga_route(city=None, **params):
        return city_page(city)

    @ROUTE("/schedules.xml")
    def schedules_route(**params):
        return _send(sitemap(), "application/xml; charset=utf-8")

    @ROUTE("/embed/:slug")
    def embed_route(slug=None, **params):
        slug = C.text(slug, 70)
        return embed_js(slug[:-3] if slug.endswith(".js") else slug)
