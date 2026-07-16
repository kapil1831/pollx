# market_service/tests/services/test_market_state_machine.py
import pytest
from fastapi import HTTPException

from models.market import MarketStatus
from services.market import VALID_TRANSITIONS, _assert_transition
from tests.factories import MarketFactory


ALL_STATUSES = list(MarketStatus)

VALID_EDGES = {
    (source, target) for source, targets in VALID_TRANSITIONS.items() for target in targets
}
ALL_PAIRS = [(s, t) for s in ALL_STATUSES for t in ALL_STATUSES]
INVALID_PAIRS = [pair for pair in ALL_PAIRS if pair not in VALID_EDGES]


@pytest.mark.parametrize("source,target", sorted(VALID_EDGES, key=str))
def test_assert_transition_passes_for_every_valid_edge(source, target):
    market = MarketFactory.build(status=source)
    _assert_transition(market, target)  # must not raise


@pytest.mark.parametrize("source,target", sorted(INVALID_PAIRS, key=str))
def test_assert_transition_raises_409_for_every_invalid_pair(source, target):
    market = MarketFactory.build(status=source)
    with pytest.raises(HTTPException) as exc_info:
        _assert_transition(market, target)
    assert exc_info.value.status_code == 409
