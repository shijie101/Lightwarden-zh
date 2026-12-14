import os
"""Wrap the label/text argument of bare ImGui calls in Tr.T(...), idempotently.

Re-runnable after the author updates the plugin: already-wrapped calls are left alone.
Usage:  python wrap.py --dry     (report only)
        python wrap.py --apply   (edit files)
"""
import sys, pathlib, json
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = pathlib.Path(os.environ.get("LW_SRC") or ".")

# call -> (arg index that holds the visible text, how many leading args to show)
TARGETS = {
    "ImGui.TextDisabled": [0],
    "ImGui.TextUnformatted": [0],
    "ImGui.TextWrapped": [0],
    "ImGui.TextColored": [1],
    "ImGui.Text": [0],
    "ImGui.Button": [0],
    "ImGui.SmallButton": [0],
    "ImGui.Selectable": [0],
    "ImGui.RadioButton": [0],
    "ImGui.BeginTabItem": [0],
    "ImGui.TableSetupColumn": [0],
    "ImGui.BulletText": [0],
    "ImGui.MenuItem": [0],
    "ImGui.BeginMenu": [0],
    "ImGui.SeparatorText": [0],
    "ImGui.SetTooltip": [0],
    "ImGui.TextLink": [0],
    "ImGui.TextLinkOpenURL": [0],
    "ImGui.LabelText": [0, 1],
    "ImGui.InputText": [0],
    "ImGui.InputFloat": [0],
    "ImGui.InputInt": [0],
    "ImGui.TreeNode": [0],
    "ImGui.TreeNodeEx": [0],
    "ImGui.CollapsingHeader": [0],
    "ImGui.Combo": [0],
    "ImGui.BeginCombo": [0],
    "ImGui.Checkbox": [0],
}
# Never wrap: these are IDs / internal keys
SKIP_IF_PREFIX = ("##", "###")


def str_flags(text, i):
    """Modifiers of a string literal whose opening quote is at i -> (verbatim, interpolated)."""
    verbatim = interp = False
    j = i - 1
    while j >= 0 and text[j] in "$@":
        if text[j] == "$":
            interp = True
        else:
            verbatim = True
        j -= 1
    return verbatim, interp


def find_calls(text, name):
    """Yield indices of '(' for every code (non-string, non-comment) occurrence of name(...)."""
    out = []
    i = 0
    n = len(text)
    state = None      # None | '"' | '@' | '$' | '/*' | '//'
    while i < n:
        c = text[i]
        if state is None:
            if text.startswith("//", i):
                j = text.find("\n", i)
                i = n if j < 0 else j
                continue
            if text.startswith("/*", i):
                j = text.find("*/", i + 2)
                i = n if j < 0 else j + 2
                continue
            if c == "'":
                i = skip_char(text, i)
                continue
            if c == '"':
                verbatim, interp = str_flags(text, i)
                i = skip_string(text, i, verbatim, interp)
                continue
            if text.startswith(name, i) and (i == 0 or not (text[i - 1].isalnum() or text[i - 1] == "_")):
                j = i + len(name)
                k = j
                while k < n and text[k] in " \t\r\n":
                    k += 1
                if k < n and text[k] == "(":
                    out.append(k)
            i += 1
        else:
            i += 1
    return out


def skip_string(text, i, verbatim, interp):
    """Index just past the string literal whose opening quote is at i.

    Verbatim strings escape quotes by doubling (""); interpolated strings carry code
    inside {...}, where nested quoted strings must be skipped rather than ending the literal.
    """
    n = len(text)
    j = i + 1
    depth = 0
    while j < n:
        c = text[j]
        if c == "\\" and not verbatim:
            j += 2
            continue
        if verbatim and depth == 0 and c == '"':
            if j + 1 < n and text[j + 1] == '"':
                j += 2
                continue
            return j + 1
        if interp:
            if text.startswith("{{", j) or text.startswith("}}", j):
                j += 2
                continue
            if c == "{":
                depth += 1
                j += 1
                continue
            if c == "}" and depth > 0:
                depth -= 1
                j += 1
                continue
            if depth > 0:
                if c == '"':
                    j = skip_string(text, j, False, False)
                    continue
                if c == "'":
                    j = skip_char(text, j)
                    continue
        if depth == 0 and c == '"' and not verbatim:
            return j + 1
        if c == "\n" and not verbatim:
            return j + 1
        j += 1
    return n


def skip_char(text, i):
    j = i + 1
    n = len(text)
    while j < n:
        if text[j] == "\\":
            j += 2
            continue
        if text[j] == "'":
            return j + 1
        j += 1
    return n


def parse_args(text, i_open):
    """Return [(start, end)] of the top-level arguments inside text[i_open] == '('."""
    n = len(text)
    i = i_open + 1
    depth = 0
    cur = i
    out = []
    while i < n:
        c = text[i]
        if text.startswith("//", i):
            j = text.find("\n", i)
            i = n if j < 0 else j
            continue
        if text.startswith("/*", i):
            j = text.find("*/", i + 2)
            i = n if j < 0 else j + 2
            continue
        if c == "'":
            i = skip_char(text, i)
            continue
        if c == '"':
            verbatim, interp = str_flags(text, i)
            i = skip_string(text, i, verbatim, interp)
            continue
        if c in "([{":
            depth += 1
        elif c in ")]}":
            if depth == 0:
                out.append((cur, i))
                return out
            depth -= 1
        elif c == "," and depth == 0:
            out.append((cur, i))
            cur = i + 1
        i += 1
    return out


def main():
    apply = "--apply" in sys.argv
    files = sorted(p for p in ROOT.rglob("*.cs") if "\\obj\\" not in str(p) and "\\bin\\" not in str(p))
    stats = {"wrapped": 0, "already": 0, "interp": 0, "nonstring": 0, "id": 0, "files": 0}
    manual = []
    for path in files:
        if path.name in ("Tr.cs", "Ui.cs"):
            continue
        text = path.read_text(encoding="utf-8")
        edits = []
        for name, idxs in TARGETS.items():
            for i_open in find_calls(text, name):
                args = parse_args(text, i_open)
                for idx in idxs:
                    if idx >= len(args):
                        continue
                    a, b = args[idx]
                    raw = text[a:b]
                    core = raw.strip()
                    if not core:
                        continue
                    lead = len(raw) - len(raw.lstrip())
                    a += lead
                    if core.startswith("Tr.T("):
                        stats["already"] += 1
                        continue
                    if core.startswith("$"):
                        stats["interp"] += 1
                        manual.append((str(path.relative_to(ROOT)), text[:a].count("\n") + 1, core[:70]))
                        continue
                    if core.startswith(("##", "###")):
                        stats["id"] += 1
                        continue
                    if not (core.startswith('"') or core.startswith('@"') or core.startswith('(')
                            or core[0].isalpha() or core[0] == "_" or core.startswith('"')
                            or core.startswith('System.') or core.startswith('"')):
                        stats["nonstring"] += 1
                        continue
                    edits.append((a, b, "Tr.T(" + core + ")"))
                    stats["wrapped"] += 1
        if edits:
            stats["files"] += 1
            if apply:
                for a, b, rep in sorted(edits, key=lambda e: -e[0]):
                    text = text[:a] + rep + text[b:]
                path.write_text(text, encoding="utf-8")
        # dedupe identical wrap edits per call
    print(json.dumps(stats, ensure_ascii=False, indent=1))
    if manual:
        print(f"\n插值串（需人工处理）共 {len(manual)} 处，前 25 条：")
        for f, ln, s in manual[:25]:
            print(f"  {f}:{ln}  {s}")


if __name__ == "__main__":
    main()
