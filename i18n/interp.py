import os
"""Turn interpolated UI strings into Tr.F("template {0}", args) so they can be looked up.

Runs after wrap.py. Idempotent: Tr.F(...) calls are left alone.
Usage: python interp.py --dry | --apply
"""
import sys, json, pathlib
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import wrap

ROOT = pathlib.Path(os.environ.get("LW_SRC") or ".")

# Text-taking calls whose label/message argument may be an interpolated string.
UI_TARGETS = {
    "Ui.Tip": [0], "Ui.Warn": [0], "Ui.Heading": [0, 1], "Ui.Checkbox": [0],
    "Ui.SliderFloat": [0], "Ui.SliderInt": [0], "Ui.CollapsingHeader": [0],
    "Ui.TreeNode": [0], "Ui.TreeNodeEx": [0], "Ui.Combo": [0], "Ui.BeginCombo": [0],
}
ALL = dict(wrap.TARGETS)
for k, v in UI_TARGETS.items():
    ALL[k] = v


def interp_literal(core):
    """('$"..."' | '$@"..."' | '@$"..."') -> (verbatim, body) or None."""
    for pre, verbatim in (('@$"', True), ('$@"', True), ('$"', False)):
        if core.startswith(pre):
            body_start = len(pre)
            end = wrap.skip_string(core, body_start - 1, verbatim, interp=True)
            return verbatim, core[body_start:end - 1], end
    return None


def split_hole(hole):
    """Split 'expr[,align][:fmt]' at top-level."""
    n = len(hole)
    i = 0
    depth = 0
    cut = None
    colon = None
    while i < n:
        c = hole[i]
        if c == '"':
            i = wrap.skip_string(hole, i, False, False)
            continue
        if c == "'":
            i = wrap.skip_char(hole, i)
            continue
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif depth == 0 and c == ',' and cut is None and colon is None:
            cut = i
        elif depth == 0 and c == ':' and colon is None:
            colon = i
        i += 1
    expr_end = cut if cut is not None else (colon if colon is not None else n)
    expr = hole[:expr_end].strip()
    align = ""
    fmt = ""
    if cut is not None:
        rest = hole[cut + 1:]
        if colon is not None and colon > cut:
            align = hole[cut + 1:colon].strip()
            fmt = hole[colon + 1:]
        else:
            align = rest.strip()
    elif colon is not None:
        fmt = hole[colon + 1:]
    return expr, align, fmt


def convert(lit):
    """Return (replacement, n_args) or raise ValueError."""
    got = interp_literal(lit)
    if got is None:
        raise ValueError("not an interpolated string")
    verbatim, body, end = got
    if end != len(lit.rstrip()):
        raise ValueError("trailing text after the string")
    out = []
    args = []
    i = 0
    n = len(body)
    while i < n:
        c = body[i]
        if verbatim and c == '"':
            if i + 1 < n and body[i + 1] == '"':
                out.append('\\"')
                i += 2
                continue
            raise ValueError("stray quote")
        if not verbatim and c == '\\':
            out.append(body[i:i + 2])
            i += 2
            continue
        if c == '{':
            if i + 1 < n and body[i + 1] == '{':
                out.append('{{')
                i += 2
                continue
            depth = 0
            j = i + 1
            while j < n:
                d = body[j]
                if d == '"':
                    j = wrap.skip_string(body, j, False, False)
                    continue
                if d == "'":
                    j = wrap.skip_char(body, j)
                    continue
                if d in "([{":
                    depth += 1
                elif d in ")]}":
                    if d == '}' and depth == 0:
                        break
                    depth -= 1
                j += 1
            expr, align, fmt = split_hole(body[i + 1:j])
            out.append('{%d%s%s}' % (len(args), ',' + align if align else '', ':' + fmt if fmt else ''))
            args.append(expr)
            i = j + 1
            continue
        if c == '}':
            if i + 1 < n and body[i + 1] == '}':
                out.append('}}')
                i += 2
                continue
            raise ValueError("stray close brace")
        if verbatim and c == '\\':
            out.append('\\\\')
            i += 1
            continue
        if not verbatim and c == '"':
            raise ValueError("stray quote")
        out.append(c)
        i += 1
    template = "".join(out)
    if args:
        return 'Tr.F("' + template + '", ' + ", ".join(args) + ')', len(args)
    return 'Tr.T("' + template + '")', 0


def span_top(expr, sep):
    """Split expr at depth-0 occurrences of sep ('+' or '?' or ':')."""
    out, depth, i, start = [], 0, 0, 0
    while i < len(expr):
        c = expr[i]
        if c == '"':
            i = wrap.skip_string(expr, i, i > 0 and expr[i - 1] == '@', False)
            continue
        if c == "'":
            i = wrap.skip_char(expr, i)
            continue
        if c in "([{":
            depth += 1
            i += 1
            continue
        if c in ")]}":
            depth -= 1
            i += 1
            continue
        if depth == 0 and c == sep:
            if sep == '?' and i + 1 < len(expr) and expr[i + 1] == '?':
                i += 2
                continue
            out.append((start, i))
            start = i + 1
        i += 1
    out.append((start, len(expr)))
    return out


def conv_operand(op):
    """Convert one operand of a '+' chain; None means leave it alone."""
    s = op.strip()
    if not s:
        return None
    if s.startswith('$"') or s.startswith('$@"') or s.startswith('@$"'):
        try:
            return convert(s)[0]
        except ValueError:
            return None
    if s.startswith('(') and s.endswith(')') and '?' in s:
        inner = s[1:-1]
        q = span_top(inner, '?')
        if len(q) >= 2:
            cond = inner[:q[0][1]]
            rest = inner[q[0][1] + 1:]
            c = span_top(rest, ':')
            if len(c) >= 2:
                a = rest[:c[0][1]]
                b = rest[c[0][1] + 1:]
                return '(' + cond.strip() + ' ? ' + (conv_operand(a) or a.strip()) \
                       + ' : ' + (conv_operand(b) or b.strip()) + ')'
        return None
    if s.startswith('"') or s.startswith('@"'):
        return None if s in ('""', '@""') else 'Tr.T(' + s + ')'
    return None


def convert_chain(core):
    """'$"a{x}" + (c ? "b" : "")' -> 'Tr.F("a{0}", x) + (c ? Tr.T("b") : "")'."""
    parts = span_top(core, '+')
    if len(parts) < 2:
        return None
    reps = []
    for a, b in parts:
        op = core[a:b]
        reps.append(conv_operand(op) or op.strip())
    return ' + '.join(reps)


def main():
    apply = "--apply" in sys.argv
    files = sorted(p for p in ROOT.rglob("*.cs") if "\\obj\\" not in str(p) and "\\bin\\" not in str(p))
    done = 0
    chains = 0
    skipped = []
    for path in files:
        if path.name == "Tr.cs":
            continue
        text = path.read_text(encoding="utf-8")
        edits = []
        for name, idxs in ALL.items():
            for i_open in wrap.find_calls(text, name):
                args = wrap.parse_args(text, i_open)
                for idx in idxs:
                    if idx >= len(args):
                        continue
                    a, b = args[idx]
                    raw = text[a:b]
                    core = raw.strip()
                    if not core.startswith('$') and not core.startswith('@$'):
                        continue
                    lead = len(raw) - len(raw.lstrip())
                    a += lead
                    try:
                        rep, _ = convert(core)
                    except ValueError as ex:
                        rep = convert_chain(core)
                        if rep is None:
                            skipped.append((str(path.relative_to(ROOT)), text[:a].count("\n") + 1, core[:80], str(ex)))
                            continue
                        chains += 1
                    edits.append((a, b, rep))
                    done += 1
        if edits and apply:
            for a, b, rep in sorted(edits, key=lambda e: -e[0]):
                text = text[:a] + rep + text[b:]
            path.write_text(text, encoding="utf-8")
    print(json.dumps({"converted": done, "chains": chains, "skipped": len(skipped)}, ensure_ascii=False, indent=1))
    for f, ln, s, why in skipped[:40]:
        print(f"  SKIP {f}:{ln} [{why}] {s}")


if __name__ == "__main__":
    main()
