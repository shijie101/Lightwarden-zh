"""Re-apply the Chinese-language patch to a fresh copy of the author's source.

Idempotent: running it on an already-patched tree changes nothing.
Steps: Tr.cs in place -> Ui.cs wrappers -> Plugin.cs hooks -> wrap.py -> interp.py -> concat.py

  python apply_patch.py            # patch the source tree
  python apply_patch.py --check    # report only

Source tree: LW_SRC env var, else the local working copy.
"""
import os, sys, shutil, pathlib, subprocess
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import wrap

ROOT = pathlib.Path(os.environ.get("LW_SRC") or ".")
HERE = pathlib.Path(__file__).resolve().parent

UI_INSERTS = [
    # (method signature fragment, lines to put right after the opening brace)
    ("public static void Tip(string text)", ["text = Tr.T(text);"], "if (string.IsNullOrEmpty(text)) return;"),
    ("public static bool Checkbox(string label, ref bool v)", ["label = Tr.T(label);"], None),
    ("public static bool SliderFloat(string label", ["label = Tr.T(label);"], None),
    ("public static bool SliderInt(string label", ["label = Tr.T(label);"], None),
    ("public static bool Combo(string label, ref int current, string[] items", ["label = Tr.T(label);", "items = Tr.Arr(items);"], None),
    ("public static bool Combo(string label, ref int current, string itemsSeparatedByZeros", ["label = Tr.T(label);", "itemsSeparatedByZeros = Tr.Rows(itemsSeparatedByZeros);"], None),
    ("public static bool BeginCombo(string label", ["label = Tr.T(label);", "previewValue = Tr.T(previewValue);"], None),
    ("public static bool CollapsingHeader(string label", ["label = Tr.T(label);"], None),
    ("public static bool TreeNode(string label)", ["label = Tr.T(label);"], None),
    ("public static bool TreeNodeEx(string label", ["label = Tr.T(label);"], None),
    ("public static void Warn(string text)", ["text = Tr.T(text);"], None),
    ("public static void Heading(string text, string? tip = null)", ["text = Tr.T(text);", "if (tip != null) tip = Tr.T(tip);"], None),
]

PLUGIN_INSERTS = [
    ("public Plugin()", ["Tr.Init();"], None),
]


def patch_methods(text, inserts):
    """Insert lines into a method body, once."""
    added = 0
    for sig, lines, after in inserts:
        at = text.find(sig)
        if at < 0:
            print(f"  !! signature not found, look by hand: {sig}")
            continue
        brace = text.find("{", text.find(")", at, text.find("\n", at) + 400))
        if brace < 0:
            print(f"  !! no body found for {sig}")
            continue
        line_start = text.rfind("\n", 0, brace) + 1
        body_start = text.find("\n", brace) + 1
        window = text[body_start:body_start + 1500]
        if all(("Tr." in window and l.strip() in window) for l in lines):
            continue
        insert_at = body_start
        if after:
            j = text.find(after, body_start, body_start + 1500)
            if j >= 0:
                insert_at = text.find("\n", j) + 1
        indent = " " * (len(text[line_start:brace]) - len(text[line_start:brace].lstrip()))
        block = "".join(f"{indent}    {l}\n" for l in lines)
        text = text[:insert_at] + block + text[insert_at:]
        added += len(lines)
    return text, added


def main():
    check = "--check" in sys.argv
    changed = 0

    tr_src = HERE / "Tr.cs"
    tr_dst = ROOT / "Tr.cs"
    if not tr_dst.exists() or tr_dst.read_text(encoding="utf-8") != tr_src.read_text(encoding="utf-8"):
        if not check:
            shutil.copyfile(tr_src, tr_dst)
        changed += 1
        print("  Tr.cs " + ("out of date" if tr_dst.exists() else "missing") + " -> copied")

    ui = ROOT / "Ui.cs"
    text = ui.read_text(encoding="utf-8")
    new, n = patch_methods(text, UI_INSERTS)
    if n:
        changed += 1
        print(f"  Ui.cs: inserted {n} line(s)")
        if not check:
            ui.write_text(new, encoding="utf-8")

    for name in ("Plugin.cs",):
        p = ROOT / name
        text = p.read_text(encoding="utf-8")
        new, n = patch_methods(text, PLUGIN_INSERTS)
        if "Ui.SeekTick();" in new and "Tr.Tick();" not in new:
            new = new.replace("Ui.SeekTick();", "Tr.Tick();\n            Ui.SeekTick();", 1)
            n += 1
            print("  Plugin.cs: inserted Tr.Tick()")
        if n:
            changed += 1
            print(f"  {name}: inserted {n} line(s)")
            if not check:
                p.write_text(new, encoding="utf-8")

    for script, flag in (("wrap.py", "--apply"), ("interp.py", "--apply"), ("concat.py", "--apply")):
        r = subprocess.run([sys.executable, str(HERE / script), flag],
                           capture_output=True, text=True, encoding="utf-8")
        print(f"  {script}: {r.stdout.strip() or r.stderr.strip()[:200]}")
        if r.returncode != 0:
            sys.exit(f"  {script} failed (exit {r.returncode})\n{r.stderr.strip()[-1500:]}")

    print("已是最新。" if not changed else f"补丁写入完成（{changed} 个文件有改动）。")


if __name__ == "__main__":
    main()
