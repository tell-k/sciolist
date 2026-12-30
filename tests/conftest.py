import json
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/sciolist/scripts"))


@pytest.fixture
def course(tmp_path):
    """教材のフォルダを作る。sources に資料の設定、units に取り込んだ本文({資料の名前: [本文のまとまり]})を渡す"""

    def make(sources, units=None, page=None):
        from sciolib.common import Course

        root = tmp_path / "kyozai"
        chapters = [{"n": 1, "title": "一章", "source": [{"id": sid} for sid in sources]}]
        (root / "output").mkdir(parents=True)
        (root / "course.yaml").write_text(
            yaml.safe_dump(
                {
                    "title": "試験",
                    "sources": sources,
                    "chapters": chapters,
                    "page": page or {},
                },
                allow_unicode=True,
            ),
            encoding="utf-8",
        )
        for sid, us in (units or {}).items():
            d = root / "work/sources" / sid
            d.mkdir(parents=True)
            (d / "source.json").write_text(
                json.dumps(
                    {
                        "id": sid,
                        "fetched": "2026-12-30T10:00:00+09:00",
                        "units": us,
                        "figs": {},
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
        return Course(root)

    return make
