"""What lifetime access means in THIS app (Lifetime.py is the same in every app; this file is the app's own).

    APP_NAME   shown on the offer and on the Stripe receipt
    FREE       what everyone gets (shown on the offer, so people see what they keep)
    PAID       what the one-time price unlocks (shown on the offer); keep each line short
    PRICE      the one-time price in US dollars
    CAPS       fair-use limits for lifetime buyers per month, e.g. {"scans": 20} (check with Lifetime.within_cap)
    FREE_CAPS  the same limits for free users, e.g. {"scans": 3}
Written by tools/lifetime_rollout.py from APP_MAKER/money/lifetime/plan.json; edit freely afterwards.
"""
APP_NAME = "ArviBook Studio pack"
FREE = [
    "Schedule, passes, waitlists, class lists, subs, pay runs and insights",
    "Bringing your clients over, online classes, neighbour passes and card payments",
    "Your own booking page and a plain schedule page",
    "Every export of your data",
    "Everything for students",
]
PAID = [
    "Fill a quiet class: who to invite, and one tap to invite them",
    "Schedule check-up: which classes to keep, move or repeat",
    "Your live schedule on your own website, from one line of code",
    "Works for every studio you own, and for your front desk",
]
PRICE = 149
CAPS = {}
FREE_CAPS = {}
