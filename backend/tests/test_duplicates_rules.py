"""The duplicate check should only flag pairs that are plausibly the same money counted twice."""
from datetime import date
from decimal import Decimal

from app.duplicates import _judge
from app.models import Account, Transaction

CHECKING = Account(id=1, name="Checking", type="checking")
CARD = Account(id=2, name="Card", type="credit")
BROKER = Account(id=3, name="Robinhood", type="investment")


def tx(i, day, amount, desc, acct=CHECKING, source="simplefin", sid=True):
    t = Transaction(id=i, account_id=acct.id, posted=date(2026, 11, day), amount=Decimal(amount), description=desc,
                    payee=desc, source=source, simplefin_id=f"{'plaid:' if source == 'plaid' else ''}id{i}" if sid else None)
    t.account = acct
    return t


def judge(a, b, sa="bank", sb="bank"):
    return _judge(a, b, sa, sb, exact=True)


def test_two_posted_charges_with_their_own_bank_ids_are_both_real():
    assert judge(tx(1, 17, "-4.50", "NORTH STATE SERVICES"), tx(2, 19, "-4.50", "NORTH STATE SERVICES")) is None


def test_auto_invest_buys_of_different_funds_are_not_duplicates():
    a = tx(1, 1, "-5", "Buy 0.0123 Shares Of Berkshire", BROKER)
    b = tx(2, 1, "-5", "Buy 0.0371 Shares Of Johnson", BROKER)
    assert judge(a, b) is None
    # even identical wording on the same day in an investment account is a normal repeat buy
    assert judge(tx(3, 1, "-5", "Buy Shares Of VOO", BROKER), tx(4, 1, "-5", "Buy Shares Of VOO", BROKER)) is None


def test_word_for_word_repeat_on_the_same_day_is_flagged_as_possible():
    v = judge(tx(1, 5, "-12.00", "SPOTIFY USA"), tx(2, 5, "-12.00", "SPOTIFY  usa"))
    assert v and v[0] == "possible"


def test_same_charge_from_simplefin_and_plaid_is_likely():
    v = judge(tx(1, 5, "-30.00", "SHELL OIL 123"), tx(2, 6, "-30.00", "Shell", source="plaid"))
    assert v and v[0] == "likely" and "Plaid" in v[1]


def test_different_accounts_need_a_near_identical_charge_on_the_same_day():
    assert judge(tx(1, 5, "-30.00", "SHELL OIL"), tx(2, 7, "-30.00", "SHELL OIL", CARD)) is None
    assert judge(tx(1, 5, "-30.00", "SHELL OIL"), tx(2, 5, "-30.00", "SHELL OIL", CARD))[0] == "possible"


def test_hand_entered_copy_is_still_caught():
    v = judge(tx(1, 5, "-30.00", "Gas", source="manual", sid=False), tx(2, 6, "-30.00", "SHELL OIL"), sa="manual")
    assert v and v[0] in ("likely", "possible")
