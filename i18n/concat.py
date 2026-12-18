import os
"""Turn mixed concatenated UI text into Tr.F templates so every piece can be translated.

A call such as  Ui.Tip("Cost: " + cost + ".")  becomes
Tr.F("Cost: {0}.", Tr.A(cost)), whose template is a normal dictionary key while
the runtime value is translated on its own when it is a string.

Runs after wrap.py and interp.py. Idempotent: converted expressions are left alone.
Usage: python concat.py --dry | --apply
"""
import sys, json, pathlib
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import wrap, interp

ROOT = pathlib.Path(os.environ.get("LW_SRC") or ".")

# (call name, argument index) whose string is shown to the player
TARGETS = dict(wrap.TARGETS)
for k, v in interp.UI_TARGETS.items():
    TARGETS.setdefault(k, v)
TARGETS["Ui.Heading"] = [0, 1]
TARGETS["Ui.Warn"] = [0]
TARGETS["Ui.Tip"] = [0]
EXTRA_PARAMS = ("params object[] args",)


def _skip_ws(s, i):
    n = len(s)
    while i < n and s[i].isspace():
        i += 1
    return i


def _matching(s, i_open):
    """Index of the bracket closing the one at i_open, or -1."""
    pairs = {"(": ")", "[": "]", "{": "}"}
    if i_open >= len(s) or s[i_open] not in pairs:
        return -1
    stack = []
    i = i_open
    while i < len(s):
        c = s[i]
        if c == '"':
            verbatim, interp_ = wrap.str_flags(s, i)
            i = wrap.skip_string(s, i, verbatim, interp_)
            continue
        if c == "'":
            i = wrap.skip_char(s, i)
            continue
        if c in pairs:
            stack.append(pairs[c])
            i += 1
            continue
        if c in ")]}":
            if not stack or stack[-1] != c:
                return -1
            stack.pop()
            if not stack:
                return i
            i += 1
            continue
        i += 1
    return -1


def is_whole_call(s, name):
    if not s.startswith(name + "("):
        return False
    k = _matching(s, len(name))
    return k == len(s) - 1


def strip_parens(s):
    if len(s) >= 2 and s[0] == "(" and _matching(s, 0) == len(s) - 1:
        return s[1:-1]
    return None


def literal_info(s):
    """For a string literal occupying the whole s: (kind, verbatim, body, end)."""
    s = s.strip()
    if not s:
        return None
    for pre, q, verbatim, interp_, kind in (('@$"', 2, True, True, "interp"),
                                             ('$@"', 2, True, True, "interp"),
                                             ('$"', 1, False, True, "interp"),
                                             ('@"', 1, True, False, "lit"),
                                             ('"', 0, False, False, "lit")):
        if s.startswith(pre):
            end = wrap.skip_string(s, q, verbatim, interp_)
            if end != len(s.rstrip()):
                return None
            return kind, verbatim, s[q + 1:end - 1], end
    return None


def plain_literal(s):
    info = literal_info(s)
    if info and info[0] == "lit":
        return info
    return None


def interp_literal(s):
    info = literal_info(s)
    if info and info[0] == "interp":
        return info
    return None


def escape_regular(text):
    out = []
    for c in text:
        if c == "\\":
            out.append("\\\\")
        elif c == '"':
            out.append('\\"')
        elif c == "\n":
            out.append("\\n")
        elif c == "\r":
            out.append("\\r")
        elif c == "\t":
            out.append("\\t")
        elif c == "\0":
            out.append("\\0")
        else:
            out.append(c)
    return "".join(out)


def decode_lit(verbatim, body):
    if verbatim:
        return body.replace('""', '"')
    out = []
    i = 0
    n = len(body)
    while i < n:
        c = body[i]
        if c == "\\" and i + 1 < n:
            nxt = body[i + 1]
            if nxt == "n":
                out.append("\n")
                i += 2
            elif nxt == "t":
                out.append("\t")
                i += 2
            elif nxt == "r":
                out.append("\r")
                i += 2
            elif nxt == "0":
                out.append("\0")
                i += 2
            elif nxt in '\\"':
                out.append(nxt)
                i += 2
            else:
                out.append(c + nxt)
                i += 2
            continue
        out.append(c)
        i += 1
    return "".join(out)


def template_body(src):
    """C# regular-literal body for the text of a plain literal, with braces doubled."""
    kind, verbatim, body, _ = plain_literal(src)
    if verbatim:
        body = escape_regular(decode_lit(True, body))
    return body.replace("{", "{{").replace("}", "}}")


def split_top(s, sep):
    """Split s at top-level occurrences of sep -> [(start, end)]."""
    out = []
    depth = 0
    i = 0
    n = len(s)
    start = 0
    while i < n:
        c = s[i]
        if c == '"':
            verbatim, interp_ = wrap.str_flags(s, i)
            i = wrap.skip_string(s, i, verbatim, interp_)
            continue
        if c == "'":
            i = wrap.skip_char(s, i)
            continue
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif depth == 0 and c == sep:
            if sep in "+-" and ((i > 0 and s[i - 1] == sep) or (i + 1 < n and s[i + 1] == sep)):
                i += 1
                continue
            out.append((start, i))
            start = i + 1
        i += 1
    out.append((start, len(s)))
    return out


def parts_of(s):
    return [(s[a:b].strip(), a, b) for a, b in split_top(s, "+")]


def find_ternary(s):
    """(cond, then, else) for the outermost top-level conditional, or None."""
    n = len(s)
    i = 0
    depth = 0
    qpos = -1
    while i < n:
        c = s[i]
        if c == '"':
            verbatim, interp_ = wrap.str_flags(s, i)
            i = wrap.skip_string(s, i, verbatim, interp_)
            continue
        if c == "'":
            i = wrap.skip_char(s, i)
            continue
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif depth == 0 and c == "?":
            nxt = s[i + 1] if i + 1 < n else ""
            prv = s[i - 1] if i > 0 else ""
            if nxt in ".[?" or prv == "?":
                i += 1
                continue
            qpos = i
            break
        i += 1
    if qpos < 0:
        return None
    i = qpos + 1
    depth = 0
    qdepth = 1
    colon = -1
    while i < n:
        c = s[i]
        if c == '"':
            verbatim, interp_ = wrap.str_flags(s, i)
            i = wrap.skip_string(s, i, verbatim, interp_)
            continue
        if c == "'":
            i = wrap.skip_char(s, i)
            continue
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif depth == 0:
            if c == "?":
                nxt = s[i + 1] if i + 1 < n else ""
                if nxt not in ".[?":
                    qdepth += 1
            elif c == ":":
                qdepth -= 1
                if qdepth == 0:
                    colon = i
                    break
        i += 1
    if colon < 0:
        return None
    return s[:qpos], s[qpos + 1:colon], s[colon + 1:]


def _word_at(s, i, word):
    if not s.startswith(word, i):
        return False
    if i > 0 and (s[i - 1].isalnum() or s[i - 1] == "_"):
        return False
    j = i + len(word)
    return j >= len(s) or not (s[j].isalnum() or s[j] == "_")


def find_switch(s):
    """(governing, arms_text) for the outermost 'expr switch { ... }', or None."""
    n = len(s)
    i = 0
    depth = 0
    while i < n:
        c = s[i]
        if c == '"':
            verbatim, interp_ = wrap.str_flags(s, i)
            i = wrap.skip_string(s, i, verbatim, interp_)
            continue
        if c == "'":
            i = wrap.skip_char(s, i)
            continue
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif depth == 0 and _word_at(s, i, "switch"):
            j = i + 6
            nxt = s[j] if j < n else ""
            if nxt.isalnum() or nxt == "_":
                i += 1
                continue
            j = _skip_ws(s, j)
            if j < n and s[j] == "{":
                close = _matching(s, j)
                if close > 0:
                    return s[:i].rstrip(), s[j + 1:close]
        i += 1
    return None


def split_arms(body):
    """Split switch-expression arms at top-level commas -> [(pattern, value)] pairs."""
    parts = [body[a:b].strip() for a, b in split_top(body, ",")]
    arms = []
    for p in parts:
        if not p:
            continue
        arrow = -1
        depth = 0
        i = 0
        while i < len(p) - 1:
            c = p[i]
            if c == '"':
                verbatim, interp_ = wrap.str_flags(p, i)
                i = wrap.skip_string(p, i, verbatim, interp_)
                continue
            if c == "'":
                i = wrap.skip_char(p, i)
                continue
            if c in "([{":
                depth += 1
            elif c in ")]}":
                depth -= 1
            elif depth == 0 and p[i:i + 2] == "=>":
                arrow = i
                break
            i += 1
        if arrow < 0:
            arms.append((None, p))
        else:
            arms.append((p[:arrow].strip(), p[arrow + 2:].strip()))
    return arms


def interp_template(lit):
    """Interpolated literal -> (template body, [arg exprs]) or None if it cannot be mapped."""
    info = interp_literal(lit)
    if not info:
        return None
    _, verbatim, body, end = info
    if verbatim:
        return None
    out = []
    args = []
    i = 0
    n = len(body)
    while i < n:
        c = body[i]
        if c == "\\":
            out.append(body[i:i + 2])
            i += 2
            continue
        if c == "{":
            if i + 1 < n and body[i + 1] == "{":
                out.append("{{")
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
                    if d == "}" and depth == 0:
                        break
                    depth -= 1
                j += 1
            if j >= n:
                return None
            expr, align, fmt = interp.split_hole(body[i + 1:j])
            out.append("{" + str(len(args)) + ("," + align if align else "") + (":" + fmt if fmt else "") + "}")
            args.append(expr)
            i = j + 1
            continue
        if c == "}":
            if i + 1 < n and body[i + 1] == "}":
                out.append("}}")
                i += 2
                continue
            return None
        out.append(c)
        i += 1
    return "".join(out), args


def safe_expr(s):
    """True when every human-visible string in s already goes through Tr."""
    s = s.strip()
    if not s:
        return True
    if is_whole_call(s, "Tr.F"):
        return True
    if is_whole_call(s, "Tr.T"):
        inner = s[5:-1].strip()
        if len(parts_of(inner)) > 1:
            return False
        if find_ternary(inner) or find_switch(inner):
            return False
        return True
    inner = strip_parens(s)
    if inner is not None and inner.strip():
        return safe_expr(inner)
    if plain_literal(s):
        return decode_lit(plain_literal(s)[1], plain_literal(s)[2]) == ""
    if interp_literal(s):
        return False
    tern = find_ternary(s)
    if tern:
        return safe_expr(tern[1]) and safe_expr(tern[2])
    sw = find_switch(s)
    if sw:
        arms = split_arms(sw[1])
        return all(p is None or safe_expr(v) for p, v in arms)
    parts = parts_of(s)
    if len(parts) > 1:
        return all(safe_expr(p[0]) for p in parts)
    return False


def needs_work(s):
    """True when a text argument holds pieces that still bypass Tr.T."""
    s = s.strip()
    if not s or is_whole_call(s, "Tr.F"):
        return False
    if is_whole_call(s, "Tr.T"):
        return needs_work(s[5:-1])
    inner = strip_parens(s)
    if inner is not None and inner.strip():
        return needs_work(inner)
    if plain_literal(s) or interp_literal(s):
        return False
    tern = find_ternary(s)
    if tern:
        return needs_work(tern[1]) or needs_work(tern[2])
    sw = find_switch(s)
    if sw:
        return any(val and needs_work(val) for _, val in split_arms(sw[1]))
    parts = [p[0] for p in parts_of(s)]
    if len(parts) > 1:
        if all(plain_literal(p) or not p for p in parts):
            return False
        return not all(safe_expr(p) for p in parts)
    return False


def conv_arg(op):
    """A runtime value used as a template argument."""
    s = op.strip()
    if safe_expr(s):
        return s
    inner = strip_parens(s)
    if inner is not None and inner.strip():
        if find_ternary(inner) or find_switch(inner) or len(parts_of(inner)) > 1:
            return conv_expr(s)
        return "Tr.A(" + s + ")"
    if (is_whole_call(s, "Tr.T") or is_whole_call(s, "Tr.F") or interp_literal(s)
            or find_ternary(s) or find_switch(s) or len(parts_of(s)) > 1):
        return conv_expr(s)
    return "Tr.A(" + s + ")"


def build_chain(parts):
    """parts: list of stripped top-level '+' operands -> C# expression."""
    for idx, op in enumerate(parts):
        info = plain_literal(op)
        if info and "##" in info[2]:
            _, verbatim, body, _ = info
            if verbatim:
                text = decode_lit(True, body)
                cut = text.find("##")
                prefix_lit = '"' + escape_regular(text[:cut]) + '"'
                tail_src = '"' + escape_regular(text[cut:]) + '"'
            else:
                cut = body.find("##")
                prefix_lit = '"' + body[:cut] + '"'
                tail_src = '"' + body[cut:] + '"'
            vis_parts = list(parts[:idx])
            if prefix_lit != '""':
                vis_parts.append(prefix_lit)
            rest = [p for p in parts[idx + 1:]]
            tail_expr = tail_src + "".join(" + " + p for p in rest)
            if not vis_parts:
                return tail_expr
            if all(safe_expr(p) for p in vis_parts):
                vis = " + ".join(p for p in vis_parts)
            else:
                vis = build_template(vis_parts)
            if not vis:
                return tail_expr
            return vis + " + " + tail_expr
    return build_template(parts)


def build_template(parts):
    body = []
    args = []
    for op in parts:
        o = op.strip()
        if not o:
            continue
        info = plain_literal(o)
        if info:
            body.append(template_body(o))
            continue
        piece = interp_template(o)
        if piece is not None:
            tb, a = piece
            body.append(tb)
            args.extend(a)
            continue
        arg = conv_arg(o)
        body.append("{" + str(len(args)) + "}")
        args.append(arg)
    text = "".join(body)
    if not args:
        return "Tr.T(" + " + ".join(parts) + ")"
    return 'Tr.F("' + text + '", ' + ", ".join(args) + ")"


def conv_expr(s):
    s = s.strip()
    if not s or safe_expr(s):
        return s
    if is_whole_call(s, "Tr.T"):
        return conv_expr(s[5:-1])
    inner = strip_parens(s)
    if inner is not None and inner.strip():
        return "(" + conv_expr(inner) + ")"
    if interp_literal(s):
        try:
            rep, _ = interp.convert(s)
            return rep
        except ValueError:
            return s
    tern = find_ternary(s)
    if tern:
        cond, a, b = tern
        return cond.rstrip() + " ? " + conv_expr(a) + " : " + conv_expr(b)
    parts = [p[0] for p in parts_of(s)]
    if len(parts) > 1:
        return build_chain(parts)
    sw = find_switch(s)
    if sw:
        gov, arms_body = sw
        arms = split_arms(arms_body)
        done = []
        for pat, val in arms:
            if pat is None:
                done.append(val)
            else:
                done.append(pat + " => " + conv_expr(val))
        return gov + " switch { " + ", ".join(done) + " }"
    if plain_literal(s):
        info = plain_literal(s)
        if decode_lit(info[1], info[2]) == "":
            return s
        return "Tr.T(" + s + ")"
    return "Tr.T(" + s + ")"


def main():
    apply = "--apply" in sys.argv
    files = sorted(p for p in ROOT.rglob("*.cs") if "\\obj\\" not in str(p) and "\\bin\\" not in str(p))
    done = 0
    skipped = []
    for path in files:
        if path.name in ("Tr.cs", "Ui.cs"):
            continue
        text = path.read_text(encoding="utf-8")
        edits = []
        for name, idxs in TARGETS.items():
            for i_open in wrap.find_calls(text, name):
                args = wrap.parse_args(text, i_open)
                for idx in idxs:
                    if idx >= len(args):
                        continue
                    a, b = args[idx]
                    raw = text[a:b]
                    core = raw.strip()
                    if not core or not needs_work(core):
                        continue
                    try:
                        rep = conv_expr(core)
                    except Exception as ex:  # never break the build over one odd site
                        skipped.append((str(path.relative_to(ROOT)), text[:a].count("\n") + 1, core[:80], repr(ex)))
                        continue
                    rep = rep.strip()
                    if rep == core:
                        continue
                    lead = len(raw) - len(raw.lstrip())
                    trail = len(raw) - len(raw.rstrip())
                    a2 = a + lead
                    b2 = b - trail
                    edits.append((a2, b2, rep))
                    done += 1
        if edits and apply:
            for a, b, rep in sorted(edits, key=lambda e: -e[0]):
                text = text[:a] + rep + text[b:]
            path.write_text(text, encoding="utf-8")
    print(json.dumps({"converted": done, "skipped": len(skipped)}, ensure_ascii=False, indent=1))
    for f, ln, s, why in skipped[:40]:
        print(f"  SKIP {f}:{ln} [{why}] {s}")


if __name__ == "__main__":
    main()
