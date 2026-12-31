"""教材フォルダの設定(course.yaml)と、digesta の場所"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import NoReturn

import yaml

SKILL = Path(__file__).resolve().parents[2]
ASSETS = SKILL / "assets"
GATES = {
    "apply": "読み手の仕事への置き換え",
    "outline": "章立て",
    "design": "スライドのデザイン",
    "page": "視聴ページの構成",
}
IMAGES = {
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".gif",
    ".heic",
    ".heif",
    ".tif",
    ".tiff",
    ".bmp",
}
KINDS = ("chapter", "overview", "column", "howto", "next")
KIND_LABEL = {
    "overview": "全体像",
    "column": "コラム",
    "howto": "はじめに",
    "next": "次に読むもの",
}


def die(msg) -> NoReturn:
    sys.exit(f"誤り: {msg}")


def plain(s):
    return re.sub(r"<[^>]+>", "", str(s or ""))


def natural(f):
    """2.png を 10.png より前に並べる"""
    return [
        (0, int(x), "") if x.isdecimal() else (1, 0, x.lower())
        for x in re.split(r"(\d+)", str(f))
        if x
    ]


def read_yaml(path):
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        die(f"{path} を YAML として読めない: {e}")


def frontmatter(path):
    """Markdown の冒頭の --- で挟んだ YAML"""
    m = (
        re.match(r"^---\n(.*?)\n---\n", path.read_text(encoding="utf-8"), re.DOTALL)
        if path.exists()
        else None
    )
    return (yaml.safe_load(m[1]) or {}) if m else {}


def dump(o):
    return yaml.safe_dump(o, allow_unicode=True, sort_keys=False, width=1000)


def dur(f):
    """動画や音声の長さ(秒)"""
    cmd = ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(f)]
    return float(subprocess.run(cmd, capture_output=True, text=True, check=True).stdout)


def digesta_dir():
    """digesta の skill のフォルダ。環境変数 DIGESTA(あればそこだけ)、Claude Code のプラグイン、npx skills の置き場所の順に探す"""
    env = os.environ.get("DIGESTA")
    cands = [Path(env).expanduser()] if env else []
    home = Path.home()
    claude = Path(os.environ.get("CLAUDE_CONFIG_DIR") or home / ".claude").expanduser()
    reg = claude / "plugins/installed_plugins.json"
    if not env and reg.exists():
        for name, installs in (
            json.loads(reg.read_text(encoding="utf-8")).get("plugins", {}).items()
        ):
            if name.split("@")[0] == "digesta":
                cands += [
                    Path(x["installPath"]) / "skills/digesta"
                    for x in installs
                    if x.get("installPath")
                ]
    if not env:
        # 最後は、隣に clone したリポジトリ(--plugin-dir で使うとき)
        cands += [
            claude / "skills/digesta",
            home / ".agents/skills/digesta",
            home / ".codex/skills/digesta",
            SKILL.parent / "digesta",
            SKILL.parents[2] / "digesta/skills/digesta",
        ]
    for c in cands:
        f = c / "scripts/digestlib/narration.py"
        # narration_speed が入った 0.20.0 以降
        if f.exists() and "def voice_ready(" in f.read_text(encoding="utf-8"):
            return c
    die(
        "digesta(0.20.0 以降)が見つからない。/plugin install digesta@tell-k で入れるか、環境変数 DIGESTA に skills/digesta の場所を書く"
        + "\n探した場所: "
        + ", ".join(map(str, cands))
    )


class Course:
    """教材 1 つ分のフォルダ"""

    def __init__(self, d):
        self.root = Path(d).expanduser().resolve()
        self.file = self.root / "course.yaml"
        if not self.file.exists():
            die(f"{self.file} がない。先に init を実行する")
        self.cfg = read_yaml(self.file)
        self.src, self.work, self.out = (
            self.root / "src",
            self.root / "work",
            self.root / "output",
        )
        self.title = str(self.cfg.get("title") or "").strip()
        if not self.title:
            die("course.yaml の title が空")
        self.label = self.cfg.get("label") or self.title
        self.sources = self.cfg.get("sources") or {}
        self.apply = self.cfg.get("apply") or {}
        self.chapters = self._chapters()

    def _chapters(self):
        """章立て。course.yaml の chapters の順に並べ、src/chNN.yaml があれば中身を重ねる"""
        out, seen = [], set()
        for i, c in enumerate(self.cfg.get("chapters") or []):
            n = c.get("n")
            if not isinstance(n, int) or not 0 <= n <= 99:
                die(f"chapters の {i + 1} 番目: n は 0〜99 の整数(いまは {n!r})")
            if n in seen:
                die(f"chapters の n: {n} が 2 つある")
            seen.add(n)
            kind = c.get("kind", "chapter")
            if kind not in KINDS:
                die(f"chapters の n: {n}: kind は {' / '.join(KINDS)} のどれか(いまは {kind!r})")
            if not c.get("title"):
                die(f"chapters の n: {n}: title がない")
            f = self.src / f"ch{n:02d}.yaml"
            body = read_yaml(f) if f.exists() else {}
            twice = {"n", "title", "source", "kind"} & set(body)
            if twice:
                die(f"{f.name} の {', '.join(sorted(twice))} は course.yaml の chapters に書く")
            d = {**c, **body, "n": n, "kind": kind, "pos": i, "written": bool(body)}
            d["label"] = str(
                c.get("label")
                or KIND_LABEL.get(kind)
                or str(self.cfg.get("chapter_label") or "第{n}章").format(n=n)
            )
            srcs = c.get("source") or []
            d["source"] = srcs if isinstance(srcs, list) else [srcs]
            for s in d["source"]:
                if s.get("id") not in self.sources:
                    die(f"chapters の n: {n}: source の id {s.get('id')!r} が sources にない")
            out.append(d)
        extras = self.cfg.get("extras") or {}
        if bad := set(extras) - {"howto", "next"}:
            die(f"extras に書けるのは howto と next(いまは {', '.join(map(str, bad))})")
        have = {d["kind"] for d in out}
        if out and (lost := [k for k, on in extras.items() if on and k not in have]):
            die(
                "chapters に、必ず付ける動画がない: "
                + "、".join(f"{KIND_LABEL[k]}(kind: {k})" for k in lost)
                + "\n書き方は references/extras.md。外すとユーザーが決めたときだけ、course.yaml の extras を false にする"
            )
        return out

    def pick(self, nums):
        """番号の一覧 → 章。省略なら全部"""
        by = {d["n"]: d for d in self.chapters}
        want = [int(x) for x in nums] or list(by)
        lost = [n for n in want if n not in by]
        if lost:
            die(f"course.yaml の chapters にない番号: {lost}")
        return [by[n] for n in want]

    def written(self, nums):
        ds = self.pick(nums)
        if nums and (no := [d["n"] for d in ds if not d["written"]]):
            die(f"原稿がない: {', '.join(f'src/ch{n:02d}.yaml' for n in no)}")
        return [d for d in ds if d["written"]]

    def ch(self, d):
        return self.root / f"ch{d['n']:02d}"

    def video_name(self, d):
        t = re.sub(r'[\\/:*?"<>|・\s]', "", plain(d["title"]))
        return f"{d['pos']:02d}_{re.sub(r'\s', '', d['label'])}_{t}.mp4"

    def waiting(self):
        """まだユーザーの了承がない項目"""
        ok = self.cfg.get("approved") or {}
        return [k for k in GATES if not ok.get(k)]

    def need_approval(self):
        if no := self.waiting():
            die(
                "ユーザーにまだ確かめていない項目がある: "
                + "、".join(f"{GATES[k]}({k})" for k in no)
                + "\n確かめて了承をもらったら、course.yaml の approved に日付を書く"
            )
