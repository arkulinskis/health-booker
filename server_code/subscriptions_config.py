"""What the paid plan means in THIS app (Subscriptions.py is the same in every app; this file is the app's own).

    APP_NAME, PLAN_NAME   shown on the offer and on Stripe
    PRICE                 monthly price in USD (per seat when PER_SEAT)
    YEARLY                yearly price in USD, or None for monthly only
    TRIAL_DAYS            free trial before the first charge (your review window)
    PER_SEAT              True: the plan is bought per seat (employees, team members)
    FREE_SEATS            seats anyone may use without a plan (Subscriptions.seats_ok)
    MIN_SEATS             smallest seat count on a paid plan
    FREE / PAID           what everyone gets / what the plan adds (short lines for the offer)
    owner_of(user)        optional: who pays for this person (e.g. the workspace or studio owner); default themselves
Written by tools/payments_rollout.py from APP_MAKER/money/lifetime/plan.json; edit freely afterwards.
"""
APP_NAME = "Health Booker"
PLAN_NAME = "Studio"
PRICE = 49
YEARLY = 490
TRIAL_DAYS = 14
PER_SEAT = False
FREE_SEATS = 0
MIN_SEATS = 1
FREE = [
    "Students always book for free",
    "Open your studio and its public page",
]
PAID = [
    "The studio back office: today, schedule, check-in kiosk",
    "Passes and pricing, clients, team and teacher pay",
    "Insights, reviews and settings",
    "Covers your front desk and teachers too",
]
# Plan (money/lifetime/plan.json): Monthly per studio, $49/mo per studio (students always free).


def owner_of(user):
    """The studio owner pays for their front desk and teachers. Manage.py checks per studio (Model.studio_paid); this
    answers the page-side question "is my plan on?" for someone who works at a studio but doesn't own one."""
    from anvil.tables import app_tables
    if user is None:
        return None
    if len(app_tables.studios.search(owner=user)):
        return user
    for st in app_tables.staff.search(user=user):
        if st["active"] is not False and st["studio"] is not None:
            if st["role"] == "owner":
                return user
            from . import Model
            payer = Model.studio_payer(st["studio"])
            if payer is not None:
                return payer
    return user
