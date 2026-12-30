import runpy
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "skills/sciolist/scripts/narrdiff.py"


class TestNarrdiff:
    @pytest.fixture
    def target(self, monkeypatch):
        def run(*files):
            monkeypatch.setattr(sys, "argv", ["narrdiff.py", *map(str, files)])
            runpy.run_path(str(SCRIPT))

        return run

    def test_prints_only_cards_read_differently(self, target, tmp_path, capsys):
        # arrange
        f = tmp_path / "check.txt"
        f.write_text(
            "c_opening\n  原稿: 要求を集める\n  聞取: 要求を集める。\n"
            "t1_1\n  原稿: あいう\n  聞取: あいえ\n",
            encoding="utf-8",
        )

        # act
        target(f)

        # assert
        assert capsys.readouterr().out == f"{f} t1_1: う→え\n{f}: 違いのあるカード 1\n"
