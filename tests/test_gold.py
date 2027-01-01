"""Currency Exchange gold fee: parsing poe2db's fee list and charging it per unit received."""
from arbitrage.config import ModelConfig
from arbitrage.engine.rates import Edge
from arbitrage.engine.simulate import leg_gold, simulate
from arbitrage.sources.poe2db import parse_gold_fees

SAMPLE = (
    '<div class="flex-grow-1"><a class="item_currency StackableCurrency" data-hover="x" href="Divine_Orb">Divine Orb</a>'
    '<span>800</span></div>'
    '<div><a class="whiteitem Omen" data-hover="y" href="Omen_of_Whittling">Omen of Whittling</a><span>1,500</span></div>'
    '<div><a class="item_currency" href="Artificer%27s_Orb">Artificer&#039;s Orb</a><span>1000</span></div>'
)


def test_parse_gold_fees():
    fees = parse_gold_fees(SAMPLE)
    assert fees == {"Divine Orb": 800.0, "Omen of Whittling": 1500.0, "Artificer's Orb": 1000.0}


def _edges(fee_b=10.0, fee_a=800.0):
    # a→b at 100 b per a, b→a back; plenty of liquidity so impact is negligible
    return [Edge("a", "b", 100.0, 1e9, 1e7, 1e9, gold_fee=fee_b),
            Edge("b", "a", 0.0102, 1e9, 1e9, 1e7, gold_fee=fee_a)]


def test_gold_is_charged_per_unit_received():
    cfg = ModelConfig()
    sim = simulate(_edges(), 10, {"a": 100.0, "b": 1.0}, cfg)
    l1, l2 = sim.legs
    assert l1.gold == l1.q_out * 10.0
    assert l2.gold == l2.q_out * 800.0
    assert sim.gold == l1.gold + l2.gold
    assert sim.gold_unknown_legs == 0
    assert sim.gold_cost_ex == 0.0          # not priced by default: profit unchanged


def test_unknown_fee_counts_as_unknown_not_zero_cost():
    sim = simulate(_edges(fee_a=None), 10, {"a": 100.0, "b": 1.0}, ModelConfig())
    assert sim.legs[1].gold is None and sim.gold_unknown_legs == 1
    assert sim.gold == sim.legs[0].gold


def test_per_order_basis_and_pricing():
    cfg = ModelConfig(gold_fee_basis="per_order", gold_value_ex_per_1000=1.0)
    e = _edges()[0]
    assert leg_gold(e, 950, cfg) == 10.0
    assert leg_gold(e, 0, cfg) == 0.0
    base = simulate(_edges(), 10, {"a": 100.0, "b": 1.0}, ModelConfig())
    priced = simulate(_edges(), 10, {"a": 100.0, "b": 1.0}, ModelConfig(gold_value_ex_per_1000=1.0))
    assert priced.gold_cost_ex == priced.gold / 1000.0
    assert abs((base.net_profit_ex - priced.net_profit_ex) - priced.gold_cost_ex) < 1e-9


def test_journal_gold_from_fee_list():
    from arbitrage.journal import gold
    legs = [
        {"give_currency": "divine", "give_qty": 144, "get_currency": "chaos", "get_qty": 2850},
        {"give_currency": "chaos", "give_qty": 2850, "get_currency": "medved", "get_qty": 285},
        {"give_currency": "medved", "give_qty": 285, "get_currency": "divine", "get_qty": None},   # not done yet
    ]
    fees = {"chaos": 160.0, "divine": 800.0}                                                       # medved unknown
    g = gold(legs, fees)
    assert legs[0]["gold"] == 2850 * 160 and legs[1]["gold"] is None and legs[2]["gold"] is None
    assert g == {"gold": 2850 * 160, "gold_unknown_legs": 1}
