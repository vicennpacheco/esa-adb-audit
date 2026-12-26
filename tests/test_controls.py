import pytest

from esa_audit.controls import random_silence


@pytest.mark.parametrize("count", [0, 4, 10])
def test_emitted_ids_are_reproducible_in_any_order(count):
    ids = list(range(10))
    emitted = random_silence(ids, silenced=count, seed=13)
    assert emitted <= set(ids)
    assert len(emitted) == len(ids) - count
    assert emitted == random_silence(ids[::-1], silenced=count, seed=13)


@pytest.mark.parametrize("ids,count", [([1], -1), ([1], 2), ([1, 1], 1)])
def test_invalid_sample(ids, count):
    with pytest.raises(ValueError):
        random_silence(ids, silenced=count, seed=5)
