import os
"""Collect every string literal the plugin could show, from the patched source.

Keys are the visible part only (before ##), so they match Tr.T's lookup.
Writes strings.json: {"items":[{"en":..., "n":count}, ...], "total":N}
"""
import json, pathlib, re
import wrap

ROOT = pathlib.Path(os.environ.get("LW_SRC") or ".")
HERE = pathlib.Path(__file__).resolve().parent
OUT = pathlib.Path(os.environ.get("LW_OUT") or (HERE / "strings.json"))


def literals(text):
    n = len(text)
    i = 0
    out = []
    while i < n:
        if text.startswith("//", i):
            j = text.find("\n", i)
            i = n if j < 0 else j
            continue
        if text.startswith("/*", i):
            j = text.find("*/", i + 2)
            i = n if j < 0 else j + 2
            continue
        if text.startswith("#if", i) or text.startswith("#region", i) or text.startswith("#else", i) \
                or text.startswith("#endif", i) or text.startswith("#pragma", i):
            j = text.find("\n", i)
            i = n if j < 0 else j
            continue
        c = text[i]
        if c == "'":
            i = wrap.skip_char(text, i)
            continue
        if c == '"':
            verbatim, interp = wrap.str_flags(text, i)
            if text.startswith('"""', i):
                j = text.find('"""', i + 3)
                j = n if j < 0 else j + 3
                out.append((False, text[i + 3:j - 3], i, j))
                i = j
                continue
            start = i
            end = wrap.skip_string(text, i, verbatim, interp)
            body = text[start + 1:end - 1]
            out.append((interp, body, start, end))
            i = end
            continue
        i += 1
    return out


def body_to_text(interp, body):
    """Best-effort plain text of a string literal body."""
    if interp:
        return None
    out = []
    i = 0
    n = len(body)
    while i < n:
        c = body[i]
        if c == '\\' and i + 1 < n:
            nxt = body[i + 1]
            out.append({'n': '\n', 't': '\t', '"': '"', '\\': '\\', 'r': '', '0': ''}.get(nxt, nxt))
            i += 2
            continue
        out.append(c)
        i += 1
    return "".join(out)


def _decode_literal(verbatim, interp, body):
    if verbatim:
        return body.replace('""', '"')
    return body_to_text(interp, body)


def _gap_is_join(gap):
    """True when the text between two literals is only whitespace/comments and one '+'."""
    out = []
    i, n = 0, len(gap)
    while i < n:
        if gap.startswith("//", i):
            j = gap.find("\n", i)
            i = n if j < 0 else j
            continue
        if gap.startswith("/*", i):
            j = gap.find("*/", i)
            i = n if j < 0 else j + 2
            continue
        if not gap[i].isspace():
            out.append(gap[i])
        i += 1
    return "".join(out) == "+"


def _next_code_char(text, i):
    n = len(text)
    while i < n:
        if text.startswith("//", i):
            j = text.find("\n", i)
            i = n if j < 0 else j + 1
            continue
        if text.startswith("/*", i):
            j = text.find("*/", i)
            i = n if j < 0 else j + 2
            continue
        if text[i].isspace():
            i += 1
            continue
        return text[i]
    return ""


def _prev_code_char(text, i):
    while i >= 0:
        c = text[i]
        if c.isspace() or c == "(":
            i -= 1
            continue
        return c
    return ""


def keep_chain(s):
    """A whole paragraph the compiler joins from literals with '+': keep whatever reads as prose."""
    if len(s) > 4000 or not re.search(r"[a-z]{3,}", s):
        return False   # no word at all: a hex dump or a bare value
    if s.startswith(SKIP_PREFIX) or s.startswith("Lightwarden:"):
        return False
    if HEXBYTES.match(s.strip()):
        return False
    return True


ASCII_LETTER = re.compile(r"[A-Za-z]")
SKIP_PREFIX = ("http://", "https://", "file://", "#", "//")
EXT = re.compile(r"\.(dll|json|ini|fx|png|jpe?g|ttf|otf|exe|log|csv|txt|ini|dat|addon64|lua|yml|yaml|shpk|mdl|tera|mtrl|dds|bmp|exr|lwpreset|asi|cube|scd|bin|fxh)$", re.I)
FMT = re.compile(r"^%[-+ 0#]*[\d.]*[diouxXeEfFgGaAcs]$")
CONST = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
HEXBYTES = re.compile(r"^\s*(?:[0-9A-F?]{2}\s+){3,}[0-9A-F?]{0,2}\s*$")
camel = re.compile(r"^([a-z]+\w*[A-Z]\w*|[A-Z][a-z]+\w*[A-Z]\w*)$")
SHOUT = re.compile(r"^[A-Z][A-Z0-9_]{3,}$")
# no whitespace, yet punctuation/symbols that prose or a button label would not carry
CODEY = re.compile(r"[{}()'\"+?;=<>|]")
PATHISH = re.compile(r"^[/\\][\w./\\-]*$")
UNDERSCORE_ID = re.compile(r"^\w+_\w[\w_]*$")
HEXISH = re.compile(r"^[0-9a-fA-Fx]+$")
DIGIT_ID = re.compile(r"^[A-Za-z]+\d+$")
DATEFMT = re.compile(r"^[yMdHms][yMdHms\-/:. ]+$")
UNIT_FMT = re.compile(r"^(?:\d+(?:\.\d+)?\s*[a-zA-Z%]+|[a-zA-Z%]+\s*\d+)$")
PLACEHOLDER = re.compile(r"\{\d+(?:[,:][^}]*)?\}")
SPLICE = re.compile(r"(\s\+\s|\s\?\s|string\.Format\(|\{\w+\.\w+\}|[{(][}?]|\bReportThis\b)")
PCT_FMT = re.compile(r"%[-+ 0#]*[\d.]*[diouxXeEfFgGaAcs]")


def keep(s):
    has_ph = bool(PLACEHOLDER.search(s))
    if len(s) > (4000 if has_ph else 300):
        return False
    if s != s.rstrip() and not (has_ph or re.search(r"[a-z]{3,}", s)):
        return False   # trailing blank: a fragment concatenated with a value
    if s.endswith(("(", " but", " and", " or", ",")) and not (has_ph or len(s) > 20):
        return False   # dangling fragment of a multi-part sentence
    if HEXBYTES.match(s):
        return False
    if "\\" in s or "://" in s or "=>" in s:
        return False
    if s.startswith("Lightwarden:") or EXT.search(s) or FMT.match(s):
        return False
    if CONST.match(s) and (camel.match(s) or SHOUT.match(s)):
        return False   # LensDirtLook, ShadowMapSun, LW_LENS_DIRT_FILE: keys, never shown
    if not any(c.islower() for c in s) and len(s) <= 12:
        return False   # CONSTANT, LUT, GPose
    if DATEFMT.match(s) and ("yy" in s or "HH" in s or "MM" in s):
        return False
    if PCT_FMT.search(s) and not re.search(r"[A-Za-z]{3,}", PCT_FMT.sub("", s)):
        return False   # "%.0f px", "x %.2f": a unit glued to a format spec, not prose
    if not any(c.isspace() for c in s):
        if has_ph and re.search(r"[A-Za-z]{3,}", PLACEHOLDER.sub("", s)):
            return True    # "Edit{0}": a tagged template rather than an identifier
        if re.fullmatch(r"[A-Za-z][A-Za-z'\-]*[.!?…]+", s):
            return True    # "Running.", "Done!"
        if re.fullmatch(r"\([a-z][a-z '/\-]*\)", s):
            return True    # "(all)", "(none)", "(top)"
        if CODEY.search(s) or PATHISH.match(s) or s[0] in "./\\":
            return False
        if UNDERSCORE_ID.match(s) or HEXISH.match(s) or DIGIT_ID.match(s) or UNIT_FMT.match(s):
            return False
        if "_" in s or "." in s or "/" in s or ":" in s:
            return False   # file names, identifiers, versions
        if len(s) <= 2:
            return False
    else:
        if SPLICE.search(s):
            return False
    if PLACEHOLDER.search(s) and not re.search(r"[A-Za-z]{3,}", PLACEHOLDER.sub("", s)):
        return False   # a bare format template such as "{0} x {1}", not prose
    return True


def _add(seen, cand, chained):
    if not cand or not ASCII_LETTER.search(cand):
        return
    if cand.startswith(SKIP_PREFIX):
        return
    key = cand.split("##", 1)[0]
    if not key or not ASCII_LETTER.search(key):
        return
    if not (keep_chain(key) if chained else keep(key)):
        return
    seen[key] = seen.get(key, 0) + 1


def collect():
    seen = {}
    files = sorted(p for p in ROOT.rglob("*.cs") if "\\obj\\" not in str(p) and "\\bin\\" not in str(p))
    for path in files:
        if path.name == "Tr.cs":
            continue
        text = path.read_text(encoding="utf-8")
        lits = literals(text)
        consumed = set()
        # a run of literals joined by '+' is folded at compile time into one string: the run is the key
        i = 0
        while i < len(lits):
            j = i
            while (j + 1 < len(lits) and not lits[j][0] and not lits[j + 1][0]
                   and _gap_is_join(text[lits[j][3]:lits[j + 1][2]])):
                j += 1
            if j > i:
                group = range(i, j + 1)
                consumed.update(group)
                # a run next to another operand ("x + \"a\" + \"b\"") never reaches Tr.T whole
                if (_prev_code_char(text, lits[i][2] - 1) != "+"
                        and _next_code_char(text, lits[j][3]) != "+"):
                    parts = []
                    for k in group:
                        verbatim, _ = wrap.str_flags(text, lits[k][2])
                        parts.append(_decode_literal(verbatim, lits[k][0], lits[k][1]))
                    joined = "".join(parts)
                    for cand in {joined, joined.strip()}:
                        _add(seen, cand, True)
            i = j + 1
        for idx, (interp, body, start, end) in enumerate(lits):
            if idx in consumed or interp:
                continue
            s = body_to_text(interp, body)
            if not s:
                continue
            # part of a "..." + value expression: Tr.T sees the joined text, never this piece
            if (text[:start].rstrip().endswith("+") or text[end:].lstrip().startswith("+")):
                continue
            # Tr.T looks up the text before ## exactly as written, spaces included,
            # so the raw form is the real key; the trimmed form is kept as a spare.
            for cand in {s, s.strip()}:
                _add(seen, cand, False)
    return seen, len(files)


def main():
    seen, nfiles = collect()
    items = [{"en": k, "n": v} for k, v in sorted(seen.items(), key=lambda kv: (-kv[1], kv[0]))]
    OUT.write_text(json.dumps({"items": items, "total": len(items)}, ensure_ascii=False, indent=1), encoding="utf-8")
    chars = sum(len(k) for k in seen)
    print(json.dumps({"unique": len(items), "chars": chars,
                      "files": nfiles}, ensure_ascii=False))


if __name__ == "__main__":
    main()
