"""List visible strings that have no entry in Language.zh-CN.json yet.

Reads the candidates from the already-patched source tree (LW_SRC), subtracts the
translation table and i18n/skip.json (deliberately untranslated: brand names,
key names, unit suffixes ...), and writes pending.txt at the repo root plus a
GitHub job summary when running in Actions.

Usage:  LW_SRC=<plugin dir> python i18n/check_missing.py
"""
import json, os, pathlib, sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import corpus2  # noqa: E402

LANG = HERE / "Language.zh-CN.json"
SKIP = HERE / "skip.json"
OUT = pathlib.Path(os.environ.get("LW_PENDING") or (HERE.parent / "pending.txt"))


def load_skip():
    if not SKIP.exists():
        return set()
    try:
        data = json.loads(SKIP.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data = data.get("skip", [])
        return {s for s in data if isinstance(s, str)}
    except Exception as e:  # a broken skip file must not stop the report
        print(f"warning: skip.json unreadable ({e}); ignoring", file=sys.stderr)
        return set()


def find_missing():
    seen, _ = corpus2.collect()
    zh = json.loads(LANG.read_text(encoding="utf-8"))
    skip = load_skip()
    missing = []
    for key in sorted(seen, key=lambda s: (s.lower(), s)):
        if key in zh or key.strip() in zh:
            continue
        if key in skip or key.strip() in skip:
            continue
        missing.append(key)
    # one entry per sentence: "text " and "text" differ only by trimmed blanks
    out, norms = [], set()
    for key in missing:
        norm = key.strip()
        if norm in norms:
            continue
        norms.add(norm)
        out.append(key.strip())
    return out


def main():
    try:
        missing = find_missing()
    except Exception as e:
        print(f"warning: could not compute the pending list: {e}", file=sys.stderr)
        return 0
    n = len(missing)
    head = (f"未翻译的界面文案（共 {n} 条）\n"
            f"把要翻的条目按 \"英文原文\": \"中文\" 加到 i18n/Language.zh-CN.json，提交后 CI 会自动重新编译发布。\n"
            f"不翻的条目加进 i18n/skip.json。\n")
    lines = [head]
    if n:
        lines += ['  ' + json.dumps(s, ensure_ascii=False) + "," for s in missing]
    text = "\n".join(lines) + "\n"
    try:
        OUT.write_text(text, encoding="utf-8")
    except Exception as e:
        print(f"warning: could not write {OUT}: {e}", file=sys.stderr)
    print(f"未翻译 {n} 条 → {OUT}")
    for s in missing:
        print("  " + json.dumps(s, ensure_ascii=False))
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        md = [f"## 未翻译文案：{n} 条", ""]
        md += [f"- `{s}`" for s in missing] if n else ["全部界面文案都有译文。"]
        md += ["", "翻译方法：编辑 `i18n/Language.zh-CN.json` 提交即可触发重建；不想翻的加进 `i18n/skip.json`。"]
        try:
            with open(summary, "a", encoding="utf-8") as f:
                f.write("\n".join(md) + "\n")
        except Exception as e:
            print(f"warning: could not append step summary: {e}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
