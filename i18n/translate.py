"""Translate strings.json into Language.zh-CN.json with an OpenAI-compatible chat API.

Endpoint, key and model come from the environment:

  LW_LLM=https://api.example.com/v1  LW_LLM_KEY=sk-...  LW_MODEL=model-id  python translate.py

Incremental: whatever is already in the language file is kept, so a plugin update
only costs the sentences that are new.

  python translate.py                 # translate everything still missing
  python translate.py --limit 60      # small test run
  python translate.py --retry         # only entries marked as failed
"""
import ipaddress, json, os, re, sys, threading, time, urllib.error, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

BASE = os.environ.get("LW_LLM", "").rstrip("/")
KEY = os.environ.get("LW_LLM_KEY", "")
MODEL = os.environ.get("LW_MODEL", "")
_host = urllib.parse.urlparse(BASE).hostname or ""
try:
    IS_LOCAL = ipaddress.ip_address(_host).is_loopback or _host == "0.0.0.0"
except ValueError:
    IS_LOCAL = _host == "localhost"
HERE = os.path.dirname(os.path.abspath(__file__))
STRINGS = os.path.join(HERE, "strings.json")
OUT = os.path.join(HERE, "Language.zh-CN.json")

BATCH = int(os.environ.get("LW_BATCH", "15"))
WORKERS = int(os.environ.get("LW_WORKERS", "4"))
MAXTOK = int(os.environ.get("LW_MAXTOK", "1500"))
MAXCHARS = int(os.environ.get("LW_MAXCHARS", "2400"))

GLOSSARY = (
    "shadow map=阴影贴图; cascaded shadow map=级联阴影贴图; fog=雾; mist=薄雾; lamp=灯; "
    "light=光照; sun=太阳; moon=月亮; sky=天空; cloud=云; rain=雨; snow=雪; puddle=水洼; "
    "waterfall=瀑布; reflection=反射; planar reflection=平面反射; ray tracing=光线追踪; "
    "exposure=曝光; tone map / tonemap=色调映射; bloom=泛光; depth of field=景深; "
    "bokeh=焦外光斑; aperture=光圈; autofocus=自动对焦; motion blur=动态模糊; "
    "add-on=附加组件; plug-in=插件; preset=预设; shader=着色器; pass=渲染通道; "
    "frame=帧; frame rate=帧率; render=渲染; texture=纹理; terrain=地形; "
    "cast shadow=投影; experimental=实验性; slider=滑杆; tick=勾选"
)
KEEP = "GPose; ReShade; LUT; DLSS; FSR; DLAA; TAA; NVIDIA; AMD; Windows; FFXIV; Dalamud; " \
       "Studio; Penumbra; Glamourer; ClientStructs; Lightwarden"

SYSTEM = (
    "你是《最终幻想14》(FFXIV) 插件 Lightwarden 的界面中文本地化译者。"
    "用户会给你一个 JSON 数组，每项是一条英文界面文本（标签、说明或提示）。"
    "你要返回一个同样长度、同样顺序的 JSON 数组，每项是它的简体中文译文。\n"
    "规则：\n"
    "1. 只输出 JSON 数组本身，不要代码块标记、不要任何解释。\n"
    "2. 译文用简体中文，语气简洁专业，像游戏设置界面。控件标签要短（尽量不超过 12 个汉字）。\n"
    "3. 占位符 {0} {1} {2} 以及形如 {0:0.00} 的格式必须原样保留，数量和顺序不能变。\n"
    "4. 以下专有名词保持英文原文，不要翻译：" + KEEP + "。\n"
    "5. 术语统一：" + GLOSSARY + "。\n"
    "6. 保留句末标点风格；原文没有句号就不要加句号。\n"
    "7. 如果文本本身是纯符号、纯数字、或已经不该翻译的专名，原样返回。\n"
    "8. 不要扩写、不要解释、不要加引号，不要出现英文原句。\n"
    "9. 较长的说明段要完整译出，不漏句、不截断；原文有换行时按相同位置分段，不要合并成一行。"
)

PLAIN_SYS = (
    "你是《最终幻想14》(FFXIV) 插件 Lightwarden 的界面中文本地化译者。"
    "把用户给的英文文本译成简体中文。规则：只输出译文本身，不加引号、方括号、JSON 或任何说明；"
    "占位符 {0} {1} {2} 与形如 {0:0.00} 的格式原样保留；原文有换行时按相同位置分段；"
    "这些专名保持英文：" + KEEP + "。术语统一：" + GLOSSARY + "。"
)


def clean_plain(text):
    t = (text or "").strip()
    t = re.sub(r"^```(?:zh|text)?\s*|\s*```$", "", t)
    if re.fullmatch(r"<think>.*?</think>.*", t, flags=re.S):
        t = t.split("</think>", 1)[1].strip()
    if len(t) >= 2 and t[0] == t[-1] and t[0] in "\"'“”「」":
        t = t[1:-1].strip()
    return t


def chat(system, user, max_tokens=MAXTOK, temperature=0.0, retries=4, timeout=240):
    body = {"model": MODEL, "messages": [{"role": "system", "content": system},
                                         {"role": "user", "content": user}],
            "temperature": temperature, "max_tokens": max_tokens, "stream": False}
    if IS_LOCAL:
        # self-hosted servers: keep reasoning tokens out of the reply (they would break the JSON)
        body["chat_template_kwargs"] = {"enable_thinking": False}
    headers = {"Content-Type": "application/json"}
    if KEY:
        headers["Authorization"] = "Bearer " + KEY
    data = json.dumps(body).encode()
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(BASE + "/v1/chat/completions", data=data, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                d = json.loads(r.read())
            return d["choices"][0]["message"]["content"]
        except urllib.error.HTTPError as ex:
            last = ex
            wait = 1.5 * (attempt + 1)
            if ex.code in (429, 500, 502, 503, 504):
                try:
                    wait = max(wait, float(ex.headers.get("Retry-After", 0)))
                except Exception:
                    pass
            time.sleep(wait)
        except Exception as ex:
            last = ex
            time.sleep(1.5 * (attempt + 1))
    raise last


def parse_array(text):
    if not text:
        return None
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    a = t.find("[")
    b = t.rfind("]")
    if a < 0 or b < a:
        return None
    try:
        got = json.loads(t[a:b + 1])
    except Exception:
        return None
    return got if isinstance(got, list) else None


PLACEHOLDER = re.compile(r"\{[0-9]+(?:[,:][^}]*)?\}")


def placeholders(s):
    return sorted(PLACEHOLDER.findall(s))


def bad(en, zh):
    """Reasons a translation is not acceptable."""
    if not isinstance(zh, str) or not zh.strip():
        return "empty"
    if placeholders(en) != placeholders(zh):
        return "placeholder"
    if re.search(r"[A-Za-z]{4,}", zh) and not re.search(
            r"GPose|ReShade|LUT|DLSS|FSR|DLAA|TAA|NVIDIA|AMD|Windows|FFXIV|Dalamud|Penumbra|ClientStructs|Lightwarden",
            zh):
        # a long latin run usually means it was left in English
        if len(re.findall(r"[A-Za-z]{4,}", zh)) > max(2, len(en.split()) // 2):
            return "untranslated"
    if zh.strip() == en.strip():
        return "keep"   # nothing to translate (a name, a unit, punctuation)
    return None


lock = threading.Lock()
done = 0
failed = {}
kept = []
total = 0


def _cap(items):
    """Output budget for a batch: Chinese takes about 1.4 tokens per character."""
    chars = sum(len(en) for _, en in items)
    return min(MAXTOK, max(256, int(chars * 1.9) + 200))


def work(batch):
    """batch: list of (index, english)."""
    payload = json.dumps([en for _, en in batch], ensure_ascii=False, indent=1)
    out = {}
    try:
        text = chat(SYSTEM, payload, max_tokens=_cap(batch))
        got = parse_array(text)
    except Exception as ex:
        got = None
    if got is None or len(got) != len(batch):
        # one by one: cheaper than losing the batch
        for idx, en in batch:
            try:
                one = parse_array(chat(SYSTEM, json.dumps([en], ensure_ascii=False),
                                       max_tokens=_cap([(idx, en)]), retries=2))
            except Exception:
                one = None
            if one and len(one) == 1 and not bad(en, one[0]):
                out[idx] = one[0]
                continue
            if one and bad(en, one[0]) == "keep":
                kept.append(idx)
                continue
            # JSON reply failed (often quotes inside tooltip prose): ask for plain text
            try:
                zh = clean_plain(chat(PLAIN_SYS, en, max_tokens=_cap([(idx, en)]), retries=2))
            except Exception:
                zh = ""
            why = bad(en, zh) if zh else "parse"
            if zh and not why:
                out[idx] = zh
            elif why == "keep":
                kept.append(idx)
            else:
                failed[idx] = "parse" if not zh else why
        return out
    for (idx, en), zh in zip(batch, got):
        why = bad(en, zh)
        if why == "keep":
            kept.append(idx)
        elif why:
            failed[idx] = why
        else:
            out[idx] = zh
    return out


def main():
    missing = [n for n, v in (("LW_LLM", BASE), ("LW_MODEL", MODEL)) if not v]
    if missing:
        raise SystemExit("missing environment variable(s): " + ", ".join(missing)
                         + "\n  e.g. LW_LLM=https://api.example.com/v1 LW_LLM_KEY=sk-... LW_MODEL=model-id")
    limit = None
    if "--limit" in sys.argv:
        limit = int(sys.argv[sys.argv.index("--limit") + 1])
    only_failed = "--retry" in sys.argv

    strings = json.load(open(STRINGS, encoding="utf-8"))["items"]
    have = {}
    if os.path.exists(OUT):
        have = json.load(open(OUT, encoding="utf-8"))
    prev_failed = {}
    fp = os.path.join(HERE, "failed.json")
    if os.path.exists(fp):
        prev_failed = json.load(open(fp, encoding="utf-8"))
    kp = os.path.join(HERE, "keep.json")
    keep_set = set(json.load(open(kp, encoding="utf-8"))) if os.path.exists(kp) else set()
    sp = os.path.join(HERE, "skip.json")
    skip_set = set(json.load(open(sp, encoding="utf-8"))) if os.path.exists(sp) else set()

    todo = []
    for i, it in enumerate(strings):
        en = it["en"]
        if en in have and have[en].strip():
            continue
        if en in keep_set or en in skip_set:
            continue
        if only_failed and en not in prev_failed:
            continue
        if en in prev_failed and not only_failed and limit is None:
            continue
        todo.append((i, en))
    if limit:
        todo = todo[:limit]

    global total
    total = len(todo)
    print(f"端点 {BASE} 模型 {MODEL}{' (本地)' if IS_LOCAL else ''}", flush=True)
    print(f"待翻译 {total} 条（已有 {len(have)} 条，上次失败 {len(prev_failed)} 条）", flush=True)
    if not total:
        return

    batches = []
    cur, chars = [], 0
    for it in todo:
        if cur and (len(cur) >= BATCH or chars + len(it[1]) > MAXCHARS):
            batches.append(cur)
            cur, chars = [], 0
        cur.append(it)
        chars += len(it[1])
    if cur:
        batches.append(cur)
    t0 = time.time()
    results = {}
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        futs = [pool.submit(work, b) for b in batches]
        for fut in as_completed(futs):
            out = fut.result()
            with lock:
                results.update(out)
                n = len(results)
                if n % (BATCH * 4) < BATCH:
                    el = time.time() - t0
                    rate = n / el if el else 0
                    print(f"  {n}/{total}  {rate*60:.0f} 条/分  已用 {el/60:.1f} 分  "
                          f"预计还需 {(total-n)/rate/60:.1f} 分" if rate else "", flush=True)
                # save as we go
                merged = dict(have)
                for idx, zh in results.items():
                    merged[strings[idx]["en"]] = zh
                json.dump(merged, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
                for idx, why in failed.items():
                    prev_failed[strings[idx]["en"]] = why
                json.dump(prev_failed, open(fp, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)

    ok = len(results)
    keep_set |= {strings[i]["en"] for i in kept}
    json.dump(sorted(keep_set), open(kp, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    print(f"完成：成功 {ok} 条，原样保留 {len(set(kept))} 条，失败 {len(failed)} 条，"
          f"用时 {(time.time()-t0)/60:.1f} 分", flush=True)
    if failed:
        kinds = {}
        for why in failed.values():
            kinds[why] = kinds.get(why, 0) + 1
        print("失败原因：" + json.dumps(kinds, ensure_ascii=False))


if __name__ == "__main__":
    main()
