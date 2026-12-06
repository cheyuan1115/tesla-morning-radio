"""Chinese dub of an English two-host interview show.

Different from every other mode in this project: nothing here is written, it is
translated. The weekday edition's risk is a wrong number and the weekend
edition's is a position put in an author's mouth; a dub's risk is the translator
adding things -- a gloss, a bracketed note, an invented stumble -- so the rules
below are mostly prohibitions, and _check_additions enforces them afterwards.

Source: No Stupid Questions (Angela Duckworth + Mike Maughan), which publishes
free full transcripts with clean speaker labels. Their site reserves all rights
and asks to be contacted before translating, so output stays a private file
unless that permission is obtained.
"""
import html as H
import json
import random
import re
from pathlib import Path
import urllib.request
from collections import Counter
from typing import Dict, List

from google import genai
from google.genai import types

from config import GEMINI_API_KEY, SCRIPT_MODEL

UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"}
BASE = "https://freakonomics.com/podcast/"


def fetch_episode(slug: str) -> Dict:
    url = f"{BASE}{slug}/"
    html = urllib.request.urlopen(
        urllib.request.Request(url, headers=UA), timeout=40).read(1_500_000).decode("utf-8", "ignore")
    title = ""
    m = re.search(r"<title>(.*?)</title>", html, re.S)
    if m:
        title = H.unescape(re.sub(r"\s*[-|–]\s*Freakonomics.*$", "", m.group(1).strip()))

    t = re.sub(r"<script.*?</script>|<style.*?</style>", "", html, flags=re.S)
    t = re.sub(r"<(p|br|div|h\d|li)[^>]*>", "\n", t)
    t = re.sub(r"<[^>]+>", "", t)
    t = H.unescape(t)
    t = re.sub(r"[ \t]+", " ", t)

    turns, cur = [], None
    for line in (l.strip() for l in t.split("\n")):
        if not line:
            continue
        # Speaker labels are upper-case surnames. A joint line reads
        # "DUCKWORTH + MAUGHAN:" and used to be swallowed into the previous
        # turn, leaving the label itself in the spoken text.
        m = re.match(r"^([A-Z][A-Z\.\'\- ]{1,24}(?:\s*\+\s*[A-Z][A-Z\.\'\- ]{1,24})?):\s*(.*)$", line)
        if m:
            if cur:
                turns.append(cur)
            cur = {"speaker": m.group(1).strip(), "text": m.group(2).strip()}
        elif cur:
            cur["text"] += " " + line
    if cur:
        turns.append(cur)

    counts = Counter(x["speaker"] for x in turns)
    main = [k for k, _ in counts.most_common(2)]
    kept = []
    for x in turns:
        spk = x["speaker"]
        if "+" in spk:                      # both hosts in unison -> give it to the first
            spk = main[0]
        if spk not in main:
            continue                        # ads, promos, archive clips
        body = re.sub(r"\*\s*\*\s*\*", " ", x["text"])
        body = re.sub(r"\s+", " ", body).strip()
        if len(body) > 1:
            kept.append({"speaker": spk, "text": body})
    return {"slug": slug, "url": url, "title": title, "speakers": main, "turns": kept}


def list_episodes() -> List[Dict]:
    """Every NSQ episode slug the series index exposes, with a readable title."""
    seen, out = set(), []
    for i in range(1, 13):
        page = ("https://freakonomics.com/series/nsq/" if i == 1
                else f"https://freakonomics.com/series/nsq/page/{i}/")
        try:
            html = urllib.request.urlopen(
                urllib.request.Request(page, headers=UA), timeout=30).read(600_000).decode("utf-8", "ignore")
        except Exception:
            continue
        for m in re.finditer(r"https://freakonomics\.com/podcast/([a-z0-9\-]{6,})/", html):
            slug = m.group(1)
            if slug in seen:
                continue
            seen.add(slug)
            title = slug.replace("-", " ")
            title = re.sub(r"\b(nsq|ep \d+|replay|rebroadcast)\b", "", title).strip()
            out.append({"slug": slug, "title": title[:1].upper() + title[1:]})
    return out


_USED_PATH = Path(__file__).resolve().parent / "output" / "used_podcast_slugs.json"


def _used_slugs() -> List[str]:
    try:
        return json.loads(_USED_PATH.read_text(encoding="utf-8"))
    except Exception:
        return []


def mark_used(slugs: List[str]) -> None:
    seen = _used_slugs()
    for sl in slugs:
        if sl not in seen:
            seen.append(sl)
    _USED_PATH.parent.mkdir(parents=True, exist_ok=True)
    _USED_PATH.write_text(json.dumps(seen, ensure_ascii=False, indent=1), encoding="utf-8")


def pick_fresh_episodes(count: int = 2, tries: int = 12) -> List[Dict]:
    """Episodes not used before, with a transcript that actually parses.

    The scheduled 05:00 run has nobody to hand it slugs, and repeating an
    episode is the one failure a listener notices immediately. Not every page
    yields a labelled transcript, so candidates are fetched until enough work.
    """
    used = set(_used_slugs())
    cands = [e for e in list_episodes() if e["slug"] not in used]
    random.shuffle(cands)
    out: List[Dict] = []
    for cand in cands[:tries]:
        if len(out) >= count:
            break
        try:
            ep = fetch_episode(cand["slug"])
        except Exception:
            continue
        if len(ep.get("turns", [])) >= 60 and len(ep.get("speakers", [])) == 2:
            ep["slug"] = cand["slug"]
            out.append(ep)
    return out


def format_podcast_digest(episodes: List[Dict]) -> str:
    """The transcript is the source material, the same way an essay's body is.

    Receipts work identically: the brief must quote the transcript verbatim, so a
    claim about what the hosts said cannot come from the model's impression of
    the show.
    """
    lines = ["=== 本週要討論的 podcast 單集（已抓到完整逐字稿）===", ""]
    for i, ep in enumerate(episodes, 1):
        # The transcript labels speakers by upper-case surname. Left as-is the
        # brief copied them straight through and the hosts read out "DUCKWORTH
        # 和 DUBNER" on air.
        full = {"DUCKWORTH": "Angela Duckworth", "DUBNER": "Stephen Dubner",
                "MAUGHAN": "Mike Maughan", "KONNIKOVA": "Maria Konnikova",
                "LEE": "Edward Lee"}
        # An unknown surname is passed through with a marker rather than tidied
        # into a plausible-looking name. The model filled in "Maria Konnikova"
        # correctly from a bare KONNIKOVA, but guessing is the same move that
        # turned Chatham House into 柴門霍夫研究所, so the prompt is told to say
        # only the surname when the given name is not in the material.
        name = lambda k: full.get(k, f"{k.title()}（只知道姓）")
        body = " ".join(f"{name(t['speaker'])}: {t['text']}" for t in ep["turns"])
        lines += [
            f"{i}. [No Stupid Questions] {ep['title']}",
            f"   主持人：{'、'.join(name(x) for x in ep['speakers'])}",
            f"   連結：{ep['url']}",
            f"   逐字稿全文（{len(body)} 字元）：{body}",
            "",
        ]
    return "\n".join(lines)


_RULES = """【這是翻譯，不是改寫 — 違反任何一條就是不合格】
1. **一句不漏、一句不加**：每個 turn 都要有對應的中文，順序不變，不可以合併、跳過或總結。
2. **絕對不要加譯註**：不可以出現「編按」「譯註」「原文為」或任何括號裡的補充說明。只要譯文，不要解釋。
3. **絕對不要加原文沒有的自我更正**：不可以寫「抱歉我說錯了」「不對，是⋯」這種，除非原文真的有。
   中文代名詞的性別（你／妳）不要拿出來討論，一律用「你」。
4. **人名、書名、節目名、機構名保留英文原文**（Murray Davis、Netflix、Harvard）。
   真的必須用中文時只能用**台灣譯名**：Freud 是佛洛伊德（不是弗洛伊德）、Mozart 是莫札特（不是莫扎特）。
5. **忠實但自然**：不要逐字直譯成生硬中文，要像台灣人用自己的話講同樣的意思，保留語氣、幽默與個性。
   "you know"、"I mean"、"right?" 不要硬翻，轉成台灣人真的會說的，或直接省略。
6. **台灣用語**：晶片、軟體、網路、影片、品質、資訊、專案、人工智慧或 AI。
   不可出現大陸用語：視頻、質量、信息、項目、靠譜、接地氣、牛逼、搞定、給力。
7. 兩位主持人在對話中互稱 **Peggy**（原 Angela）與 **Eric**（原 Mike）。
8. 原文的 `*  *  *` 是分隔與廣告點，刪掉不要翻。
9. 每個 turn 的中文長度跟原文資訊量相稱；原文長就要長，不要壓縮成一句。"""


def translate_turns(ep: Dict, chunk_chars: int = 4500) -> List[Dict]:
    client = genai.Client(api_key=GEMINI_API_KEY)
    spk_map = {ep["speakers"][0]: "HostA", ep["speakers"][1]: "HostB"}
    items = [{"i": i, "speaker": spk_map[t["speaker"]], "text": t["text"]}
             for i, t in enumerate(ep["turns"])]

    chunks, cur, size = [], [], 0
    for it in items:
        if cur and size + len(it["text"]) > chunk_chars:
            chunks.append(cur)
            cur, size = [], 0
        cur.append(it)
        size += len(it["text"])
    if cur:
        chunks.append(cur)

    out: List[Dict] = []
    for ci, chunk in enumerate(chunks, 1):
        tail = out[-1]["text"][-110:] if out else ""
        carry = (f"\n【前一段譯文的最後一句，僅供語氣銜接，不要重複翻譯】\n{tail}\n" if tail else "")
        prompt = f"""你是一位把英語訪談節目配成中文的資深翻譯與配音編劇。
下面是美國 podcast《{ep['title']}》的逐字稿片段，兩位主持人是 Angela Duckworth（心理學家，HostA）與 Mike Maughan（HostB）。
請翻成**可以直接唸出來的台灣繁體中文口語**。

{_RULES}
{carry}
【輸出格式】純 JSON 陣列，每個元素 {{"i": 原編號, "speaker": "HostA 或 HostB", "text": "中文譯文"}}。不要有其他文字。

【原文】
{json.dumps(chunk, ensure_ascii=False, indent=1)}
"""
        resp = client.models.generate_content(
            model=SCRIPT_MODEL, contents=prompt,
            config=types.GenerateContentConfig(temperature=0.35, max_output_tokens=16384),
        )
        txt = resp.text.strip()
        m = re.search(r"```(?:json)?\s*(\[.*?\])\s*```", txt, re.DOTALL)
        js = m.group(1) if m else txt[txt.find("["): txt.rfind("]") + 1]
        got = json.loads(js)
        print(f"[dub] 第 {ci}/{len(chunks)} 段：原文 {len(chunk)} turns → 譯出 {len(got)} turns")
        if len(got) != len(chunk):
            print(f"[dub]   ⚠ turn 數不符（可能漏翻或合併）")
        out.extend(got)
    return out


# A dub's failure mode is addition, so look for it explicitly.
_NOTE_RE = re.compile(r"[（(][^）)]*(?:編按|譯註|譯注|原文|按:|註:|注:)[^）)]*[）)]")
_FAKE_FIX_RE = re.compile(r"抱歉[，、]?我?(?:說|講)錯|不對[，、]是|我口誤|更正一下")
_MAINLAND_NAME = {"弗洛伊德": "佛洛伊德", "莫扎特": "莫札特", "贝": "貝",
                  "特朗普": "川普", "奥巴马": "歐巴馬", "戴安娜": "黛安娜"}


def check_additions(turns: List[Dict]) -> List[str]:
    problems = []
    for i, t in enumerate(turns):
        for m in _NOTE_RE.finditer(t["text"]):
            problems.append(f"turn {i}: 譯註 {m.group(0)[:50]}")
        for m in _FAKE_FIX_RE.finditer(t["text"]):
            problems.append(f"turn {i}: 捏造的口誤 …{t['text'][max(0,m.start()-14):m.end()+14]}…")
        for bad, good in _MAINLAND_NAME.items():
            if bad in t["text"]:
                problems.append(f"turn {i}: 大陸譯名 {bad} → {good}")
    return problems


def condense_turns(turns: List[Dict], target_chars: int, chunk_chars: int = 3500) -> List[Dict]:
    """Trim to a target length without summarising.

    A full episode runs 35 minutes and the slot is 30, and the short turns are no
    help: the 216-turn pig-milk draft had only 103 characters sitting in turns of
    8 characters or less, against 1,391 to cut. So the cut has to come out of the
    wording, which means a model pass -- told to drop repetition, verbal padding
    and digression while keeping every substantive point, and never to merge two
    speakers or invent a bridge.
    """
    client = genai.Client(api_key=GEMINI_API_KEY)
    total = sum(len(t["text"]) for t in turns)
    ratio = target_chars / max(total, 1)
    if ratio >= 0.98:
        return turns
    print(f"[dub] 精簡：{total} 字 → 目標 {target_chars} 字（保留 {ratio*100:.0f}%）")

    chunks, cur, size = [], [], 0
    for i, t in enumerate(turns):
        if cur and size + len(t["text"]) > chunk_chars:
            chunks.append(cur)
            cur, size = [], 0
        cur.append({"i": i, "speaker": t["speaker"], "text": t["text"]})
        size += len(t["text"])
    if cur:
        chunks.append(cur)

    out: List[Dict] = []
    for ci, chunk in enumerate(chunks, 1):
        had = sum(len(x["text"]) for x in chunk)
        want = max(200, int(had * ratio))
        prompt = f"""下面是一段中文 podcast 對談譯稿。請把它精簡到大約 **{want} 字**（現在是 {had} 字）。

【精簡的規則 — 這不是摘要】
1. **每一個實質內容都要留下**：論點、事實、數字、人名、研究、笑點、結論，一個都不能掉。
2. 要刪的是：重複講第二次的話、口頭贅語（「我的意思是」「你知道嗎」「嗯」「對啊」）、
   鋪陳太長的開場、跟主題無關的離題閒聊。
3. **不要合併兩個人的話**：HostA 說的還是 HostA 說的。純附和、刪掉也不影響的 turn 可以整個移除。
4. **不要新增任何東西**：不要加銜接句、不要加解釋、不要加括號說明、不要加原文沒有的自我更正。
5. 保持台灣繁體中文口語，保留原本的語氣與幽默。
6. 每個 turn 盡量不要超過 95 字。

【輸出格式】純 JSON 陣列，元素 {{"speaker": "HostA 或 HostB", "text": "精簡後的中文"}}，照原順序。不要其他文字。

【原稿】
{json.dumps(chunk, ensure_ascii=False, indent=1)}
"""
        # Never take the result on faith. On the pig-milk draft one chunk came
        # back at 15 characters from 1,912 -- a whole section deleted -- and
        # another came back longer than it went in. Accept only a result inside
        # the band, retry once, then keep the original rather than lose content.
        best = None
        for attempt in (1, 2):
            extra = ("\n\n【上一次你交回的長度離目標太遠，請重做一次，"
                     f"務必接近 {want} 字，而且每一個實質內容都要留著。】" if attempt == 2 else "")
            try:
                resp = client.models.generate_content(
                    model=SCRIPT_MODEL, contents=prompt + extra,
                    config=types.GenerateContentConfig(temperature=0.3, max_output_tokens=16384),
                )
                txt = resp.text.strip()
                m = re.search(r"```(?:json)?\s*(\[.*?\])\s*```", txt, re.DOTALL)
                js = m.group(1) if m else txt[txt.find("["): txt.rfind("]") + 1]
                got = json.loads(js)
            except Exception as exc:
                print(f"[dub]   第 {ci} 段第 {attempt} 次失敗：{type(exc).__name__}")
                continue
            kept = sum(len(x.get("text", "")) for x in got)
            if 0.62 * want <= kept <= 1.22 * want:
                best = got
                print(f"[dub]   第 {ci}/{len(chunks)} 段：{had} → {kept} 字"
                      f"（{len(chunk)} → {len(got)} turns）")
                break
            print(f"[dub]   第 {ci} 段第 {attempt} 次不合格：{had} → {kept} 字（目標 {want}）")
        if best is None:
            print(f"[dub]   第 {ci} 段放棄精簡，保留原文 {had} 字（寧可長也不要掉內容）")
            out.extend({"speaker": x["speaker"], "text": x["text"]} for x in chunk)
        else:
            out.extend({"speaker": x["speaker"], "text": x["text"].strip()}
                       for x in best if x.get("text", "").strip())
    return out


_SENT_RE = re.compile(r"[^。！？!?]*[。！？!?]+|[^。！？!?]+$")


def split_long_turns(turns: List[Dict], soft: int = 95, hard: int = 150) -> List[Dict]:
    """One turn becomes one wav, so a 900-character turn is three minutes of
    unbroken synthesis -- where Qwen3-TTS drifts and clips the ending. Split on
    sentence boundaries only; the speaker and the order never change, so nothing
    is added or lost.
    """
    out: List[Dict] = []
    for t in turns:
        if len(t["text"]) <= hard:
            out.append(t)
            continue
        buf = ""
        for sent in (s.strip() for s in _SENT_RE.findall(t["text"]) if s.strip()):
            if buf and len(buf) + len(sent) > soft:
                out.append({"speaker": t["speaker"], "text": buf})
                buf = sent
            else:
                buf = f"{buf}{sent}" if buf else sent
        if buf:
            out.append({"speaker": t["speaker"], "text": buf})
    return out


# The co-host changed over the show's run: Stephen Dubner on the early episodes,
# Mike Maughan later. The intro has to name whoever is actually on the episode,
# so it reads the surnames the transcript gave rather than assuming.
_HOST_NAMES = {
    "DUCKWORTH": "心理學家 Angela Duckworth",
    "DUBNER": "《蘋果橘子經濟學》的作者 Stephen Dubner",
    "MAUGHAN": "Mike Maughan",
}


def _host_phrase(speakers: List[str]) -> str:
    names = [_HOST_NAMES.get(s, s.title()) for s in speakers]
    return "跟".join(names)


def build_intro(ep: Dict, date_label: str, topic_zh: str, abridged: bool = False) -> List[Dict]:
    """Said in our own voices, not translated: it has to be clear whose
    conversation this is before the conversation starts.
    """
    hosts = _host_phrase(ep["speakers"])
    return [
        {"speaker": "HostA", "text": f"嗨，大家好，我是 Peggy。今天是{date_label}，星期日。"},
        {"speaker": "HostB", "text": "我是 Eric。星期日我們不看新聞，泡杯咖啡聊點輕鬆的就好。"},
        {"speaker": "HostA", "text": f"今天聊的題目是：{topic_zh}"},
        {"speaker": "HostB", "text": f"這段對話來自美國的 podcast No Stupid Questions，"
                                     f"兩位主持人是{hosts}。"},
        {"speaker": "HostA", "text": "我們把它翻成中文，由我跟 Eric 代替他們兩個講出來，"
                                     + ("內容都是他們的，我們只是稍微精簡了一點。" if abridged
                                        else "內容都是他們的。")},
        {"speaker": "HostB", "text": "那就開始吧。"},
    ]


def build_script(slug: str, date_label: str, topic_zh: str, out_path: str,
                 minutes: float = 0) -> Dict:
    ep = fetch_episode(slug)
    print(f"[dub] {ep['title']}")
    print(f"[dub] 兩位主講 {ep['speakers']}｜{len(ep['turns'])} turns / "
          f"{sum(len(t['text']) for t in ep['turns'])} 英文字元")
    zh = translate_turns(ep)
    probs = check_additions(zh)
    if probs:
        print(f"[dub] ⚠ {len(probs)} 處譯者自己加的東西：")
        for p in probs[:12]:
            print(f"    {p}")
    else:
        print("[dub] ✅ 沒有譯註、沒有捏造的口誤、沒有大陸譯名")
    # Split before condensing, not after: a single 1,912-character turn became a
    # chunk of its own, and the condenser returned 15 characters for it.
    body = split_long_turns([{"speaker": t["speaker"], "text": t["text"].strip()} for t in zh])
    abridged = False
    if minutes:
        # 288 characters a minute, measured on this project's own episodes.
        target = int(minutes * 288) - 220          # leave room for the intro
        if sum(len(t["text"]) for t in body) > target * 1.02:
            body = condense_turns(body, target)
            body = split_long_turns(body)
            abridged = True
    dialogue = build_intro(ep, date_label, topic_zh, abridged) + body
    total = sum(len(d["text"]) for d in dialogue)
    script = {
        "date": date_label,
        "mode": "dub",
        "episode_title": topic_zh,
        "episode_summary": (f"{'精簡翻譯' if abridged else '翻譯'}自 No Stupid Questions"
                            f"（{'、'.join(ep['speakers'])}）：{ep['title']}"),
        "source_url": ep["url"],
        "total_chars": total,
        "segments": [{"id": "dub", "title": topic_zh, "dialogue": dialogue}],
        "addition_warnings": probs,
    }
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(script, fh, ensure_ascii=False, indent=2)
    print(f"[dub] {len(dialogue)} turns / {total} 字 → 約 {total/288:.1f} 分鐘")
    print(f"[dub] 存檔：{out_path}")
    return script


def fetch_episode_clean(slug: str) -> Dict:
    """Fetch a No Stupid Questions transcript and strip ads, teasers, credits, and page footer.

    Unlike fetch_episode(), this keeps producer/guest turns so listener Q&A segments
    don't have missing context, stops before the webpage 'Sources' footer, removes
    cold-open & mid-roll promos, and separates out the outro fact-check.
    """
    url = f"{BASE}{slug}/"
    raw = urllib.request.urlopen(
        urllib.request.Request(url, headers=UA), timeout=40
    ).read(1_500_000).decode("utf-8", "ignore")
    title = ""
    m = re.search(r"<title>(.*?)</title>", raw, re.S)
    if m:
        title = H.unescape(re.sub(r"\s*[-|–]\s*Freakonomics.*$", "", m.group(1).strip()))

    t = re.sub(r"<script.*?</script>|<style.*?</style>", "", raw, flags=re.S)
    t = re.sub(r"<(p|br|div|h\d|li)[^>]*>", "\n", t)
    t = H.unescape(re.sub(r"<[^>]+>", "", t))
    t = re.sub(r"[ \t]+", " ", t)

    turns: List[Dict] = []
    cur = None
    for line in (l.strip() for l in t.split("\n")):
        if not line:
            continue
        if re.match(r"^(Read full Transcript|Sources|Resources|Extras|Episode Video)\b", line):
            break
        m = re.match(r"^([A-Z][A-Z\.\'\- ]{1,30}(?:\s*\+\s*[A-Z][A-Z\.\'\- ]{1,30})?):\s*(.*)$", line)
        if m:
            if cur:
                turns.append(cur)
            cur = {"speaker": m.group(1).strip(), "text": m.group(2).strip()}
        elif cur:
            cur["text"] += " " + line
    if cur:
        turns.append(cur)

    # Identify main two hosts
    counts = Counter(x["speaker"] for x in turns)
    main = [k for k, _ in counts.most_common(2)]

    # 1. Strip cold open / show self-intro ("you're listening to No Stupid Questions...")
    start_idx = 0
    for i, x in enumerate(turns[:15]):
        if "no stupid questions" in x["text"].lower() and ("listening to" in x["text"].lower() or "today on the show" in x["text"].lower()):
            # Skip the intro and teaser soundbites until the first substantive host turn
            j = i + 1
            while j < min(i + 8, len(turns)) and len(turns[j]["text"]) < 140:
                if re.search(r"\b(email|question|today|let's|so,|welcome)\b", turns[j]["text"], re.I) and "also:" not in turns[j]["text"].lower() and "today on the show" not in turns[j]["text"].lower():
                    break
                j += 1
            start_idx = j
            break

    cleaned: List[Dict] = []
    fact_check = ""
    skip_next_teaser = False
    for x in turns[start_idx:]:
        txt = re.sub(r"\s+", " ", x["text"]).strip()
        if not txt:
            continue

        # 2. Detect outro credits block and extract optional fact-check
        outro_m = re.search(
            r"(?:\*\s*\*\s*\*\s*)?No Stupid Questions is part of the Freakonomics Radio Network.*",
            txt,
            re.I,
        )
        if outro_m:
            before = txt[:outro_m.start()].strip()
            before = re.sub(r"\*\s*\*\s*\*$", "", before).strip()
            if before:
                cleaned.append({"speaker": x["speaker"], "text": before})
            outro_txt = outro_m.group(0)
            fc_m = re.search(
                r"(?:And now here is a fact-check.*?)(?:That['’]s it for the fact-check\.?)",
                outro_txt,
                re.I,
            )
            if fc_m:
                fact_check = fc_m.group(0).strip()
            break  # Drop credits, ads, promos, and post-credits stingers

        # 3. Strip mid-roll "Still to come on No Stupid Questions..." teaser
        mid_m = re.search(r"Still to come on No Stupid Questions.*", txt, re.I)
        if mid_m:
            before = txt[:mid_m.start()].strip()
            if before:
                cleaned.append({"speaker": x["speaker"], "text": before})
            skip_next_teaser = True
            continue
        if skip_next_teaser:
            # The single short teaser clip right after "Still to come..."
            skip_next_teaser = False
            if len(txt) < 180:
                continue

        txt = re.sub(r"\*\s*\*\s*\*", " ", txt)
        txt = re.sub(r"\s+", " ", txt).strip()
        if len(txt) > 1:
            cleaned.append({"speaker": x["speaker"], "text": txt})

    return {
        "slug": slug,
        "url": url,
        "title": title,
        "speakers": main,
        "turns": cleaned,
        "fact_check": fact_check,
    }


_ADAPT_RULES = """【核心目標：把這集英文 Podcast 完整改寫成 Peggy 跟 Eric 兩個人的自然台灣中文對談】
1. **這不是逐字翻譯，是「自然改寫成我們兩個人聊天」**：
   - HostA 是 **Peggy**（好奇心強＋犀利吐槽派，常從生活消費角度抓盲點、愛問「等等，這合理嗎？」，偶爾虧 Eric 太愛講技術細節）。
   - HostB 是 **Eric**（科技財經宅＋冷面笑匠，懂 AI、投資與冷知識，喜歡挖背後邏輯，常一本正經講出好笑的神補刀）。
   - 兩人是**配合很久、超有默契的老朋友搭檔**（**絕不預設為夫妻或同住**），週末泡杯咖啡輕鬆聊這集的內容，有好奇、有吐槽、有適度觀點交鋒。
   - 用**道地的台灣繁體中文口語**自然一來一往。
   - **絕對禁止翻譯腔**（不要出現「首先我們應該注意到」「基於這個問題的精神」「這就暗示說」「充滿好奇的你」這類生硬書面語）。
2. **嚴格去掉不要的東西，絕不冒充原主持人的身世**：
   - 絕對不要把對方叫成 Angela 或 Stephen！只能叫 Peggy、Eric 或「你／妳」。
   - 絕對不要冒充原主持人的個人生活（例如絕不能讓 Peggy 說「我老公 Jason」「我去 McKinsey 面試」，也絕不能讓 Eric 說「我爸媽從猶太教改信天主教」「我在紐約農場長大」）。
   - 開場清楚介紹一次原節目名稱與兩位原主持人即可；後面**不要一直重複講「原節目」「原節目主持人」**。純笑點跟查證知識直接當成 Peggy & Eric 的對話講出來；真的屬於原主持人的個人經歷，直接叫「他們」或直接稱呼原主持人名字（如 Stephen／Angela／Mike），聽起來才自然不生硬。
   - 去掉所有廣告、聽眾信箱宣傳、Ann Landers / Dear Abby 等台灣人不熟的冷門美國老梗、製作人連線寒暄。
3. **保留全文所有實質知識、研究、數字、人名與笑點**：
   - 原文裡的每個重要論點、數據、引用來源、專有名詞、趣味橋段都要完整保留，不要過度濃縮成大綱。
   - **不可以捏造原文沒有的數字或研究**。
   - 人名、品牌、專有名詞可保留英文（如 Edward Lee、Paul Rozin、Casu Marzu、Piggy's Palace），中文譯名一律用台灣譯名（佛洛伊德、莫札特、紐西蘭）。
4. **台灣用語與語音合成友善**：
   - 不可出現大陸用語（乾貨、賽道、重磅、底層邏輯、內捲、視頻、質量、信息、項目、靠譜、牛逼、給力）。
   - **不要加任何括號備註、譯註、舞台動作**（如「（笑）」「（編按）」），**也不要寫出「哈哈」「哈哈哈」「呵呵」「嘻嘻」**（TTS 照字唸出來會非常不自然，直接講內容就好）。
   - **避免用單字「對，／對！」開頭**，也不要寫「對厚／對吼／對齁／對喔／對耶／喔對喔」（實測 TTS 會把尾音吞掉或唸怪）；改用「對啊，」「對呀，」「對喲，」「沒錯，」「真的，」「是啊，」自然交替。
   - 每個 turn 控制在 **15～90 個中文字**，節奏明快好聽，避免單一角色連續講超長一段。"""


def adapt_episode_to_couple(
    slug: str,
    date_label: str,
    topic_zh: str,
    out_path: str,
    target_minutes: float = 24.0,
) -> Dict:
    """Fetch full clean transcript and adapt it into a natural Peggy & Eric Chinese conversation."""
    ep = fetch_episode_clean(slug)
    raw_turns = ep["turns"]
    raw_chars = sum(len(t["text"]) for t in raw_turns)
    print(f"[adapt] {ep['title']}")
    print(f"[adapt] 清理後原文：{len(raw_turns)} turns / {raw_chars} 英文字元"
          f"（含 fact_check {len(ep['fact_check'])} 字元）")

    # Split cleaned transcript into 3 balanced sections by character count so the
    # model has full context without losing details.
    total_target_zh = int(target_minutes * 280)
    sec_budgets = [int(total_target_zh * 0.34), int(total_target_zh * 0.33), int(total_target_zh * 0.33)]

    formatted_lines = [f"{t['speaker']}: {t['text']}" for t in raw_turns]
    sections: List[List[str]] = [[], [], []]
    acc = 0
    sec_idx = 0
    third = raw_chars / 3.0
    for line in formatted_lines:
        if sec_idx < 2 and acc >= third * (sec_idx + 1):
            sec_idx += 1
        sections[sec_idx].append(line)
        acc += len(line)
    if ep["fact_check"]:
        sections[2].append(f"\n[原節目事實查核補充]\n{ep['fact_check']}")

    client = genai.Client(api_key=GEMINI_API_KEY)
    seg_titles = [
        f"Part 1：{topic_zh}（上）",
        f"Part 2：{topic_zh}（下）",
        "Part 3：延伸閱讀與趣味話題",
    ]
    segments_out: List[Dict] = []
    prev_tail = ""

    for si, (sec_lines, budget) in enumerate(zip(sections, sec_budgets), 1):
        sec_text = "\n".join(sec_lines)
        if si == 1:
            pos_note = (
                f"這是整集的【第 1 段（開場＋上半場）】。今天日期是 {date_label}（星期日）。\n"
                "請用 Peggy（HostA）和 Eric（HostB）自然輕鬆的週日泡咖啡開場，一句帶過靈感來自美國的 podcast《No Stupid Questions》，"
                "然後立刻切入主題，自然展開對話。不要收尾，留給第 2 段接著聊。"
            )
        elif si == 2:
            pos_note = (
                "這是整集的【第 2 段（中段深入）】。直接承接前一段的話題自然往下聊，不要重新打招呼，也不要收尾，留給第 3 段。"
            )
        else:
            pos_note = (
                "這是整集的【第 3 段（下半場＋收尾）】。直接承接前一段自然轉到下半場延伸話題，把最後的事實查核亮點（例如活蛆起司 Casu Marzu 的真相）自然聊進去，"
                "最後由 Peggy 和 Eric 輕鬆道別收尾（不要提到進廣告）。"
            )

        carry = f"\n【前一段最後幾句（僅供銜接語氣，不要重複講）】\n{prev_tail}\n" if prev_tail else ""
        prompt = f"""你是台灣最頂尖的 Podcast 編劇，要把美國節目《No Stupid Questions》的單集〈{ep['title']}〉完整改寫成 Peggy（HostA）與 Eric（HostB）兩人的中文對談。

{_ADAPT_RULES}

【本段定位】
{pos_note}
本段目標中文字數：約 **{budget} 字**（可落在 {int(budget*0.85)}～{int(budget*1.15)} 字之間），請充分展開、保留所有細節與笑點，不要草草帶過。
{carry}
【輸出格式】
只輸出純 JSON 物件：
{{"title": "這一段的簡短中文標題", "dialogue": [{{"speaker": "HostA", "text": "..."}}, {{"speaker": "HostB", "text": "..."}}]}}
不要有任何 markdown 以外的說明文字。

【本段清理後的英文原文】
{sec_text}
"""
        resp = client.models.generate_content(
            model=SCRIPT_MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(temperature=0.65, max_output_tokens=16384),
        )
        txt = resp.text.strip()
        m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", txt, re.DOTALL)
        js = m.group(1) if m else txt[txt.find("{"): txt.rfind("}") + 1]
        got = json.loads(js)
        turns = split_long_turns(
            [{"speaker": d["speaker"], "text": d["text"].strip()} for d in got["dialogue"] if d.get("text", "").strip()],
            soft=85,
            hard=120,
        )
        chars = sum(len(d["text"]) for d in turns)
        print(f"[adapt] 第 {si}/3 段「{got.get('title', seg_titles[si-1])}」：{len(turns)} turns / {chars} 字")
        segments_out.append({
            "id": f"adapt_{si}",
            "title": got.get("title") or seg_titles[si - 1],
            "dialogue": turns,
        })
        prev_tail = "\n".join(f"{d['speaker']}: {d['text']}" for d in turns[-4:])

    all_turns = [d for seg in segments_out for d in seg["dialogue"]]
    probs = check_additions(all_turns)
    total = sum(len(d["text"]) for d in all_turns)
    script = {
        "date": date_label,
        "mode": "adapt",
        "episode_title": topic_zh,
        "episode_summary": f"改寫自 No Stupid Questions〈{ep['title']}〉，由 Peggy 與 Eric 以自然台灣中文對談呈現。",
        "source_url": ep["url"],
        "total_chars": total,
        "segments": segments_out,
        "addition_warnings": probs,
    }
    Path(out_path).write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[adapt] 完成：{len(all_turns)} turns / {total} 字 → 約 {total/280:.1f} 分鐘")
    if probs:
        print(f"[adapt] ⚠ 檢查到 {len(probs)} 處問題：{probs[:6]}")
    else:
        print("[adapt] ✅ 沒有譯註、沒有捏造的口誤、沒有大陸譯名")
    print(f"[adapt] 存檔：{out_path}")
    return script


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--slug", default="why-is-pig-milk-the-one-milk-we-dont-drink")
    ap.add_argument("--date", default="2026-12-06")
    ap.add_argument("--topic", default="為什麼豬奶是我們唯一不喝的奶？")
    ap.add_argument("--out", default="output/dub_script.json")
    ap.add_argument("--minutes", type=float, default=30, help="目標長度；0 = 完整不精簡")
    ap.add_argument("--adapt", action="store_true", help="改寫成 Peggy & Eric 自然中文對談（而非逐字翻譯）")
    a = ap.parse_args()
    if a.adapt:
        adapt_episode_to_couple(a.slug, a.date, a.topic, a.out, a.minutes)
    else:
        build_script(a.slug, a.date, a.topic, a.out, a.minutes)
