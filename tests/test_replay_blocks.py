from datetime import datetime

import pytest

from app import config
from app.stream_manager import RadioStreamManager
from tests.replay import FIXTURES, block_events, proef_events, replay, replay_config

FAILED_BLOCK = "3fm-2026-12-20-1357"
GOOD_BLOCKS = sorted(p.stem for p in FIXTURES.glob("*.jsonl") if p.stem != FAILED_BLOCK)
MERGED_PEAKS = "radio2-2026-12-20-1059"
TOLERANCE_S = 2.0


def _good_block_params() -> list:
    reason = "1 Hz replay merges intro and outro peaks of different chunks at 10:59:12; live the intro switched"
    return [
        pytest.param(stem, marks=pytest.mark.xfail(strict=True, reason=reason)) if stem == MERGED_PEAKS else stem
        for stem in GOOD_BLOCKS
    ]


def _replay(stem: str) -> list[dict]:
    fixture = FIXTURES / f"{stem}.jsonl"
    config.STORE.apply(replay_config(fixture))
    return replay(RadioStreamManager(), fixture)


def _shape(events: list[dict]) -> list[tuple]:
    return [(ev["event"], ev["mode_after"], ev["news_stage_after"]) for ev in events]


def _assert_times(actual: list[dict], expected_ts: list[datetime]) -> None:
    for ev, ts in zip(actual, expected_ts, strict=True):
        assert abs((ev["ts"] - ts).total_seconds()) <= TOLERANCE_S, (ev, ts)


def test_good_blocks_are_seven():
    assert len(GOOD_BLOCKS) == 7


@pytest.mark.parametrize("stem", _good_block_params())
def test_good_blocks_match_proef(stem):
    expected = proef_events(FIXTURES / f"{stem}.jsonl")
    actual = block_events(_replay(stem))

    assert _shape(actual) == _shape(expected)
    _assert_times(actual, [ev["ts"] for ev in expected])
