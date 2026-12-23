import pytest

from scripts.check import PARTS, main

GOOD = ["true"]


@pytest.mark.parametrize("bad", [["false"], ["sh", "-c", "kill -9 $$"], ["no-such-program"]])
@pytest.mark.parametrize("name", PARTS)
def test_one_failed_part_fails_the_check(name, bad, capsys):
    assert main({part: GOOD for part in PARTS}) == 0
    assert main({**{part: GOOD for part in PARTS}, name: bad}) == 1
    assert f"FAILED: {name}\n" in capsys.readouterr().out
