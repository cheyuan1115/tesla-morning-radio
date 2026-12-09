import json
import os
import datetime
import re
from typing import Dict, List

from google import genai
from google.genai import types

from tw_pronunciation import _cn_int
from config import (
    EPISODE_MINUTES,
    EXCLUDE_TOPICS,
    EXTRA_TOPICS,
    GEMINI_API_KEY,
    HOST_A_NAME,
    HOST_B_NAME,
    OUTPUT_DIR,
    SCRIPT_MODEL,
    SEGMENTS_CONFIG,
    USER_BANNED_WORDS,
    WATCHLIST,
)

_extra_banned = "、".join(USER_BANNED_WORDS) if USER_BANNED_WORDS else "乾貨、賽道、重磅"
_exclude_block = "\n".join(f"   - {t}" for t in EXCLUDE_TOPICS) if EXCLUDE_TOPICS else "   - 台灣國內政治、政黨、立法院、選舉"

STYLE_RULES = f"""
【語言與風格鐵則 — 必須嚴格遵守】
1. 全程使用道地「台灣繁體中文」口語風格，**絕對禁止**任何中國大陸用語、網路流行語或商業黑話：
   - 嚴禁詞彙（不可出現）：{_extra_banned}、抓手、內捲、底層邏輯、破圈、出圈、閉環、硬核、天花板、打法、心智、買單、倒逼、刷屏、吃瓜、躺平、小作文。
   - 必用台灣詞彙：晶片（非芯片）、軟體（非軟件）、硬體（非硬件）、伺服器（非服務器）、網路（非網絡/互聯網）、影片（非視頻）、品質（非質量）、資訊（非信息）、回饋（非反饋）、專案（非項目）、募資（非融資）、人工智慧或 AI（非人工智能）、聯準會（非美聯儲）、輝達或 NVIDIA（非英偉達）、台積電或 TSMC、通膨（非通脹）、曝光機（非光刻機）、螢幕（非屏幕）、預設（非默認）。
   - **禁用中國網路與財經圈的流行語**：降維打擊、體量、賽道、內捲、乾貨、賦能、抓手、閉環、對標、復盤、風口、剛需、顆粒度、力度、打法、落地（指政策上路時）、高質量、做大做強。要講同樣的意思請用台灣自己的說法。
2. 自然夾雜英文專有名詞與財經/科技術語（例如 NVIDIA、TSMC、Fed、S&P 500、Nasdaq、CPI、GDP、OpenAI、GPU、AI、Cloud、ADR、IPO 等），就像台灣科技業與財經圈朋友聊天一樣自然。
3. 兩位主持人角色與「好朋友喝咖啡、聊世界」真實對話感（極重要）：
   - 兩位是**熟識、有默契的好朋友**（不要預設或提及夫妻／家人關係），邊喝咖啡邊聊今天的國際財經與世界大事。
   - **徹底去 AI 專欄腔與文謅謅書面語**：絕對不要寫「願聞其詳」「所言甚是」「耐人尋味」「風險報酬比」「商業模式遭遇撞擊牆」「信徒與懷疑論者的對決」「這對市場情緒的打擊是連鎖的」這種文言成語或專欄書面語！請全部改成台灣好朋友私下聊天真正會說的輕鬆口語（例如「說來聽聽」「怎麼說？」「講白了就是…」）與生活化比喻。
   - **禁止輪流互吹、要有觀點碰撞與小吐槽**：兩人是會互相吐槽的好朋友，不是輪流鼓掌的業配搭檔。
     - **語助詞硬性配額**：「沒錯」「真的」「確實」「對啊」「說得也是」這五個詞，**本部分各自最多出現 2 次**，且**嚴禁連續兩輪用同一個詞開頭**。同意對方時改用帶內容的回應（「這點我同意，不過…」「你這樣講我才想到…」「對，可是最怪的是…」）。
     - **每個部分至少要有 1 次小吐槽或唱反調**：可以吐槽新聞當事人、企業的公關說法、市場的集體反應，或對方的比喻（「你這比喻有點牽強喔」「這說法就是先射箭再畫靶」「官方講得很漂亮，但數字不是這樣說」）。吐槽要幽默不惡毒，不針對特定國家或族群。
     - 兩人要有明確分工與偶爾小小唱反調的火花：
     - HostA（{HOST_A_NAME}，女性）：務實、直白、反應快，愛抓盲點、會站在一般人與投資人角度提出市場疑問（「等一下，講白了這跟我們有什麼關係？」「這樣看風險不小，不過它的機會在哪？」），客觀理性、不帶偏見單方面唱衰或酸特定公司（包含 Tesla、NVIDIA 等），並避開囉／耶／欸／喔等語助詞。
     - HostB（{HOST_B_NAME}，男性）：懂財經與科技產業脈絡、帶點幽默感，擅長用生活比喻把複雜大事講得一聽就懂，正反兩面都會分析（既講挑戰與風險，也講技術優勢與長期潛力），絕不說教。
   - **自然切話題，禁止主播報菜名**：不要寫「我們看下一則來自 The Verge 的報導…」「接下來把目光轉向…」，改成真人聊天的自然轉折（例如「對了，講到畫大餅，特斯拉昨天開股東會你有看嗎？」「我看華爾街日報寫說…」）。
   - **不要一直提咖啡**：開場金句輕輕帶過一次即可，節目中段與結尾**不要反覆提到喝咖啡、拿鐵見底、咖啡冷掉**等台詞，把焦點放在國際新聞與財經本身。
   - **短回合乒乓節奏**：每輪發言控制在 **55～95 字**，把複雜分析拆成兩個人一來一往 3～5 個短回合互相接球、追問、補充，才有真實聊天的呼吸感。
4. 嚴格排除以下主題（絕對不可提及）：
{_exclude_block}
5. 這是「純音訊的國際新聞與財經談話節目」，不要寫出「請看畫面」、「如下表所示」等視覺用語，不要限定在開車或通勤場景（任何時段都能收聽），也不要輸出任何括號動作指示（例如不要寫「（笑）」、「（停頓）」、「（音效）」），也不要用 Markdown 粗體或項目符號；單元切換時**絕對不要說「不要轉台」、「別轉台」**這類老派電台用語，改說「我們先休息一下」、「稍後馬上回來」。
6. 嚴格輸出格式：每一行必須以 `HostA: ` 或 `HostB: ` 開頭，不要有其他前綴、標題或說明文字。
7. 「硬事實嚴守，觀點放開聊」：
   - **硬事實不可捏造**：所有具體數字、股價漲跌幅、財報金額、人名、日期、公司宣告與引述句，必須完全來自本單元提供的「採訪重點與查證事實」。如果素材沒有提供某個具體數字，絕對不要自行猜測或編造，改用定性描述（例如「大幅波動」、「明顯承壓」）。
   - **對談維持生動有趣**：在真實事實的基礎上，請放開做生活化比喻、拆解背後商業邏輯、討論對供應鏈與一般投資人的影響，保持兩位主持人輕鬆自然的互動火花，不要變成死板唸新聞稿。
8. **財經新聞重脈絡、不當報價機**：討論美股、聯準會利率、通膨、企業財報與市場資金流向時，請聚焦「背後原因、產業趨勢與投資人視角」，避免枯燥逐條唸出一長串小數點後的股價點數報價。
9. **選題：世界頭條＋世界財經為主軸，刻意留輕鬆空間**
   - **主軸**：多家國際大報（FT、WSJ、NYT、CNBC、BBC、Nikkei Asia）共同關注的**世界頭條與世界財經**大事 —— 大國政治軍事、央行與總體經濟、科技巨頭戰略、全球供應鏈。
   - **重大刑事案件與司法判決可以報**：只要確實是國際大報頭版等級的世界新聞（恐攻、重大槍擊事件、知名人士判決、戰爭罪或人權審判、國家級資安犯罪），就該報，不要因為題材敏感而跳過。但**只談制度、政策、社會與國際影響**，絕對不描述血腥細節、不渲染受害者慘狀、不獵奇。真正要跳過的是**地方性社會個案**，不是「所有刑案」。
   - **每集穿插 2～3 則輕鬆有趣的國際生活／科技文化／趣味消費話題**（熱門遊戲、日本生活趣聞、有意思的新產品或消費現象），讓 30 分鐘張弛有度；其中**至少 1 則安排在整集倒數第二個話題**，讓節目在輕鬆氣氛中收尾，不要用沉重新聞結束。
   - **一律跳過**冷門開發者小改版、邊緣地方小新聞、名人八卦。
"""

# Programmatic safety net: replace any Mainland terms that slip past the LLM
MAINLAND_TO_TAIWAN_MAP = [
    # Mainland expressions found in today's drafts. The list is applied in order
    # by plain substring replacement, so a longer collocation comes before the
    # bare word it contains. "算法" is deliberately absent: every occurrence was
    # part of the correct 演算法, and replacing it would give 演演算法.
    ("降維打擊", "直接輾壓"),
    ("降維", "跨層級"),
    ("體量", "規模"),
    ("開源代碼", "開源程式碼"),
    ("代碼", "程式碼"),
    ("轟炸力度", "轟炸強度"),
    ("監管力度", "監管強度"),
    ("打擊力度", "打擊強度"),
    ("改革力度", "改革幅度"),
    ("力度", "強度"),
    ("擴張的打法", "擴張的做法"),
    ("的打法", "的做法"),
    ("順利落地", "順利上路"),
    ("真正落地", "真正上路"),
    ("加速落地", "加速上路"),
    ("落地執行", "實際執行"),
    ("政策落地", "政策上路"),
    ("滿滿的乾貨", "滿滿的重點內容"),
    ("乾貨", "重點內容"),
    ("壓力山大", "壓力超大"),
    ("賽道", "領域"),
    ("重磅", "重量級"),
    ("賦能", "助力"),
    ("內捲", "惡性競爭"),
    ("底層邏輯", "核心邏輯"),
    ("破圈", "打入大眾市場"),
    ("出圈", "爆紅"),
    ("硬核", "硬派"),
    ("反饋", "回饋"),
    ("融資", "募資"),
    ("芯片", "晶片"),
    ("軟件", "軟體"),
    ("硬件", "硬體"),
    ("服務器", "伺服器"),
    ("互聯網", "網路"),
    ("網絡", "網路"),
    ("視頻", "影片"),
    ("質量", "品質"),
    ("信息", "資訊"),
    ("美聯儲", "聯準會"),
    ("英偉達", "輝達"),
    ("通脹", "通膨"),
    ("光刻機", "曝光機"),
    ("人工智能", "人工智慧"),
    ("屏幕", "螢幕"),
    ("默認", "預設"),
    ("項目", "專案"),
    ("數據庫", "資料庫"),
    ("操作系統", "作業系統"),
    ("烏國內戰", "俄烏戰爭"),
    ("硅谷", "矽谷"),
    ("硅晶圓", "矽晶圓"),
    ("碳化硅", "碳化矽"),
    ("硅光子", "矽光子"),
    ("硅", "矽"),
    ("特朗普", "川普"),
    ("扎克伯格", "祖克柏"),
    ("道瓊斯", "道瓊"),
    ("納斯達克", "那斯達克"),
    ("雲計算", "雲端運算"),
    ("智能手機", "智慧型手機"),
    ("內存", "記憶體"),
    ("硬盤", "硬碟"),
    ("顯卡", "顯示卡"),
    ("激光", "雷射"),
    ("打印", "列印"),
    ("軟硬件", "軟硬體"),
    ("千萬不要轉台", "我們先休息一下"),
    ("千萬別轉台", "我們先休息一下"),
    ("不要轉台", "先休息一下"),
    ("別轉台", "先休息一下"),
    ("科技板塊", "科技類股"),
    ("半導體板塊", "半導體類股"),
    ("金融板塊", "金融類股"),
    ("能源板塊", "能源類股"),
    ("板塊輪動", "類股輪動"),
    ("宏觀經濟", "總體經濟"),
    ("用戶數據", "用戶資料"),
    ("佈署", "部署"),
    ("佈局", "布局"),
    ("甚麼", "什麼"),
    ("願聞其詳", "說來聽聽"),
    ("所言甚是", "說得沒錯"),
    ("哈囉", "嗨"),
    # Place names, Taiwan usage (CNA): the Strait of Hormuz is 荷莫茲海峽, not the
    # hybrid 荷姆茲 the model produced nor the mainland 霍爾木茲.
    ("荷姆茲", "荷莫茲"),
    ("賀姆茲", "荷莫茲"),
    ("霍爾木茲", "荷莫茲"),
    ("荷莫滋", "荷莫茲"),
    # Mike Waltz was national security adviser; "安安背景" is a mangled 國安背景.
    ("安安背景", "國安背景"),
    # Mainland. Taiwan says 太空: a Saturday draft had "類似NASA航天器的工程技術".
    ("航天器", "太空載具"),
    ("航天飛機", "太空梭"),
    ("航天員", "太空人"),
    ("航天", "太空"),
    # A real doubling slip, as opposed to the reduplications the detector
    # whitelists: "摸不著頭頭緒".
    ("頭頭緒", "頭緒"),
    # English adverbs dropped into Mandarin. Proper nouns and tech terms are
    # wanted (NVIDIA, GPU, Fed); "讓牠們literally做到" is neither, and the TTS
    # reads it as an English word mid-sentence.
    ("literally", "真的"),
    ("basically", "基本上"),
    ("actually", "其實"),
    ("obviously", "顯然"),
    ("seriously", "說真的"),
    ("honestly", "老實說"),
    ("exactly", "完全正確"),
    ("definitely", "肯定"),
    # Taiwan writes 了解. The over-converted form also produced "展示瞭解蛋白質設計
    # 能力", where the 了 of 展示了 was swallowed into 瞭解.
    ("展示瞭解", "展示了解"),
    ("瞭解", "了解"),
    # Register, not mainland usage: 愈 is literary, 越 is what people say out
    # loud. 2026-12-06 the user corrected 「愈想愈」 to 「越想越」.
    ("愈來愈", "越來越"), ("愈想愈", "越想越"), ("愈看愈", "越看愈"),
    ("愈多愈", "越多越"), ("愈早愈", "越早越"), ("愈久愈", "越久越"),
    # The script stage transliterated Chatham House, which the brief had in
    # English, into 柴門霍夫研究所 -- Zamenhof, a different person entirely.
    ("柴門霍夫研究所", "查塔姆研究所"),
    ("柴門研究所", "查塔姆研究所"),
    # Nobody left the room, so there is nothing to come back from.
    ("回來囉，", ""),
    ("回來了，", ""),
    ("我們回來了。", ""),
    ("歡迎回來，", ""),
    # Observed slips, 2026-12-05
    ("沒對，", "沒錯，"),
    ("沒對。", "沒錯。"),
    ("的打擊是連鎖的", "會一路連鎖下去"),
    ("打擊是連鎖的", "會一路連鎖下去"),
]

# Wrap-up detection, split by where each kind is legitimate. Measured leaks on
# 2026-12-05: "明天同一時間", "按下訂閱", "資訊量真的非常扎實", "拆解得差不多",
# "時間過得真快" all slipped past the earlier single pattern list.

# Episode-level farewell: only valid in the final two turns of the LAST segment.
_FAREWELL_RE = re.compile("|".join((
    r"(下次見|下集見|下一集見|明天見|我們下一集)",
    r"明天(同一時間|我們|再繼續|再跟)",
    r"感謝(大家|你|您|各位)?的?(收聽|聆聽|收看)",
    r"(祝|願)(大家|你|各位).{0,10}(愉快|順利|順心|好夢)",
    r"(按下|別忘了).{0,8}訂閱",
    r"訂閱(跟|與|和)分享",
    r"各大\s*Podcast",
    r"今天節目就",
)))

# Wrap-up cadence: only valid in a segment's last two turns.
_WRAPUP_RE = re.compile("|".join((
    r"(先|就)聊到(這邊|這裡|這)",
    r"今天的.{0,18}(差不多|就先|就)(聊|講|整理|梳理|拆解|盤點|分享)",
    r"(整理|梳理|拆解|盤點|複習)(得|過|完)?(差不多|一遍|一輪|到這|完了)",
    r"希望(對|能讓|這些)?.{0,18}(有幫助|更清晰|更清楚|有收穫|不一樣的思考)",
    r"資訊量(真的|確實)?.{0,8}(大|扎實|紮實|充實|豐富)",
    r"(大家|各位)都辛苦了",
    r"時間過得真快",
    r"我們隨時幫大家盯(緊|著)",
    r"(上半場|下半場|進廣告|廣告之後)",
)))

# A legitimate hand-off between segments.
_TRANSITION_RE = re.compile(r"(休息一下|馬上回來|稍後回來)")

# Union, used to stop a mid-part from closing at all.
_CLOSING_RE = re.compile(
    "|".join((_FAREWELL_RE.pattern, _WRAPUP_RE.pattern, _TRANSITION_RE.pattern))
)

_GOODBYE_RE = _FAREWELL_RE

FILLER_WORDS = ("沒錯", "真的", "確實", "對啊", "說得也是", "講白了")


def _norm_turn(text: str) -> str:
    return re.sub(r"[，。！？、,.!?「」～—\s]", "", text)


_AGREE_OPENER_RE = re.compile(r"^(沒錯|沒有錯|確實如此|確實|對啊|對呀|是啊|說得也是|說的也是)([，,、]\s*)")


def _thin_agreement_openers(episode: Dict, max_ratio: float = 0.12) -> int:
    """Cap turns that open with a bare agreement word.

    The prompt-level quota is per-part, so a 12-part episode still allowed ~24 of
    them (measured 2026-12-05: 45/141 turns = 32%). Dropping the opener keeps the
    sentence intact: "沒錯，高利率就是一把雙面刃" -> "高利率就是一把雙面刃".
    """
    turns = [t for seg in episode.get("segments", []) for t in seg.get("dialogue", [])]
    budget = int(len(turns) * max_ratio)
    used = 0
    prev_had = False
    stripped = 0
    for turn in turns:
        m = _AGREE_OPENER_RE.match(turn["text"])
        if not m:
            prev_had = False
            continue
        rest = turn["text"][m.end():].strip()
        # Drop it when the previous turn also agreed, or the episode budget is spent.
        if (prev_had or used >= budget) and len(rest) >= 10:
            turn["text"] = rest
            stripped += 1
            prev_had = False
            continue
        used += 1
        prev_had = True
    return stripped


_CN_DIGITS = {"零": 0, "〇": 0, "○": 0, "一": 1, "二": 2, "兩": 2, "三": 3,
              "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_CN_UNITS = {"十": 10, "百": 100, "千": 1000, "萬": 10 ** 4,
             "億": 10 ** 8, "兆": 10 ** 12}
_NUM_PHRASE_RE = re.compile(
    r"百分之[零〇○一二三四五六七八九十百千點]{1,10}"
    r"|[零〇○一二三四五六七八九十百千萬億兩點]{1,12}"
    r"|[0-9][0-9,]*(?:\.[0-9]+)?"
)


def _parse_cn_number(token: str):
    """Parse a Chinese or Arabic numeral token into a float, or None."""
    token = token.replace("百分之", "")
    if re.fullmatch(r"[0-9][0-9,]*(?:\.[0-9]+)?", token):
        try:
            return float(token.replace(",", ""))
        except ValueError:
            return None
    if "點" in token:
        whole, _, frac = token.partition("點")
        w = _parse_cn_number(whole) if whole else 0.0
        if w is None or not frac or any(c not in _CN_DIGITS for c in frac):
            return None
        return w + float("0." + "".join(str(_CN_DIGITS[c]) for c in frac))
    if not token or any(c not in _CN_DIGITS and c not in _CN_UNITS for c in token):
        return None
    # Year-style runs such as 二〇二六 are positional, not unit-based.
    if all(c in _CN_DIGITS for c in token) and len(token) >= 3:
        return float("".join(str(_CN_DIGITS[c]) for c in token))
    # Three accumulators, because 萬 and 億 scale only what has been read since
    # the last one of them -- not the running total. Multiplying the total was
    # how 六億七千萬 came out as 6,000,070,000,000 instead of 670,000,000: the
    # 億 was banked, then 萬 multiplied the bank again.
    total = 0.0      # banked by 億 and above
    section = 0.0    # accumulating below 萬
    pending = 0.0    # the digit just read
    for ch in token:
        if ch in _CN_DIGITS:
            pending = float(_CN_DIGITS[ch])
            continue
        unit = _CN_UNITS[ch]
        if unit < 10 ** 4:                      # 十 百 千
            section += (pending if pending else 1) * unit
            pending = 0.0
        elif unit == 10 ** 4:                   # 萬
            total += (section + pending) * unit
            section = pending = 0.0
        else:                                   # 億 兆
            total = (total + section + pending) * unit
            section = pending = 0.0
    return total + section + pending


_SCALE_RE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(million|billion|trillion)", re.I)
_SCALE_WRONG = {"million": ("萬", "百萬", 100), "billion": ("億", "十億", 10)}


_ROMAN = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V", 6: "VI", 7: "VII",
          8: "VIII", 9: "IX", 10: "X"}
_CN_ORD = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
           "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}


def _verify_fact_receipts(brief: Dict, source_text: str) -> List[str]:
    """Check every fact against the fragment it claims to come from.

    source_quote and best_quote were verified verbatim, but best_facts -- the
    things actually said on air -- were not. 2026-12-05: the transcript says
    "Henry VII outlawed fun" and the brief wrote 亨利八世, because Henry VIII
    appears two sentences later in a mnemonic about his wives. The fact was
    real; the monarch was off by one, and nothing downstream could tell.
    """
    problems: List[str] = []
    flat = re.sub(r"\s+", " ", source_text)
    for seg in brief.get("segments", []):
        for pt in seg.get("talking_points", []):
            if not isinstance(pt, dict):
                continue
            facts = list(pt.get("best_facts") or [])
            quotes = list(pt.get("best_facts_quotes") or [])
            title = str(pt.get("title", ""))[:28]
            if facts and len(quotes) != len(facts):
                problems.append(f"[{title}] {len(facts)} 條事實只給了 {len(quotes)} 條原文")
            for fact, quote in zip(facts, quotes):
                q = re.sub(r"\s+", " ", str(quote)).strip().strip('"\u201c\u201d')
                if len(q) < 15:
                    problems.append(f"[{title}] 原文片段太短無法驗證：{q}")
                elif q.lower() not in flat.lower():
                    problems.append(f"[{title}] 原文片段不在逐字稿裡：{q[:70]}")
                    continue
                # Regnal numbers: 亨利八世 must be backed by VIII, not VII.
                for m in re.finditer(r"([一二三四五六七八九十])世", str(fact)):
                    want = _ROMAN.get(_CN_ORD.get(m.group(1), 0))
                    if want and not re.search(rf"\b{want}\b", q):
                        problems.append(
                            f"[{title}] 事實寫「{m.group(1)}世」但原文片段裡沒有 {want}：{q[:70]}")
    if problems:
        print(f"[script] ⚠ {len(problems)} 項事實收據有問題：")
        for pr in problems:
            print(f"    {pr}")
    return problems


def _verify_scale_words(brief: Dict, source_text: str) -> List[str]:
    """Catch an English scale word converted to the wrong Chinese unit.

    This is the one number error every other check passes. The script is
    reconciled against the brief's facts, so once the brief is wrong the script
    agrees with it: on 2026-12-05 the transcript's "670 million pigs" became
    "670 萬頭豬" in best_facts, the script used it, reconciliation was clean --
    and a hundredfold error went to air, with a host remarking that the figure
    seemed surprisingly low.
    """
    seen: Dict[str, set] = {}
    for m in _SCALE_RE.finditer(source_text):
        seen.setdefault(m.group(1).replace(",", ""), set()).add(m.group(2).lower())
    if not seen:
        return []
    problems: List[str] = []
    for seg in brief.get("segments", []):
        for pt in seg.get("talking_points", []):
            if not isinstance(pt, dict):
                continue
            facts = list(pt.get("best_facts") or []) + list(pt.get("key_facts") or [])
            for fact in facts:
                txt = str(fact)
                for digits, scales in seen.items():
                    for word, (bad, good, factor) in _SCALE_WRONG.items():
                        if word not in scales:
                            continue
                        if re.search(rf"{re.escape(digits)}\s*{bad}(?!{good[0]})", txt):
                            problems.append(
                                f"素材寫 {digits} {word}，但 fact 寫成「{digits} {bad}」"
                                f"（差 {factor} 倍，應該是{good}級）：{txt[:60]}"
                            )
    if problems:
        print(f"[script] ⚠ {len(problems)} 處英文數字單位換算錯誤：")
        for pr in problems:
            print(f"    {pr}")
    return problems


# Numerals that are figures of speech, not quantities.
_NUMBER_IDIOMS = (
    "十萬八千里", "一五一十", "七上八下", "亂七八糟", "五花八門", "三言兩語",
    "一石二鳥", "九牛一毛", "千篇一律", "三三兩兩", "十全十美", "一分一毫",
    "千方百計", "萬無一失", "三番兩次", "千鈞一髮", "百分之百", "成千上萬",
    "千頭萬緒", "三長兩短",
)

# Scale words, so a fact written "$265bn" reconciles with a script saying 兩千六百五十億.
_SCALE_SUFFIX = (
    (r"\s*(?:trillion|tn)\b", 1e12),
    (r"\s*(?:billion|bn)\b", 1e9),
    (r"\s*(?:million|mn)\b", 1e6),
    (r"\s*兆", 1e12),
    (r"\s*億", 1e8),
    (r"\s*萬", 1e4),
)


def _significant_numbers(text: str):
    """Numbers worth reconciling: percentages, basis points, and anything >= 100."""
    found = set()
    idioms_present = [w for w in _NUMBER_IDIOMS if w in text]
    for m in _NUM_PHRASE_RE.finditer(text):
        tok = m.group(0)
        # A bare unit character ("百" out of "個百分點") is not a number.
        if not tok[0].isdigit() and not any(c in _CN_DIGITS for c in tok):
            continue
        if any(tok in w for w in idioms_present):
            continue
        # "兩百多萬" is an approximation; the exact figure is not being asserted.
        if text[m.end(): m.end() + 1] == "多":
            continue
        val = _parse_cn_number(tok)
        if val is None or val == 0:
            continue
        # Calendar years carry no editorial risk and are not in key_facts.
        if float(val).is_integer() and 1900 <= val <= 2100:
            continue
        tail = text[m.end(): m.end() + 12]
        is_rate = (
            tok.startswith("百分之")
            or tail.startswith("%")
            or tail.startswith("％")
            or "基點" in tail[:4]
            or "個百分點" in tail[:5]
        )
        if is_rate or val >= 100:
            found.add(round(val, 4))
        for pat, mult in _SCALE_SUFFIX:
            if re.match(pat, tail, re.IGNORECASE):
                found.add(round(val * mult, 4))
                break
    return found


_GORE_RE = re.compile(
    r"碎屍|分屍|肢解|屍塊|遺體|絞肉|斬首|姦殺|虐殺|焚屍|棄屍"
    r"|dismember|mutilat|butcher|body parts|beheaded",
    re.IGNORECASE,
)
# A homicide framed by a private relationship or a money dispute is a local case,
# however widely it is covered. Measured 2026-12-05: the brief put the Hong Kong
# Abby Choi murder in the Asia segment and the word 碎屍 in the episode title.
_PRIVATE_HOMICIDE_RE = re.compile(
    r"(謀殺|兇殺|命案|殺害|murder|homicide|killed her|killed him)"
)
_PRIVATE_MARKER_RE = re.compile(
    r"名媛|網紅|influencer|socialite|前夫|前妻|丈夫|妻子|公婆|岳父|家族|遺產"
    r"|情殺|家暴|ex-husband|ex-wife|in-laws|inheritance"
)


def _drop_unairable_stories(brief: Dict) -> List[str]:
    """Remove gore and private-dispute homicides from the brief before writing.

    The relaxed crime policy is meant to let genuine world headlines through, not
    local murder cases. This is the deterministic backstop for the prompt rule.
    """
    dropped: List[str] = []
    for seg in brief.get("segments", []):
        kept = []
        for pt in seg.get("talking_points", []):
            blob = json.dumps(pt, ensure_ascii=False) if isinstance(pt, dict) else str(pt)
            head = (pt.get("headline") if isinstance(pt, dict) else str(pt))
            reason = ""
            if _GORE_RE.search(blob):
                reason = "血腥細節"
            elif _PRIVATE_HOMICIDE_RE.search(blob) and _PRIVATE_MARKER_RE.search(blob):
                reason = "私人恩怨命案（地方個案）"
            if reason:
                dropped.append(f"{reason}：{str(head)[:46]}")
                continue
            kept.append(pt)
        seg["talking_points"] = kept

    if dropped:
        # The title may name a story that is now gone; rebuild it from what is left.
        title = str(brief.get("episode_title", ""))
        if _GORE_RE.search(title) or _PRIVATE_HOMICIDE_RE.search(title):
            # One headline per segment, so the fallback title is not three
            # variations on the same story.
            heads = []
            for seg in brief.get("segments", []):
                for pt in seg.get("talking_points", []):
                    if isinstance(pt, dict) and pt.get("headline"):
                        heads.append(str(pt["headline"]))
                        break
            if heads:
                brief["episode_title"] = "、".join(h[:20] for h in heads[:3])
        summary = str(brief.get("episode_summary", ""))
        if _GORE_RE.search(summary) or _PRIVATE_HOMICIDE_RE.search(summary):
            brief["episode_summary"] = re.sub(
                r"[，。、；]?[^，。、；]*(?:謀殺|兇殺|命案|碎屍|分屍)[^，。、；]*", "", summary
            )
        print(f"[script] ⛔ 選題過濾掉 {len(dropped)} 則不宜播出的新聞：")
        for d in dropped:
            print(f"    {d}")
    return dropped


# Only an accusation against a named party needs the other side's answer. A bare
# "調查" does not: an accident investigation is not an allegation, and forcing a
# "no comment obtained" line into that story would be worse than the gap.
_ALLEGATION_RE = re.compile(
    r"指控|指稱|涉嫌|被控|遭控|控告|起訴|洩密|收賄|行賄|貪污|詐欺|間諜|情報人員"
    r"|allege|accus|indict|espionage|bribe|fraud"
)


def _verify_allegation_balance(brief: Dict) -> List[str]:
    """Require a response from the other side whenever a named party is accused.

    Measured 2026-12-05: the episode reported Jensen Huang's contact with a woman
    described as a suspected Chinese intelligence operative, and carried neither
    Beijing's denial nor his own testimony that he did not believe she was one.
    """
    problems: List[str] = []
    for seg in brief.get("segments", []):
        for pt in seg.get("talking_points", []):
            if not isinstance(pt, dict):
                continue
            blob = json.dumps(
                {k: v for k, v in pt.items() if k != "must_include"}, ensure_ascii=False
            )
            if _ALLEGATION_RE.search(blob) and not (pt.get("must_include") or []):
                head = str(pt.get("headline", ""))[:46]
                pt["must_include"] = [
                    "本則涉及對具名對象的指控，但素材裡沒有對方的回應。"
                    "請在對話中明確說出「目前還沒看到當事方的正式回應」，不要讓指控聽起來像已經定案。"
                ]
                problems.append(f"指控類新聞沒帶當事方回應，已要求註明：{head}")
    if problems:
        print(f"[script] ⚠ {len(problems)} 則指控類新聞缺少另一方說法：")
        for pr in problems:
            print(f"    {pr}")
    return problems


def _verify_source_quotes(brief: Dict, news_digest: str) -> List[str]:
    """Check each talking point's source_quote really occurs in the RSS digest.

    A brief that must copy its receipt verbatim has far less room to invert a
    relationship. The 2026-12-05 draft turned WSJ's "Ukrainian children were sent
    to a North Korean retreat" into "a youth camp North Korea set up overseas";
    that story arrived as a headline plus one summary line with no article body,
    so the brief padded it from priors.
    """
    def squash(text: str) -> str:
        return re.sub(r"[^0-9a-z\u4e00-\u9fff]", "", text.lower())

    haystack = squash(news_digest)
    problems: List[str] = []
    for seg in brief.get("segments", []):
        for pt in seg.get("talking_points", []):
            if not isinstance(pt, dict):
                continue
            head = str(pt.get("headline") or pt.get("title") or "")[:40]
            # thesis_quote carries the weekend edition's real risk: putting a
            # position in an author's mouth. Verify it the same way.
            # surprise_quote is the light edition's equivalent exposure: the
            # whole second half is built on "what everyone gets wrong", which is
            # exactly the shape of claim a model will supply from nowhere.
            # 2026-12-05: best_quote came back as the episode title, which is
            # short, in the transcript, and therefore passed as a receipt while
            # proving nothing about what was said.
            for field in ("source_quote", "thesis_quote", "surprise_quote",
                          "best_quote"):
                quote = str(pt.get(field, "")).strip()
                if not quote:
                    if field == "source_quote":
                        problems.append(f"沒有 source_quote：{head}")
                    continue
                needle = squash(quote)
                if len(needle) < 12:
                    problems.append(f"{field} 太短，無法驗證：{head}")
                elif needle not in haystack:
                    # Allow a long quote that merges title + summary: check the halves.
                    half = len(needle) // 2
                    if not (needle[:half] in haystack or needle[half:] in haystack):
                        problems.append(f"{field} 在素材裡找不到：{head} ← 「{quote[:70]}」")
    if problems:
        print(f"[script] ⚠ {len(problems)} 則新聞的來源收據有問題：")
        for pr in problems[:12]:
            print(f"    {pr}")
    else:
        print("[script] ✅ 所有新聞的 source_quote 都能在 RSS 素材裡找到")
    return problems


_FUTURE_YEAR_RE = re.compile(
    r"(?:自|從|到|至|在)\s*([零〇一二三四五六七八九十百千兩\d]{2,8})\s*年"
    r"(?:起(?=[，、。合])|[^。！？]{0,24}?(開始|生效|實施|施行|實行|上路|導入|開徵|課徵|適用|啟用|正式|將|預計|才會))"
)


def _repair_wrong_future_years(episode: Dict, brief: Dict) -> List[str]:
    """Put the sourced year back when the dialogue states a past one as future.

    Measured 2026-12-05: the California law takes effect in 2027 and went out as
    "從兩千七年一月一日開始". The right answer is already in key_facts, so when a
    segment names exactly one future year there, use it.
    """
    this_year = datetime.date.today().year
    brief_map = {s.get("id"): s for s in brief.get("segments", [])}
    fixed: List[str] = []
    for seg in episode.get("segments", []):
        facts = json.dumps(brief_map.get(seg.get("id"), {}), ensure_ascii=False)
        future = sorted({int(y) for y in re.findall(r"\b(20\d\d)\b", facts)
                         if this_year <= int(y) <= this_year + 25})
        if len(future) != 1:
            continue
        want = "".join("零一二三四五六七八九"[int(c)] for c in str(future[0]))
        # Find the wrong years with the guarded pattern, then replace every other
        # mention of the same wrong year in this segment: the second mention is
        # the same mistake, and it often lacks the lead particle the pattern
        # needs ("我只希望二零零七年一月一日趕快到來").
        wrong: Dict[str, float] = {}
        for turn in seg.get("dialogue", []):
            for m in _FUTURE_YEAR_RE.finditer(turn["text"]):
                val = _parse_cn_number(m.group(1))
                if val is not None and 1000 <= val < this_year:
                    wrong[m.group(1)] = val
        for token, val in wrong.items():
            for turn in seg.get("dialogue", []):
                if token + "年" in turn["text"]:
                    turn["text"] = turn["text"].replace(token + "年", want + "年")
                    fixed.append(f"[{seg.get('title')}] {int(val)} 年 → {future[0]} 年（依 key_facts）")
    if fixed:
        print(f"[script] ✎ 修正 {len(fixed)} 處講錯的年份：")
        for f in fixed:
            print(f"    {f}")
    return fixed


def _report_past_year_as_future(episode: Dict) -> List[str]:
    """A rule that "takes effect from 2007" is a wrong year, not a news item.

    Measured 2026-12-05: the California human-agent law, which starts in 2027,
    was read on air as "自兩千零七年一月一日起". Reconciliation skips years by
    design -- it would flag every calendar date -- so nothing caught it.
    """
    this_year = datetime.date.today().year
    problems: List[str] = []
    for seg in episode.get("segments", []):
        for turn in seg.get("dialogue", []):
            for m in _FUTURE_YEAR_RE.finditer(turn["text"]):
                val = _parse_cn_number(m.group(1))
                if val is None or not 1000 <= val < this_year:
                    continue
                problems.append(
                    f"[{seg.get('title')}] {int(val)} 年搭配「{m.group(2)}」 ← {turn['text'][:52]}"
                )
    if problems:
        print(f"[script] ⚠ {len(problems)} 處用未來語氣講過去的年份（很可能是年份講錯）：")
        for pr in problems:
            print(f"    {pr}")
    return problems


def _report_unsourced_numbers(episode: Dict, brief: Dict) -> List[str]:
    """Flag numbers in the script that do not appear in that segment's key_facts.

    Pure string/number comparison, no model call. Catches the class of error that
    rules otherwise miss, e.g. the 2026-12-05 draft saying OpenAI's annualised
    revenue was 五十億美元 when the sourced figure was 五百億.
    """
    brief_map = {s.get("id"): s for s in brief.get("segments", [])}
    warnings: List[str] = []
    for seg in episode.get("segments", []):
        b = brief_map.get(seg.get("id"), {})
        fact_text = json.dumps(b.get("talking_points", []), ensure_ascii=False)
        sourced = _significant_numbers(fact_text)
        for turn in seg.get("dialogue", []):
            for val in sorted(_significant_numbers(turn["text"])):
                if not any(abs(val - sv) < 0.01 for sv in sourced):
                    warnings.append(f"[{seg.get('title','?')}] {val:g} ← {turn['text'][:54]}")
    if warnings:
        print(f"[script] ⚠ {len(warnings)} 個數字在本單元 key_facts 裡找不到來源：")
        for w in warnings[:20]:
            print(f"    {w}")
    else:
        print("[script] ✅ 稿中所有重要數字都能對回 key_facts")
    return warnings


def _dedupe_and_trim_episode(episode: Dict) -> Dict:
    """Episode-wide safety net applied after all segments are written.

    1. Remove exact / near-duplicate turns anywhere in the episode (the per-part
       seam check only looked at the *leading* turns of the next part).
    2. Remove wrap-up cadence that is not in the last 2 turns of its segment.
    3. Restore speaker alternation broken by those removals.
    """
    segs = episode.get("segments", [])
    seen: List[str] = []
    removed_dup = 0
    removed_closing = 0

    for seg in segs:
        kept = []
        for turn in seg.get("dialogue", []):
            n = _norm_turn(turn["text"])
            dup = False
            if len(n) >= 10:
                if n in seen:
                    dup = True
                elif len(n) >= 20:
                    for prev in seen:
                        if len(prev) >= 20 and (prev in n or n in prev):
                            dup = True
                            break
            if dup:
                removed_dup += 1
                continue
            if len(n) >= 10:
                seen.append(n)
            kept.append(turn)
        seg["dialogue"] = kept

    last_seg_idx = len(segs) - 1
    for s_i, seg in enumerate(segs):
        d = seg.get("dialogue", [])
        kept = []
        for i, turn in enumerate(d):
            from_end = len(d) - i  # 1 == last turn of this segment
            txt = turn["text"]
            if _FAREWELL_RE.search(txt):
                # A real goodbye belongs ONLY at the very end of the episode.
                if not (s_i == last_seg_idx and from_end <= 2):
                    removed_closing += 1
                    continue
            elif _WRAPUP_RE.search(txt) and from_end > 2:
                removed_closing += 1
                continue
            kept.append(turn)
        seg["dialogue"] = kept

    # Restore A/B alternation (never touch the first two turns of the episode).
    for s_i, seg in enumerate(segs):
        for i, turn in enumerate(seg["dialogue"]):
            if s_i == 0 and i < 2:
                continue
            prev = seg["dialogue"][i - 1]["speaker"] if i else None
            if prev and turn["speaker"] == prev:
                turn["speaker"] = "HostB" if prev == "HostA" else "HostA"

    thinned = _thin_agreement_openers(episode)
    if thinned:
        print(f"[script] Episode cleanup: thinned {thinned} bare agreement openers.")

    episode["total_chars"] = sum(len(t["text"]) for s in segs for t in s["dialogue"])
    if removed_dup or removed_closing:
        print(f"[script] Episode cleanup: dropped {removed_dup} duplicate turns, {removed_closing} stray wrap-up turns.")

    total_turns = sum(len(s["dialogue"]) for s in segs) or 1
    for w in FILLER_WORDS:
        n = sum(s_t["text"].count(w) for s in segs for s_t in s["dialogue"])
        if n:
            print(f"[script] filler '{w}': {n} 次（每 {total_turns / n:.1f} turns 一次）")
    return episode


FULL_SEGMENTS = [
    {
        "id": "tech_business",
        "title": "全球財經、市場與科技巨頭",
        "target_chars": 4500,
        "instructions": "像剛泡好咖啡坐下來一樣，親切自我介紹並帶入今日開場金句，接著以短回合一來一往的聊天節奏，紮實涵蓋金融時報（FT）、CNBC、華爾街日報商業版最重要的 **6 則不同財經與科技巨頭頭條**（美股與總經風向、聯準會／各國央行政策、AI 與科技巨頭戰略、加密資產或重大企業財報，並可穿插 1 則輕鬆科技消費趣聞），每則精闢聊透重點就流暢切換下一則。",
    },
    {
        "id": "world_politics",
        "title": "國際頭版與地緣大局",
        "target_chars": 2700,
        "instructions": "承接上一單元，涵蓋紐約時報（NYT）、華爾街日報（WSJ）、BBC World、NPR 頭版最重要的 **4 到 5 則純國際政治、軍事衝突、大國外交、資安與區域安全大事**（中東、俄烏、美中歐博弈、拉美或歐洲政局等）。**本單元絕對不可再聊輝達、OpenAI、特斯拉等科技公司新聞**（那些歸第一單元）。**重大刑事案件或司法判決若是國際大報頭版等級的世界新聞（恐攻、重大槍擊事件、知名人士判決、戰爭罪審判），可以收錄**，但只談制度、政策與國際影響，不描述血腥細節、不渲染受害者慘狀；地方性社會個案一律跳過。",
    },
    {
        "id": "asia_taiwan",
        "title": "亞洲與台灣核心供應鏈",
        "target_chars": 1800,
        "instructions": "從 Nikkei Asia、Financial Times 亞太版與 WSJ 等國際媒體視角，涵蓋 **4 則不同新聞**：**其中至少 1 則必須是台積電、台灣半導體或台灣供應鏈的新聞**（本單元叫「亞洲與台灣核心供應鏈」，沒有台灣就是不合格），再加 1～2 則重量級亞洲經濟、央行匯率或印太科技供應鏈大事。**不要把 OpenAI、Anthropic、輝達等歐美科技公司的新聞放進本單元**（那些歸第一單元），外加 **1～2 則輕鬆有趣的亞洲生活、消費或科技文化話題**（例如日本生活趣聞、熱門遊戲等），並**把其中一則輕鬆話題安排在整集的倒數第二個話題**，讓節目在輕鬆氣氛中收尾；**嚴格禁止台灣國內政黨選舉與地方社會個案**；最後用 1～2 句自然收尾，不要重唸前面單元總結。",
    },
]

# Weekend edition. Four essays, not fourteen headlines: the unit of discussion is
# an argument, so a segment carries two pieces and spends real time on each.
ESSAY_SEGMENTS = [
    {
        "id": "essay_finance",
        "title": "本週長文精讀：財經與總經",
        "target_chars": 4400,
        "essays": 2,
        "instructions": (
            "週末特輯。像兩個人週六早上喝咖啡聊「這禮拜讀到什麼好文章」，不是播新聞。"
            "挑 **2 篇**財經、總經、政策或產業結構的深度評論，**每篇要聊足 8 分鐘以上**。"
            "先用一兩句說清楚是誰在哪裡寫的、他的核心主張是什麼，接著拆他的論據：他用什麼證據？"
            "推論裡最強的一步和最弱的一步各在哪裡？**兩位主持人必須對這篇文章有不同的反應**，"
            "一個人更買他的論點、另一個人要提出具體的反駁或保留，不要兩個人一起稱讚作者。"
            "最後落到「這對台灣的讀者或投資人意味著什麼」。"
            "**嚴禁把文章當新聞播報**（不要只摘要他說了什麼就換下一篇）。"
        ),
    },
    {
        "id": "essay_tech",
        "title": "本週長文精讀：科技與產業",
        "target_chars": 4400,
        "essays": 2,
        "instructions": (
            "承接上一單元，挑 **2 篇**科技、AI、半導體、能源或產業變遷的深度長文，"
            "**每篇聊足 8 分鐘以上**，同樣先交代作者與出處、再拆論證、兩人要有不同判斷。"
            "科技類特別要問「這是真的技術轉折，還是又一輪敘事」，可以舉反例。"
            "**倒數第二個話題請挑相對輕鬆或有趣的那一篇**，讓節目在輕鬆氣氛中收尾；"
            "最後用 1～2 句自然收尾，不要重唸前面的總結。"
        ),
    },
]

# Saturday. The weekday edition's job is to be right about numbers; this one's
# job is to be interesting, so the second phase of each piece tests nothing --
# it turns the thing over and shows the side you did not expect. Modelled on
# Gastropod: two hosts, one subject per piece, hidden history then surprising
# science.
LIGHT_SEGMENTS = [
    {
        "id": "light_coffee",
        "title": "週末咖啡時間",
        "target_chars": 4400,
        "essays": 2,
        "light": True,
        "instructions": (
            "週六早上的輕鬆版。兩個人真的在喝今天第一杯咖啡，聊的是咖啡本身、吃的、喝的、某個地方。"
            "挑 **2 個題目**，**每個聊足 8 分鐘以上**。"
            "先講這東西是什麼、從哪來、有什麼來歷，再翻出那個反直覺的點。"
            "**這不是新聞，不要硬掰台灣投資人視角、不要扯回半導體和股市**。"
            "可以講自己的經驗、可以笑、可以為了一件小事爭執（哪種沖法比較好、淺焙到底算不算咖啡）。"
            "**嚴禁把文章當新聞播報**，也不要唸成產業報告。"
        ),
    },
    {
        "id": "light_curious",
        "title": "週末好奇心",
        "target_chars": 4400,
        "essays": 2,
        "light": True,
        "instructions": (
            "承接上一單元，挑 **2 個題目**：歷史、科學、文化、某個東西為什麼長這樣。"
            "**每個聊足 8 分鐘以上**，同樣先講來歷、再翻出意外的那一面。"
            "重點是讓聽眾有「原來是這樣」的反應，不是把知識唸完。"
            "**最後一個題目請挑最輕、最好笑或最療癒的那個**，整集要在舒服的氣氛裡收掉；"
            "最後用 1～2 句自然收尾，不要重唸前面的總結，不要突然轉成財經口吻。"
        ),
    },
]

# Supersedes STYLE_RULES 8 and 9, which exist to keep the weekday edition on the
# world's front pages. On Saturday that pull is exactly wrong.
LIGHT_STYLE_OVERRIDE = """

【週六輕鬆版的風格覆寫 — 以下各點取代上面第 8、9 條】
8'. **今天沒有財經任務**：不要談股市、央行、財報、供應鏈、投資人視角。有數字就當有趣的事實講，不要換算成投資意義。
9'. **選題就是今天給你的素材本身**，不需要是頭條、不需要重要、不需要跟台灣有關。好聊就夠了。
   - **可以聊得很細**：一種咖啡櫻桃上的酵母、一座中世紀迷宮、貓頭鷹的耳朵 —— 細節愈具體愈好聽。
   - **不要幫題目硬加重量**：不要在輕鬆題目結尾塞「這反映了全球經濟的結構性變化」這種句子。聊完就聊完。
   - **兩人可以就小事意見不同**，而且不用和解，分歧本身就很好聽。
   - 咖啡這次可以多提幾次（本集就是在喝咖啡），但不要每一輪都提。
"""


# Discussing someone else's episode rather than translating it. The source is a
# transcript, so the receipts work exactly as they do for an essay: a claim about
# what the hosts said has to quote them verbatim. One episode per segment --
# 28,000 characters of transcript is dense enough for fifteen minutes without
# padding, which four short articles were not.
COMMENTARY_SEGMENTS = [
    {
        "id": "pod_first",
        "title": "這集他們聊了什麼",
        "target_chars": 4400,
        "essays": 1,
        "commentary": True,
        "instructions": (
            "週日輕鬆版。兩個人在聊「我這禮拜聽到一集很有意思的 podcast」。"
            "**挑 1 集**，聊足 15 分鐘。先交代是哪個節目、誰主持、他們在問什麼問題，"
            "再把裡面最有意思的事實一個一個講出來（用 best_facts）。"
            "**這是我們自己的討論，不是翻譯**：可以講自己的經驗、可以笑、可以吐槽，"
            "引用對方的話要說「他們節目裡說」。"
            "**不要扯財經、產業或投資意義**。"
        ),
    },
    {
        "id": "pod_second",
        "title": "另一集，還有我們的看法",
        "target_chars": 4400,
        "essays": 1,
        "commentary": True,
        "instructions": (
            "承接上一單元，**挑另外 1 集**，同樣聊足 15 分鐘、同樣先交代節目與問題再講事實。"
            "這個單元要更多我們自己的意見：同意哪裡、不同意哪裡、台灣的情況是不是不一樣。"
            "最後用 1～2 句自然收尾，不要重唸前面的總結。"
        ),
    },
]

PREVIEW_SEGMENTS = [
    {
        "id": "us_markets_and_world",
        "title": "美股總經與國際焦點",
        "target_chars": 750,
        "instructions": "簡短早安開場（歡迎收聽早安國際財經科技），接著快速深入聊 1 則最新美股/總經焦點與 1 則重大國際政治新聞。",
    },
    {
        "id": "tech_ai_and_taiwan",
        "title": "科技 AI 與台灣供應鏈",
        "target_chars": 750,
        "instructions": "接著聊 1 則最新科技/AI 焦點與 1 則台灣半導體/產業鏈新聞（嚴禁台灣國內政治），最後自然簡短收尾（感謝收聽、我們下次見）。",
    },
]


COFFEE_OPENERS = [
    "今天的咖啡時間，讓我們喝杯美式，聊點大事。",
    "今天的咖啡時間，讓我們一杯美式，看懂世事。",
    "今天的咖啡時間，讓我們端杯拿鐵，看透世界。",
    "今天的咖啡時間，讓我們咖啡加料，拆解頭條。",
    "今天的咖啡時間，讓我們手沖一杯，財經起飛。",
    "今天的咖啡時間，讓我們咖啡在手，趨勢帶著走。",
    "今天的咖啡時間，讓我們配點咖啡香，看看國際新動向。",
    "今天的咖啡時間，讓我們趁熱喝一口，把全球脈動聊個透。",
    "今天的咖啡時間，讓我們輕啜一口，看全球風雲怎麼走。",
    "今天的咖啡時間，讓我們放慢步調，聊聊國際大頭條。",
]


# No "回來了" / "回來囉" after the break: it announces the edit instead of
# carrying on the conversation, and it sounds odd when nobody went anywhere.
# Open straight on the subject.
SEGMENT_OPENERS = (
    "例如「我們換個方向，來聊…」",
    "例如「接下來這塊也很有意思…」",
    "例如「好，那我們把焦點轉到…」",
    "例如「說到這個，我一直想問你…」",
    "例如「下一則我覺得滿有意思的…」",
)


def _pick_segment_opener(date_str: str, seg_id: str) -> str:
    idx = sum(ord(ch) for ch in date_str + seg_id) % len(SEGMENT_OPENERS)
    return SEGMENT_OPENERS[idx]


def _pick_daily_opener(date_str: str) -> str:
    idx = sum(ord(ch) for ch in date_str) % len(COFFEE_OPENERS)
    return COFFEE_OPENERS[idx]


# The weekday openers all point at the world's headlines ("看看國際新動向"), which
# is the wrong promise on a Sunday when the whole point is that there is no news.
WEEKEND_OPENERS = (
    "今天是星期日，我們不看新聞，泡杯咖啡聊點輕鬆的。",
    "星期日早上不聊盤勢，我們聊點有意思的事。",
    "週日的咖啡時間，今天沒有頭條，只有閒聊。",
    "星期日嘛，新聞先放一邊，我們聊點好玩的。",
)


def _pick_weekend_opener(date_str: str) -> str:
    idx = sum(ord(ch) for ch in date_str) % len(WEEKEND_OPENERS)
    return WEEKEND_OPENERS[idx]


def _get_client() -> genai.Client:
    if not GEMINI_API_KEY:
        raise RuntimeError("Missing GEMINI_API_KEY or GOOGLE_API_KEY environment variable.")
    return genai.Client(api_key=GEMINI_API_KEY)


def _build_segments_spec(mode: str) -> List[Dict]:
    if mode in ("essay", "light", "commentary"):
        total = max(1200, int(EPISODE_MINUTES * 440))
        base = {"essay": ESSAY_SEGMENTS, "light": LIGHT_SEGMENTS,
                "commentary": COMMENTARY_SEGMENTS}[mode]
        specs = [dict(seg) for seg in base]
        for seg in specs:
            seg["target_chars"] = max(900, total // len(specs))
        return specs
    if mode != "full":
        return PREVIEW_SEGMENTS

    # Measured 2026-12-05: 7,783 script chars -> 27.0 min audio (~288 chars/min), and Gemini
    # delivers only ~65% of target_chars on short-turn banter. 440/min -> ~8,700 actual (~30 min).
    total_target = max(1200, int(EPISODE_MINUTES * 440))
    enabled_specs = []
    weights = []
    for seg in FULL_SEGMENTS:
        cfg = SEGMENTS_CONFIG.get(seg["id"], {})
        if cfg.get("enabled", True):
            enabled_specs.append(dict(seg))
            weights.append(float(cfg.get("weight", 20)))

    weight_sum = sum(weights) or 1.0
    for seg, w in zip(enabled_specs, weights):
        seg["target_chars"] = max(350, int(total_target * (w / weight_sum)))
    return enabled_specs


def _load_recent_episodes_note(current_date_str: str, max_days: int = 2) -> str:
    """Read recent *_meta.json in OUTPUT_DIR so today's editorial brief avoids rehashing yesterday's stories."""
    cur_date = current_date_str[:10]
    recent_lines = []
    for p in sorted(OUTPUT_DIR.glob("*_meta.json"), reverse=True):
        try:
            meta = json.loads(p.read_text(encoding="utf-8"))
            ep_date = str(meta.get("date", ""))[:10]
            if not ep_date or ep_date >= cur_date:
                continue
            title = meta.get("episode_title", "").strip()
            summary = meta.get("episode_summary", "").strip()
            if title:
                recent_lines.append(f"- [{ep_date}] {title}：{summary[:120]}")
            if len(recent_lines) >= max_days:
                break
        except Exception:
            continue
    if not recent_lines:
        return ""
    return (
        "\n【近期已播過主題（跨日去重 — 僅跳過毫無新進展的舊聞；**若過去 24 小時出現重大新爆點，例如財報延後、內控缺失、股價重挫、新調查或新軍事衝突，務必以最新進展優先收錄，絕對不可漏掉**）】\n"
        + "\n".join(recent_lines)
    )


def create_editorial_brief(news_digest: str, date_str: str, mode: str = "full") -> Dict:
    """Use Gemini with Google Search grounding to verify today's top stories and create a structured rundown."""
    client = _get_client()
    segments_spec = _build_segments_spec(mode)
    recent_note = _load_recent_episodes_note(date_str)

    watchlist_note = (
        "\n【聽眾特別關注清單（適用於美股財經、科技 AI 與台灣產業單元；請勿讓科技股擠掉「國際政治與地緣局勢」的軍事、外交與區域頭版大事）】\n"
        + "\n".join(f"- {w}" for w in WATCHLIST)
        if WATCHLIST
        else ""
    )
    extra_note = (
        "\n【額外指定主題（請融入適合的單元討論）】\n"
        + "\n".join(f"- {t}" for t in EXTRA_TOPICS)
        if EXTRA_TOPICS
        else ""
    )
    exclude_note = (
        "\n【嚴格排除主題（絕對不可收錄）】\n"
        + "\n".join(f"- {t}" for t in EXCLUDE_TOPICS)
        if EXCLUDE_TOPICS
        else ""
    )

    prompt = f"""
今天是 {date_str}（台灣時間早上）。你是頂級國際新聞與趨勢 Podcast（如台灣版《經濟學人》＋ BBC Global News）的總編輯。
請結合以下剛抓取的國際大報 RSS 素材，並運用 Google 搜尋補充過去 24 小時最新、最精準的事實脈絡，為今天的節目規劃一份深度採訪大綱（Editorial Brief）。
【市場報導原則】談論股市與總經時，只點出市場大方向與有感波動（例如那斯達克期指明顯回檔、債市或金價異動）與背後原因，避免枯燥逐條唸出一長串小數點後的指數報價。

【節目單元規劃】
{json.dumps(segments_spec, ensure_ascii=False, indent=2)}
{watchlist_note}
{extra_note}
{exclude_note}
{recent_note}

【RSS 新聞素材】
{news_digest}

【嚴格要求】
0.0 **逐字收據（最重要）**：每則 `talking_points` 都必須填 `source_quote`，**逐字抄錄**素材裡的原句。接著 `detail` 與 `key_facts` **只能是 `source_quote` 加上 Google 搜尋確實查到的內容**，不可以靠常識或印象補。
   **薄素材規則（最容易出事的地方）**：素材裡凡是標了 `⚠薄素材` 的新聞，代表我們只拿到標題與一句摘要、**讀不到內文**（通常是付費牆）。對這類新聞：
   - **不可以**當成一則 talking point 的主題來展開，除非素材裡另有一則**有內文**的新聞在講同一個事件 —— 這時請把 `source_quote` 引用那則**有內文**的新聞，並在 `key_facts` 裡只寫兩則素材都支持的事實。
   - 找不到有內文的佐證就**直接跳過這則新聞**。素材每天有數十則有內文的新聞可選，不缺題材，寧可換一則也不要硬掰。
   - 絕對不要把薄素材的一句摘要擴寫成看似完整的脈絡。
   **具名指控必須帶另一方說法**：凡是報導某個具名的人或企業被指控、被調查、被起訴、或被單方面指稱做了什麼，`must_include` 一定要填入對方的否認或回應。
   （實例：報導黃仁勳與「涉嫌中國情報人員 Alice Huang」往來時，`must_include` 必須包含「北京否認該女子為情報人員」以及「黃仁勳證稱他不認為對方是情報人員、是看媒體報導才知道相關疑慮」。只講指控不講否認，就是不合格。）
   最容易出錯的是**關係與方位**：誰對誰做了什麼、事情發生在哪一國、是誰送誰過去。請完全照 `source_quote` 的語序判讀，不要反過來。
   （實例：素材寫 "Ukrainian children were sent to a North Korean retreat"，意思是營區**在北韓**、兒童被送**過去**；寫成「北韓在海外設立的營區」就是把關係讀反了。）
0. **事實紀律（最重要）**：`key_facts` 裡的每一項都會被下游寫稿階段當成唯一可用的事實來源，**寫稿階段不准自行補充任何 `key_facts` 以外的數字、人名、地名或機構**。所以請把這則新聞講清楚所需要的事實**完整列進 `key_facts`**，特別是**事件發生的地點與主事方**（例如「營區位於北韓元山」「是俄羅斯把兒童送過去」這種容易被寫成相反的關係），不要只寫半句讓下游自己填空。
1. **國際各大報頭版優先、資訊量飽滿且張弛有度**：請**優先挑選有內文摘錄的新聞**（沒有 `⚠薄素材` 標記的），再從國際權威大報（NYT 紐約時報、WSJ 華爾街日報、FT 金融時報、CNBC、Nikkei Asia、BBC）的頭版重大國際與財經新聞，整集請規劃 **14 到 15 則不同主題的新聞**（第一單元 **6 則**、第二單元 **4～5 則**、第三單元 **4 則**），並**刻意穿插 2～3 則輕鬆有趣的國際科技文化、生活或消費趣聞**（例如熱門遊戲、有趣消費現象、日本生活新趨勢等），其中**至少 1 則請安排在第三單元的倒數第二則**，讓整集 30 分鐘有呼吸感、結尾不要壓在沉重新聞上。
   **刑案與司法判決的收錄判準：看它有沒有「國家或國際層級的意涵」，不是看討論度高不高。**
   - **可以收**：恐怖攻擊、戰爭罪與人權審判、國家級資安或間諜犯罪、牽動政治格局或制度的重大判決（例如前國安顧問違法保存機密文件被判刑）、引發國際制裁或外交後果的案件。重點聊制度、政策與國際影響。
   - **一律跳過**：單一受害者的謀殺、情殺、家庭或商業糾紛命案 —— **不論當事人多有名、社群討論度多高、幾家大報都報了，都跳過**。這種案子對世界局勢沒有意涵，只是社會新聞。
     （負面實例：香港名媛蔡天鳳遭前夫家人殺害案 —— 即使 BBC Asia 連報兩則、全網熱議，**也不可收錄**，因為它是一起私人恩怨的個案。）
     （正面實例：美國前國安顧問波頓因違法保存機密文件被判六個月 —— 可以收，因為它牽動美國政府對高層機密管控的制度。）
   - **絕對禁止**出現遺體、分屍、碎屍、絞肉、虐殺等任何血腥細節，也不可寫進 `episode_title`。每則附上查證後的具體事實與數字，所有數據與事件必須真實存在於上方 RSS 素材或 Google 搜尋結果中，嚴禁自行捏造。
2. **嚴格跨單元去重（極重要）**：每一則新聞、同一個人物或同一個事件**只能分配給最適合的 1 個單元**，絕對禁止在兩個不同單元重複安排同一新聞（例如：黃仁勳／輝達聽證若放進美股或科技單元，國際政治單元就**不可再提輝達**；加密威脅若放進科技單元，美股單元就不要重複展開）。每個單元必須呈現**完全不同的新題材**。
3. 嚴格遵守排除主題清單，禁止收錄任何台灣國內政治、政黨、立法院或選舉新聞。
4. 請以純 JSON 格式回覆（不要加 markdown code fence 以外的雜訊），格式如下：
{{
  "episode_title": "簡短吸引人的單集標題（含3個關鍵字，**必須嚴格取自下方 segments 的 talking_points 實際收錄的 3 則主新聞**，絕對不可放入未收錄的新聞）",
  "episode_summary": "100字以內的單集簡介，將顯示在 Spotify 節目說明欄",
  "sources": ["CNBC：新聞主題1", "BBC：新聞主題2", "TechNews：新聞主題3"],
  "segments": [
    {{
      "id": "對應單元 id",
      "title": "單元名稱",
      "talking_points": [
        {{
          "source": "來源媒體（例如 FT / WSJ / CNBC / BBC / Nikkei Asia）",
          "source_quote": "**逐字抄錄**上方 RSS 素材裡這則新聞的標題或摘要原句（英文就照抄英文，一個字都不要改寫、不要翻譯、不要補字）。這是收據，程式會比對。",
          "headline": "這則新聞一句話講完是什麼",
          "detail": "80～150 字的查證後脈絡：誰、在哪裡、做了什麼、為什麼重要",
          "key_facts": ["每個具體數字／金額／百分比／人名／地名／機構名各列一條，且必須完全來自 RSS 素材或 Google 搜尋結果"],
          "must_include": ["若本則涉及對具名個人或企業的指控、調查、爭議或任何單方面說法，**此欄不可為空**：請用 Google 搜尋查出被指控一方的否認、說法或回應，逐條列出。查不到任何回應就寫「截稿前未取得當事方回應」。只有純政策、數據、產業動態類的新聞才可以給空陣列"],
          "tone": "hard 或 light（light = 輕鬆趣聞）"
        }}
      ]
    }}
  ]
}}
"""
    print(f"[script] Generating editorial brief with Google Search grounding ({SCRIPT_MODEL})...")
    resp = client.models.generate_content(
        model=SCRIPT_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            tools=[types.Tool(google_search=types.GoogleSearch())],
            temperature=0.2,
        ),
    )
    text = resp.text.strip()
    # Extract JSON block if wrapped in ```json ... ```
    match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    json_str = match.group(1) if match else text
    # Fallback: find outermost { ... }
    if not json_str.startswith("{"):
        start = json_str.find("{")
        end = json_str.rfind("}")
        if start != -1 and end != -1:
            json_str = json_str[start : end + 1]
    return _finish_brief(json_str, date_str)


def create_essay_brief(essay_digest: str, date_str: str) -> Dict:
    """Weekend edition brief: pick four essays and prepare them for argument.

    The failure mode here is not a wrong number, it is putting a position in an
    author's mouth -- the op-ed analogue of the relationship error that produced
    "a youth camp North Korea set up overseas". So every claim about what the
    author argues has to carry a verbatim quote, which _verify_source_quotes
    checks against the fetched text.
    """
    client = _get_client()
    segments_spec = _build_segments_spec("essay")
    exclude_note = (
        "\n【嚴格排除主題】\n" + "\n".join(f"- {t}" for t in EXCLUDE_TOPICS)
        if EXCLUDE_TOPICS else ""
    )

    prompt = f"""
今天是 {date_str}（台灣時間早上，週末特輯）。你是一檔週末長文討論節目的總編輯 —— 不播新聞，而是挑本週最值得讀的深度評論，讓兩位主持人把它拆開來聊。
請從下方已抓到**全文**的長文素材中選題，並可用 Google 搜尋補充作者背景與反方觀點。

【本集單元規劃】
{json.dumps(segments_spec, ensure_ascii=False, indent=2)}
{exclude_note}

【長文素材（已確認抓到全文）】
{essay_digest}

【嚴格要求】
0. **逐字收據（最重要）**：每篇都要填 `source_quote` 與 `thesis_quote`，兩者都必須**逐字抄錄**上方素材原文（英文照抄英文，一個字都不要改、不要翻譯）。程式會比對，對不上就算不合格。
   `thesis` 寫的是「作者主張什麼」，它**必須由 `thesis_quote` 直接支持**。這一集最容易犯的錯就是**把作者沒有的立場安在他頭上** —— 只要你無法引出一句原文支持，就不要寫那個主張。
   `key_arguments` 的每一條也只能來自原文，不可以靠你對這個題目的印象補。
1. **選題**：整集挑 **4 篇**（每單元 2 篇），一篇聊 8 分鐘以上。優先挑**有明確主張、有論據、而且會有人不同意**的文章 —— 愈是「作者在說服你」的文章愈好聊。
   - **一律跳過**：連結彙總、電子報摘要、podcast 預告、單純的新聞報導、只有一段的短文。
   - 四篇請盡量**分散主題與刊物**，不要兩篇在講同一件事，也不要四篇都來自同一家。
   - 財經單元偏總經、政策、產業結構；科技單元偏 AI、半導體、能源、產業變遷。
2. **`weakest_step` 不可以空白**：指出這篇論證最弱、最可被質疑的那一步（資料不足？推論跳躍？忽略了某個反例？利益關係？）。這是主持人要吐槽的點，沒有它整集會變成一起稱讚作者。
3. **`counterpoint` 必須是真實存在的意見**：原文裡若已提到反方，請引用原文；若沒有，請用 Google 搜尋找出**真的有人主張過**的反面看法，並在 `counterpoint_source` 寫出是誰說的。**查不到就寫「原文未處理的反例：⋯」並說明是你自己提出的質疑**，絕對不要假裝那是某個人的說法。
4. **`tone`**：四篇裡至少 1 篇標 `light`（相對輕鬆、有趣、好奇心驅動的那種），安排在整集倒數第二個話題。
5. 請以純 JSON 回覆，格式如下：
{{
  "episode_title": "簡短單集標題，必須取自實際收錄的文章主題",
  "episode_summary": "100字以內單集簡介，會顯示在 Spotify",
  "sources": ["刊物：文章主題", "刊物：文章主題"],
  "segments": [
    {{
      "id": "對應單元 id",
      "title": "單元名稱",
      "talking_points": [
        {{
          "source": "刊物名（例如 Foreign Affairs / Stratechery / Noahpinion）",
          "author": "作者（素材裡沒寫就用 Google 搜尋補，查不到就寫「未署名」）",
          "title": "文章原標題",
          "link": "文章連結（照抄素材）",
          "source_quote": "**逐字抄錄**原文一句，用來證明這篇文章確實存在於素材中",
          "thesis": "作者的核心主張，一句話講完",
          "thesis_quote": "**逐字抄錄**原文中最能支持上面 thesis 的那一句",
          "key_arguments": ["作者的論據，每條一句，全部來自原文"],
          "key_facts": ["文章引用的具體數字／年份／人名／機構，逐字取自原文"],
          "weakest_step": "這篇論證最弱或最可質疑的一步",
          "counterpoint": "有力的反面意見",
          "counterpoint_source": "反方是誰說的；若是你自己提出的質疑就寫「主持人質疑」",
          "taiwan_angle": "對台灣讀者或投資人的實際意義",
          "tone": "hard 或 light"
        }}
      ]
    }}
  ]
}}
"""
    print(f"[script] Generating weekend essay brief with Google Search grounding ({SCRIPT_MODEL})...")
    resp = client.models.generate_content(
        model=SCRIPT_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            tools=[types.Tool(google_search=types.GoogleSearch())],
            temperature=0.25,
        ),
    )
    text = resp.text.strip()
    match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    json_str = match.group(1) if match else text
    if not json_str.startswith("{"):
        start, end = json_str.find("{"), json_str.rfind("}")
        if start != -1 and end != -1:
            json_str = json_str[start : end + 1]
    return _finish_brief(json_str, date_str)

def create_commentary_brief(pod_digest: str, date_str: str) -> Dict:
    """Brief for discussing someone else's podcast episode.

    The risk here is the one that made the full-translation route unattractive:
    drifting from commentary into reproduction. So the brief pulls out a small
    number of facts and exactly one quotable line per episode, and everything
    else the hosts say has to be their own. best_quote is verified verbatim
    against the transcript like any other receipt.
    """
    client = _get_client()
    segments_spec = _build_segments_spec("commentary")
    exclude_note = (
        "\n【嚴格排除主題】\n" + "\n".join(f"- {t}" for t in EXCLUDE_TOPICS)
        if EXCLUDE_TOPICS else ""
    )

    prompt = f"""今天是 {date_str}（台灣時間週日早上）。你是一檔中文談話節目的總編輯。
今天這集**不是新聞，也不是翻譯**：兩位主持人要聊「我這禮拜聽到一集很有意思的英語 podcast」，
把裡面的內容講給聽眾聽，然後講自己的看法。

【本集單元規劃】
{json.dumps(segments_spec, ensure_ascii=False, indent=2)}
{exclude_note}

【素材（已抓到完整逐字稿）】
{pod_digest}

【嚴格要求】
0. **逐字收據（最重要）**：每一集都要填 `source_quote` 與 `best_quote`，兩者都必須**逐字抄錄**上方逐字稿原文
   （英文照抄英文，一個字都不要改、不要翻譯）。程式會比對，對不上就算不合格。
   `best_quote_zh` 是 `best_quote` 的中文翻譯，給主持人唸出來用。
   素材裡標成「（只知道姓）」的人，**只講姓，不要自己補名字**。
   `best_quote` 必須是**主持人講的一句完整的話**（至少 10 個英文字），
   **不可以拿單集標題充數** —— 標題雖然也在素材裡，但它不證明節目裡講了什麼。
   `best_facts` 的每一條都要在 `best_facts_quotes` 裡有一條**對應的英文原文**（逐字抄錄、同順序、同條數）。
   程式會逐條比對，對不上就算不合格。**人名、頭銜、序號、年份都要照原文**：
   原文寫 Henry VII 就是亨利七世，不要因為附近出現 Henry VIII 就寫成八世
   （2026-12-05 真的發生過）。原文主持人如果自己有保留（「take it with a grain of salt」），
   你的 fact 也要帶上那個保留，不要寫成確定的事。
0.5 **英文數字單位一定要換算對**（這是最容易錯、而且下游完全查不出來的錯）：
   million = 百萬，billion = 十億。「670 million pigs」是「**六億七千萬**頭豬」，**不是「670 萬頭」**（差了一百倍）。
   「2.3 billion」是「二十三億」。換算完請自己再對一次數量級。
1. **這是評論，不是重製**：`best_facts` 最多 6 條、`best_quote` 只有一句。
   節目的其他內容請用自己的話概述，**不要把整集的對話搬過來**。
2. **選題**：從素材裡挑 **2 集**（每單元 1 集），一集聊 15 分鐘。挑事實最密、最有畫面的。
3. **`disagree` 不可以空白**：我們哪裡不同意、哪裡覺得他們漏掉了、或哪裡想補充。
   沒有強烈異議就寫「我們想補充的是⋯」，但不要變成一起稱讚。
4. **`taiwan_angle`**：台灣的情況是不是不一樣。真的沒有就寫「台灣沒有對應的情況，純粹有趣」，**不要硬掰**。
5. **`surprise`**：整集最反直覺的那一點。
6. 請以純 JSON 回覆，格式如下：
{{
  "episode_title": "簡短單集標題，必須取自實際討論的題目",
  "episode_summary": "100字以內單集簡介，會顯示在 Spotify，要寫明討論的是哪個節目",
  "sources": ["No Stupid Questions：題目", "No Stupid Questions：題目"],
  "segments": [
    {{
      "id": "對應單元 id",
      "title": "單元名稱",
      "talking_points": [
        {{
          "source": "No Stupid Questions",
          "hosts": "主持人（照素材寫）",
          "title": "該集原標題",
          "link": "連結（照抄素材）",
          "source_quote": "**逐字抄錄**逐字稿裡的一句，證明這集確實在素材中",
          "what_they_asked": "他們在問什麼問題，一句話",
          "their_answer": "他們的結論",
          "best_facts": ["最有意思的具體事實，含數字與人名，逐字取自逐字稿，最多 6 條"],
          "best_facts_quotes": ["**與 best_facts 一一對應**的英文原文片段，逐字抄錄，順序相同，條數相同"],
          "best_quote": "**逐字抄錄**最值得唸出來的那一句英文原文",
          "best_quote_zh": "上面那句的中文翻譯",
          "surprise": "整集最反直覺的一點",
          "disagree": "我們不同意或想補充的地方",
          "taiwan_angle": "台灣的情況是不是不一樣",
          "tone": "warm 或 fun"
        }}
      ]
    }}
  ]
}}
"""
    print(f"[script] Generating podcast commentary brief ({SCRIPT_MODEL})...")
    resp = client.models.generate_content(
        model=SCRIPT_MODEL, contents=prompt,
        config=types.GenerateContentConfig(
            tools=[types.Tool(google_search=types.GoogleSearch())], temperature=0.3,
        ),
    )
    text = resp.text.strip()
    match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    json_str = match.group(1) if match else text
    if not json_str.startswith("{"):
        start, end = json_str.find("{"), json_str.rfind("}")
        if start != -1 and end != -1:
            json_str = json_str[start: end + 1]
    return _finish_brief(json_str, date_str)


def create_light_brief(light_digest: str, date_str: str) -> Dict:
    """Saturday's brief. Same receipts, different risk.

    The essay brief guards against putting a position in an author's mouth. Here
    the exposure is the "actually, everyone gets this wrong" claim -- a shape a
    model will happily produce with nothing behind it -- so `surprise` carries
    its own verbatim quote and _verify_source_quotes checks it.
    """
    client = _get_client()
    segments_spec = _build_segments_spec("light")
    exclude_note = (
        "\n【嚴格排除主題】\n" + "\n".join(f"- {t}" for t in EXCLUDE_TOPICS)
        if EXCLUDE_TOPICS else ""
    )

    prompt = f"""
今天是 {date_str}（台灣時間週六早上）。你是一檔週六輕鬆版節目的總編輯 —— 平日那集是國際財經硬新聞，**今天這集完全不是**。
今天是兩個人喝著早上第一杯咖啡，聊咖啡、聊吃的、聊某個地方、聊一件他們剛讀到覺得很有意思的事。
請從下方已抓到**全文**的素材中選題，並可用 Google 搜尋補充背景。

【本集單元規劃】
{json.dumps(segments_spec, ensure_ascii=False, indent=2)}
{exclude_note}

【素材（已確認抓到全文）】
{light_digest}

【嚴格要求】
0. **逐字收據（最重要）**：每個題目都要填 `source_quote` 與 `surprise_quote`，兩者都必須**逐字抄錄**上方素材原文（英文照抄英文，一個字都不要改、不要翻譯）。程式會比對，對不上就算不合格。
   `surprise` 寫的是「最意外、或大家一直搞錯的那一點」，它**必須由 `surprise_quote` 直接支持**。
   這一集最容易犯的錯，就是**掰一個聽起來很厲害的「其實大家都搞錯了」** —— 只要你無法從原文引出一句支持它，就不要寫。
   `origin` 與 `key_facts` 的每一條也只能來自原文，不可以靠你對這個題目的印象補。
1. **選題**：整集挑 **4 個題目**（每單元 2 個），一個聊 8 分鐘以上。
   - 第一單元「週末咖啡時間」：咖啡、飲食、產地、店家、某個地方。
   - 第二單元「週末好奇心」：歷史、科學、文化、某個東西為什麼長這樣。
   - **挑具體的、有細節的、有畫面的** —— 一種酵母、一座迷宮、一封電報，比「某產業趨勢」好聊一百倍。
   - **一律跳過**：連結彙總、電子報摘要、純新聞報導、商品推薦清單、只有一段的短文。
   - 四個題目請分散主題與刊物，不要兩個在講同一件事。
   - **不要挑硬財經或硬科技**（那是平日和週日的事）。沒有「重要性」的要求，好聊就夠了。
2. **`surprise` 不可以空白**：這是整個題目的主菜。它可以是反直覺的事實、大家普遍的誤解、或是一段沒人料到的來歷。
3. **`daily_life`**：這件事跟聽眾的日常有什麼關係（尤其是手上那杯咖啡）。**沒有就寫「沒有實用意義，純粹有趣」** —— 不要硬掰，更不要寫成投資或產業意義。
4. **`tone`**：四個裡至少 1 個標 `fun`（最輕、最好笑或最療癒的那個），安排在整集最後一個話題。
5. 請以純 JSON 回覆，格式如下：
{{
  "episode_title": "簡短單集標題，必須取自實際收錄的題目",
  "episode_summary": "100字以內單集簡介，會顯示在 Spotify",
  "sources": ["刊物：題目", "刊物：題目"],
  "segments": [
    {{
      "id": "對應單元 id",
      "title": "單元名稱",
      "talking_points": [
        {{
          "source": "刊物名（例如 Daily Coffee News / Smithsonian Magazine）",
          "author": "作者（素材裡沒寫就用 Google 搜尋補，查不到就寫「未署名」）",
          "title": "文章原標題",
          "link": "文章連結（照抄素材）",
          "source_quote": "**逐字抄錄**原文一句，用來證明這篇確實存在於素材中",
          "hook": "為什麼這件事值得花八分鐘聊，一句話",
          "origin": "它的來歷、歷史或脈絡，全部來自原文",
          "surprise": "最意外、或大家一直搞錯的那一點",
          "surprise_quote": "**逐字抄錄**原文中最能支持上面 surprise 的那一句",
          "why_it_matters": "為什麼這不只是冷知識",
          "daily_life": "跟聽眾日常的關聯；真的沒有就寫「沒有實用意義，純粹有趣」",
          "key_facts": ["具體數字／年份／人名／地名／機構，逐字取自原文"],
          "tone": "warm 或 fun"
        }}
      ]
    }}
  ]
}}
"""
    print(f"[script] Generating Saturday light brief with Google Search grounding ({SCRIPT_MODEL})...")
    resp = client.models.generate_content(
        model=SCRIPT_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            tools=[types.Tool(google_search=types.GoogleSearch())],
            temperature=0.3,
        ),
    )
    text = resp.text.strip()
    match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    json_str = match.group(1) if match else text
    if not json_str.startswith("{"):
        start, end = json_str.find("{"), json_str.rfind("}")
        if start != -1 and end != -1:
            json_str = json_str[start : end + 1]
    return _finish_brief(json_str, date_str)

def _finish_brief(json_str: str, date_str: str) -> Dict:
    brief = json.loads(json_str)
    brief["dropped_stories"] = _drop_unairable_stories(brief)
    brief["balance_warnings"] = _verify_allegation_balance(brief)
    if "episode_title" in brief:
        brief["episode_title"] = _sanitize_taiwan_terms(brief["episode_title"])
    if "episode_summary" in brief:
        summary = _sanitize_taiwan_terms(brief["episode_summary"])
        sources = brief.get("sources") or []
        if sources:
            src_text = " / ".join(_sanitize_taiwan_terms(str(s)) for s in sources[:8])
            summary = f"{summary}\n\n【今日參考來源】{src_text}"
        brief["episode_summary"] = summary
    print(f"[script] Episode title: {brief.get('episode_title')}")
    try:
        (OUTPUT_DIR / f"{date_str}_brief.json").write_text(
            json.dumps(brief, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except Exception as exc:  # never let bookkeeping break the episode
        print(f"[script] (could not save brief: {exc})")
    return brief


# Unambiguous Simplified -> Traditional single characters that occasionally slip
# through (measured 2026-12-05: "这也顯示出印度政府"). Deliberately excludes
# ambiguous ones such as 后/後-皇后, 发/發-髮 and 里/裡.
_SIMPLIFIED_CHARS = str.maketrans({
    "这": "這", "么": "麼", "个": "個", "为": "為", "国": "國", "对": "對",
    "时": "時", "会": "會", "来": "來", "说": "說", "过": "過", "们": "們",
    "没": "沒", "开": "開", "关": "關", "问": "問", "题": "題", "现": "現",
    "实": "實", "应": "應", "产": "產", "业": "業", "经": "經", "济": "濟",
    "场": "場", "还": "還", "样": "樣", "边": "邊", "买": "買", "卖": "賣",
    "价": "價", "钱": "錢", "银": "銀", "资": "資", "术": "術", "务": "務",
})


_FULLWIDTH_DIGITS = str.maketrans("０１２３４５６７８９○", "0123456789\u3007")
_CN_TO_ARABIC = {"零": "0", "〇": "0", "一": "1", "二": "2", "三": "3", "四": "4",
                 "五": "5", "六": "6", "七": "7", "八": "8", "九": "9"}
_MIXED_RUN_RE = re.compile(r"[零〇一二三四五六七八九0-9]{2,}")


def _fix_mixed_numerals(text: str) -> str:
    """Normalise a numeral run that mixes Chinese and Arabic digits.

    Gemini emits these for single numbers: "五０個基點" and "二〇2七年" both
    appeared on 2026-12-05. TTS reads the mixed run as two separate numbers, so
    convert the whole run to Arabic whenever any Arabic digit is present.
    An all-Chinese run is left alone, since that is how the show reads numbers.
    """
    text = text.translate(_FULLWIDTH_DIGITS)

    def _repl(m: re.Match) -> str:
        run = m.group(0)
        if not any(c.isdigit() for c in run):
            return run
        return "".join(_CN_TO_ARABIC.get(c, c) for c in run)

    return _MIXED_RUN_RE.sub(_repl, text)


# A change of "zero points" asserts nothing and contradicts the figure it
# precedes. Measured 2026-12-05: "勞動參與率下降了零個點至百分之六十一點八".
_ZERO_DELTA_RE = re.compile(
    r"(下降|上升|增加|減少|下滑|走低|走高|攀升)了?零(?:點零*)?個?(?:百分)?點(?=[至到])"
)


def _fix_zero_delta(text: str) -> str:
    return _ZERO_DELTA_RE.sub(lambda m: m.group(1), text)


# A fabricated on-air stumble. Measured 2026-12-05: "還宣佈從二千七百五十七年起，
# 不對，是從二千零七年起，抱歉我口誤，是從二千零二十七年起" -- the model wrote its
# own uncertainty into the dialogue and got all three years wrong. Drop the
# retracted claims and keep the last one, which is what the stumble aimed at.
_STUMBLE_RE = re.compile(
    r"^(不對|不是|呃+不是|抱歉[，、]?我?口誤了?|我?口誤了?|我?說錯了?|我?講錯了?"
    r"|更正一下|更正|糾正一下|我重講|重講一次)$"
)


# A number spelled out digit by digit where a real numeral belongs. Measured
# 2026-12-05: 253 pages of hearing transcript went out as "兩五三頁", which is how
# you read a room number, not a quantity. Only convert a run of three or more
# digit characters carrying no scale word and followed by a counter, so "一兩天",
# "三五成群" and a year read as "二零二七年" are all left alone.
_DIGIT_WORD = {"零": "0", "〇": "0", "○": "0", "一": "1", "二": "2", "兩": "2",
               "三": "3", "四": "4", "五": "5", "六": "6", "七": "7", "八": "8", "九": "9"}
_DIGIT_STRING_RE = re.compile(
    r"(?<![零〇○一二三四五六七八九十百千萬億兆兩點])"
    r"([零〇○一二三四五六七八九兩]{3,4})"
    r"(?=頁|人|家|間|位|名|元|億|萬|席|架|艘|輛|件|項|票|個|隻|筆|戶|坪|公|美|日圓|歐元)"
)


def _fix_digit_string_numerals(text: str) -> str:
    def _repl(m: re.Match) -> str:
        run = m.group(1)
        if run[0] in "零〇○":
            return run                      # a leading zero means it is an id, not a count
        value = int("".join(_DIGIT_WORD[c] for c in run))
        return _cn_int(value)

    return _DIGIT_STRING_RE.sub(_repl, text)


# A character doubled by accident. Measured over 1,841 turns of today's drafts:
# a bare (.)\1 scan fires 176 times, almost all of it legitimate -- either a real
# reduplication (慢慢, 環環相扣, 虎視眈眈) or a compound boundary (中國+國家,
# 加州+州長, 發現+現在). Excluding both, plus numerals (百分之七點三五五), leaves
# three hits across all of today's drafts and all three were real: 安安背景,
# 我不不知道, 那那些. So: collapse a doubled function word, which is never
# legitimate and always mechanical to fix, and report whatever else survives.
_REDUPLICATED_OK = set("""慢慢 剛剛 常常 天天 人人 看看 想想 聊聊 說說 試試 談談 走走 等等
稍稍 漸漸 每每 時時 處處 家家 個個 件件 年年 多多 少少 好好 緊緊 牢牢 深深 高高 遠遠 悄悄
偷偷 默默 靜靜 清清 明明 滿滿 團團 層層 步步 點點 滴滴 一一 再再 種種 樣樣 條條 聲聲 字字
句句 口口 心心 念念 斤斤 津津 耿耿 依依 匆匆 紛紛 陣陣 片片 絲絲 隱隱 微微 恰恰 偏偏 真真
實實 扎扎 紮紮 妥妥 穩穩 往往 通通 乖乖 頻頻 遙遙 單單 連連 死死 整整 短短 狠狠 僅僅 滾滾
在在 息息 謝謝 毛毛 巴巴 皮皮 大大 小小 快快 早早 老老 分分 秒秒 重重 輕輕 白白 空空 聽聽
吃吃 假假 眈眈 趴趴 足足 上上 下下 漆漆 環環 鬆鬆 哈哈 翼翼 厚厚 油油 拜拜 泡泡 講講 蠢蠢
找找 管管 瑟瑟 侃侃 勃勃 栩栩 歷歷 玩玩 沸沸 揚揚 摸摸 搖搖 晃晃 飄飄 塊塊 叔叔 寫寫
跌跌 撞撞 條條 件件 樁樁 層層 疊疊 絮絮 喃喃 嗡嗡 隱隱 洋洋 得得
# The light edition is descriptive conversational Chinese, so reduplication is
# everywhere: one Saturday draft produced 細細品味, 冷冰冰, 彎彎曲曲, 直直走 and
# 奇奇怪怪, all correct, all flagged. The detector exists to catch machine
# artefacts like 演演算法, not ordinary Chinese.
細細 冰冰 彎彎 曲曲 直直 奇奇 怪怪 熱熱 涼涼 甜甜 酸酸 苦苦 香香
軟軟 硬硬 厚厚 薄薄 圓圓 扁扁 亮亮 黑黑 白白 紅紅 綠綠 大大 小小
長長 短短 高高 低低 輕輕 重重 深深 淺淺 滿滿 空空 靜靜 乖乖 偷偷
悄悄 默默 緩緩 徐徐 漸漸 微微 稍稍 時時 處處 步步 團團 密密 鬆鬆
緊緊 牢牢 穩穩 好好 早早 遲遲 久久 匆匆 急急 悠悠 淡淡 濃濃 滑滑
脆脆 綿綿 糊糊 稠稠 多多 少少 快快 溜溜 辛辛 端端 裸裸 打打 洗洗 剌剌 貓貓 狗狗 樂樂 貓咪 寶寶 爸爸 媽媽 哥哥 姐姐 弟弟 妹妹 叔叔 爺爺 奶奶 戚戚 耿耿 津津
喳喳 嘰嘰 呱呱 哈哈 嘿嘿 唧唧 滴滴 答答 叨叨 嘮嘮 吞吞 吐吐 婆婆
媽媽 爸爸 哥哥 弟弟 姊姊 妹妹 奶奶 爺爺 舅舅 伯伯 阿阿 寶寶 娃娃 碌碌 隆隆 嘖嘖 咄咄 悶悶 淡淡 濃濃""".split())
# Characters that end one word and open the next often enough that a doubling
# tells you nothing: 中國+國家, 加州+州長, 日本+本地, 只要+要求, 回防+防禦.
_DOUBLE_BOUNDARY_CHARS = set("國市政報會部院局署生學業務民黨軍警司法省縣區鄉鎮村里道事州本要防現把公驗線點面耳手足口心腦骨皮血")
_NUMERAL_CHARS = set("零〇○一二三四五六七八九十百千萬億兆兩點")
# Function words are never doubled on purpose, and dropping one is always right.
_DOUBLED_FUNCTION_RE = re.compile(r"([不那這的了我你他她也很就都呢嗎吧著是把被而從跟並])\1")
_DOUBLE_RE = re.compile(r"([一-鿿])\1")


def _collapse_doubled_function_words(text: str) -> str:
    return _DOUBLED_FUNCTION_RE.sub(lambda m: m.group(1), text)


def _story_shingles(text: str) -> set:
    cjk = re.sub(r"[^\u4e00-\u9fff]", "", text)
    return {cjk[i:i + 3] for i in range(len(cjk) - 2)}


def _report_retold_stories(episode: Dict, brief: Dict, gap: int = 5) -> List[str]:
    """Catch a story covered twice in one segment, far apart.

    Measured 2026-12-05: the Mike Waltz appointment ran at turns 0-7 of the
    politics segment and again at 32-35. Turn-level de-duplication cannot see it,
    because the retelling uses entirely different sentences.
    """
    brief_map = {s.get("id"): s for s in brief.get("segments", [])}
    problems: List[str] = []
    for seg in episode.get("segments", []):
        points = brief_map.get(seg.get("id"), {}).get("talking_points", []) or []
        sigs = [(p.get("headline", ""), _story_shingles(str(p.get("headline", ""))))
                for p in points if isinstance(p, dict)]
        turns = seg.get("dialogue", [])
        for headline, sig in sigs:
            if len(sig) < 4:
                continue
            hit = [i for i, t in enumerate(turns)
                   if len(sig & _story_shingles(t["text"])) >= 2]
            if len(hit) < 4:
                continue
            clusters: List[List[int]] = [[hit[0]]]
            for i in hit[1:]:
                (clusters[-1] if i - clusters[-1][-1] <= gap else clusters.append([]) or clusters[-1]).append(i)
            clusters = [c for c in clusters if len(c) >= 2]
            if len(clusters) >= 2:
                spans = "、".join(f"{c[0]}-{c[-1]}" for c in clusters)
                problems.append(f"[{seg.get('title')}] 回合 {spans} 都在講同一則：{headline[:44]}")
    if problems:
        print(f"[script] ⚠ {len(problems)} 則新聞在同一單元裡被講了兩次：")
        for pr in problems:
            print(f"    {pr}")
    return problems


# Two structural patterns, so the detector stops depending on a list that grows
# every time the hosts describe something. Descriptive Chinese reduplicates in
# fixed shapes, and those shapes are recognisable without a lexicon:
#   AABB -- 清清楚楚, 彎彎曲曲, 辛辛苦苦, 奇奇怪怪, 奇奇怪怪
#   ABB  -- 熱騰騰的, 硬梆梆的, 大剌剌地, 酸溜溜的, 興沖沖地
# A machine doubling error (演演算法, 摸不著頭頭緒) matches neither: it inserts a
# copy inside a word, so the pair is not the tail of a descriptive compound.
# 得 is deliberately absent: 覺得 and 記得 are words, so a doubled character in
# front of one ("我覺覺得") is a slip, not the tail of a descriptive compound.
_ABB_TAIL_RE = re.compile(r"^[的地，。！？、]")


def _is_reduplication_shape(text: str, start: int, end: int) -> bool:
    # AABB: another identical pair sits directly before or after this one.
    if start >= 2 and text[start - 2] == text[start - 1]:
        return True
    if end + 1 < len(text) and text[end] == text[end + 1]:
        return True
    # ABB: a different character leads into the pair, and a particle or a pause
    # closes it -- the shape of 熱騰騰的, not of a word with a stray copy in it.
    if start >= 1 and text[start - 1] != text[start]:
        if _ABB_TAIL_RE.match(text[end:end + 1]):
            return True
    return False


def _report_suspicious_doubles(episode: Dict) -> List[str]:
    problems: List[str] = []
    for seg in episode.get("segments", []):
        for turn in seg.get("dialogue", []):
            for m in _DOUBLE_RE.finditer(turn["text"]):
                ch = m.group(1)
                if (m.group(0) in _REDUPLICATED_OK
                        or ch in _DOUBLE_BOUNDARY_CHARS
                        or ch in _NUMERAL_CHARS
                        or _is_reduplication_shape(turn["text"], m.start(), m.end())):
                    continue
                problems.append(f"[{seg.get('title')}] 「{m.group(0)}」 ← …{turn['text'][max(0, m.start() - 12):m.end() + 12]}…")
    if problems:
        print(f"[script] ⚠ {len(problems)} 處可疑疊字：")
        for pr in problems:
            print(f"    {pr}")
    return problems


# A year is read digit by digit, never as a cardinal. Measured 2026-12-05: the
# California law was written "從兩千七年一月一日開始", which the voice reads as
# "two thousand, seven" -- the user heard "2000 7年" at the nine-minute mark.
# Guarded by context on both sides, so a duration ("兩千年歷史", "三十年來") and a
# year already in digit form ("二零二六年") are left alone.
_YEAR_RUN_RE = re.compile(r"(?<![零〇○一二三四五六七八九十百千萬億兩])([零〇○一二三四五六七八九十百千兩]{2,8})年")
_YEAR_LEAD_RE = re.compile(r"(自|從|到|至|在|西元|公元|打從|直到)$")
_YEAR_TAIL_RE = re.compile(r"^([一二三四五六七八九十]{1,3}月|起|開始|生效|實施|施行|實行|導入|上路|正式|課徵|開徵|適用|啟用|底|初|第)")


def _fix_cardinal_years(text: str) -> str:
    def _repl(m: re.Match) -> str:
        val = _parse_cn_number(m.group(1))
        if val is None or not 1000 <= val <= 2999 or val == 2000:
            return m.group(0)
        lead = _YEAR_LEAD_RE.search(text[:m.start()])
        tail = _YEAR_TAIL_RE.match(text[m.end():])
        if not lead and not tail:
            return m.group(0)                      # a duration, not a year
        spoken = "".join("零一二三四五六七八九"[int(c)] for c in str(int(val)))
        return spoken + "年"

    return _YEAR_RUN_RE.sub(_repl, text)


def _strip_fake_stumbles(text: str) -> str:
    chunks = text.split("，")
    out: List[str] = []
    for chunk in chunks:
        if _STUMBLE_RE.match(chunk.strip(" 。！？")) and out:
            out.pop()          # drop the claim this stumble retracts
            continue           # and the stumble itself
        out.append(chunk)
    return "，".join(out) if out else text


def _sanitize_taiwan_terms(text: str) -> str:
    text = _strip_fake_stumbles(text)
    text = _collapse_doubled_function_words(text)
    text = _fix_cardinal_years(text)
    text = _fix_digit_string_numerals(text)
    text = _fix_mixed_numerals(text)
    text = _fix_zero_delta(text)
    text = _strip_fake_stumbles(text)
    text = text.translate(_SIMPLIFIED_CHARS)
    for src, dst in MAINLAND_TO_TAIWAN_MAP:
        text = text.replace(src, dst)
    return text


def _clean_dialogue_lines(raw_text: str) -> List[Dict[str, str]]:
    lines = []
    for line in raw_text.splitlines():
        line = line.strip()
        if not line:
            continue
        # Normalize bold or colons
        line = re.sub(r"^\*\*|\*\*$", "", line)
        m = re.match(r"^(HostA|HostB)\s*[:：]\s*(.+)$", line)
        if m:
            speaker = m.group(1)
            text = m.group(2).strip()
            # Remove stage directions in parentheses
            text = re.sub(r"[（(][^）)]{1,15}[）)]", "", text).strip()
            text = _sanitize_taiwan_terms(text)
            if text:
                lines.append({"speaker": speaker, "text": text})
    return lines


def generate_segment_script(
    segment_spec: Dict,
    brief_segment: Dict,
    date_str: str,
    is_first: bool,
    is_last: bool,
    previous_closing: str = "",
    covered_topics: List[str] = None,
) -> List[Dict[str, str]]:
    """Generate a deep, natural two-host dialogue for one segment."""
    client = _get_client()
    target_chars = segment_spec["target_chars"]

    # Build base opening continuity (WITHOUT ending/goodbye instructions — those belong ONLY to the final part!)
    if is_first:
        opener = (_pick_weekend_opener(date_str)
                  if segment_spec.get("commentary") or segment_spec.get("light")
                  else _pick_daily_opener(date_str))
        opening_note = (
            f"這是節目的第一個單元，**開場務必精簡，兩輪內直接切入第一則新聞**：\n"
            f"- 第 1 輪 HostA（{HOST_A_NAME}）：一次說完「嗨，大家好！今天是 {date_str}，我是 {HOST_A_NAME}。」＋今天的開場金句「{opener}」。\n"
            f"- 第 2 輪 HostB（{HOST_B_NAME}）：用「嗨大家好，我是 {HOST_B_NAME}，」開頭，**同一句直接點出並切入今天第一則重量級新聞**（寫滿 40～70 字）。\n"
            f"- **嚴禁在開場多聊「今天咖啡很熱、新聞超精彩、我們別浪費時間」等冗長寒暄**，第 3 輪起就必須已經在深入聊第一則新聞內容。"
        )
    else:
        opening_note = (
            f"這是節目中段的新單元，請自然開啟本單元新話題（開場語請自己換一種說法，{_pick_segment_opener(date_str, segment_spec['id'])}，"
            f"**不要每個單元都用一樣的開場句**），不要提到「轉場音樂／音效」、不要重新說早安、不要自我介紹，也「絕對不要重複」上一個單元的最後一句！\n"
            f"（僅供語境參考，上一段結尾是：{previous_closing}）"
        )

    final_ending_note = (
        "這是本集最後一個單元的最後部分，聊完本部分主題後，只需用 1～2 句自然簡潔道別"
        "（例如「感謝大家的收聽，祝今天一切順利，我們下一集見」），不要提到行車或通勤，**絕對不要重唸前面各單元的重點總結**。"
        if is_last
        else "這是本單元的最後部分（但後面還有下一個單元），聊完後只需用 1 句簡短自然過場（「我們先休息一下，馬上回來」），不要跟聽眾說再見、不要說進廣告。"
    )
    mid_part_ending_note = (
        "【極重要：這還不是本單元結尾，後面還會接著聊新的新聞！】\n"
        "- **請先把本部分的字數與回合數完整寫滿**，絕對不要因為下面的禁令而提早收筆。\n"
        "- 寫滿之後，最後一輪要停在「正在討論某則新聞」的狀態，讓下一部分自己無縫接話。\n"
        "- **絕對禁止任何形式的收束句**，包含：道別（感謝收聽／下一集見）、過場（休息一下／馬上回來／進廣告／上半場／下半場），"
        "以及**任何「幫大家整理／梳理／拆解／盤點完了」「今天的⋯差不多就聊到這」「資訊量真的很大」「希望對大家有幫助」「大家都辛苦了」這類總結感想**。\n"
        "- 也不要寫「我們繼續看下一則」這種預告。"
    )

    dedup_note = ""
    if covered_topics:
        dedup_note = (
            "\n【嚴格去重提醒 — 前面單元已講過的內容，本單元絕對不要重複複述】\n"
            + "\n".join(f"- {t}" for t in covered_topics)
        )

    # Split talking_points into ~1-2 stories per part so Gemini reliably produces
    # ~8,500-9,500 actual chars (~29-32 min) across 14-15 rich stories with ZERO filler!
    all_points = brief_segment.get("talking_points", []) or []
    if len(all_points) >= 2 and target_chars >= 1500:
        desired_parts = max(2, round(target_chars / 1050))
        num_parts = min(len(all_points), desired_parts, 5)
    else:
        num_parts = 1

    part_specs = []
    # Measured 2026-12-05: a part yields about 20 turns whatever turn count the
    # prompt asks for, so length is set by the number of parts. The news edition
    # gets 12 parts and 147 turns; two essays per segment gave 4 parts and 82
    # turns, a 20-minute episode. Give each essay two parts with distinct jobs --
    # which is also the better shape for an argument: lay it out, then test it.
    if segment_spec.get("essays") and all_points:
        # Split the fields, not just the instructions. Given the whole talking
        # point, the first half used weakest_step, counterpoint and taiwan_angle
        # too, and the second half then said all of it again -- the 2026-12-05
        # draft repeated the settlements, the Hamas-Fatah split, the 80% of UN
        # members and the Taiwan parallel twice each. A part can only discuss
        # what it can see.
        if segment_spec.get("commentary"):
            # Three phases, not two. One episode per segment gives two parts, and
            # a part yields about 20 turns: four parts came to roughly twenty
            # minutes. A transcript is dense enough to carry a third phase, and
            # the split "what they asked / what they said / what we think" is the
            # shape the conversation wants anyway.
            phases = [
                (("source", "hosts", "title", "link", "source_quote",
                  "what_they_asked", "tone"),
                 "【本部分的任務：介紹這一集】先講是哪個節目、誰主持、他們在問什麼問題，"
                 "為什麼這個問題值得花十五分鐘。可以帶自己的經驗當引子。"
                 "**不要在這部分就講裡面的事實或結論**，那是後面的事（素材也還沒給你）。"),
                (("source", "title", "what_they_asked", "best_facts",
                  "best_quote", "best_quote_zh", "tone"),
                 "【本部分的任務：他們講了什麼（上）】承接上一部分，不要重新介紹節目。"
                 "`best_facts` 給你的**就是這一部分該講的全部事實**（後面還有別的，不在你手上）。"
                 "每一條都要說清楚那是**他們節目裡說的**，並停下來聊兩三個回合、問彼此的反應，"
                 "不要一口氣唸完。把 `best_quote` 用 `best_quote_zh` 唸出來一次。"
                 "**還不要講結論，也不要講我們自己同不同意**。",
                 (0.0, 0.5)),
                (("source", "title", "what_they_asked", "their_answer",
                  "surprise", "best_facts", "tone"),
                 "【本部分的任務：他們講了什麼（下）】同一集，不要重新介紹。"
                 "`best_facts` 給你的是**還沒講過的那幾條**，先把它們講完，"
                 "**絕對不要重提上一部分已經講過的事實**（你手上沒有的就是講過了）。"
                 "再講他們的結論（`their_answer`）跟最意外的那一點（`surprise`），"
                 "把那個意外的點聊透（**至少 6 個回合**）。"
                 "**還不要講我們自己同不同意**。",
                 (0.5, 1.0)),
                (("source", "title", "what_they_asked", "their_answer",
                  "disagree", "taiwan_angle", "tone"),
                 "【本部分的任務：換我們講】承接同一集，不要重新介紹節目。"
                 "**這一部分不給你事實清單，因為事實前面都講完了 —— 不要再把它們重述一遍。**"
                 "主菜是 `disagree`：我們哪裡不同意、哪裡覺得他們漏掉了、哪裡想補充"
                 "（**至少聊 8 個回合**），講我們自己的經驗跟觀察。最後落到 `taiwan_angle`。"
                 "**不要引用任何數字**（手上沒有就是不該講），也不要編造事實。"
                 "收尾只用一兩句，**不要說「今天的國際大小事」或任何新聞字眼**（今天沒有新聞），"
                 "也不要說「馬上回來」（節目到這裡就結束了）。"),
            ]
        elif segment_spec.get("light"):
            phases = [
                (("source", "author", "title", "link", "source_quote",
                  "hook", "origin", "key_facts", "tone"),
                 "【本部分的任務：鋪開這個題目】先講為什麼會注意到這件事（hook），"
                 "再把它的來歷、歷史或脈絡講清楚（origin）。可以帶自己的經驗、可以閒聊。"
                 "**不要在這半段就講那個最意外的點**，那是下半段的主菜（而且素材還沒給你）。"),
                (("source", "title", "hook", "surprise",
                  "why_it_matters", "daily_life", "key_facts", "tone"),
                 "【本部分的任務：翻面】承接上半段同一個題目，不要重新介紹。"
                 "主菜是 `surprise` —— 跟直覺相反、或者大家一直搞錯的那一點，**至少聊 6 個回合**，"
                 "要讓聽眾發出「原來是這樣」。再帶 `why_it_matters`（為什麼這不只是冷知識），"
                 "最後落到 `daily_life`：這件事跟平常的生活、跟手上這杯咖啡有什麼關係。"
                 "**不要硬加重量**，不要在結尾塞「這反映了某種結構性變化」。"),
            ]
        else:
            phases = [
                (("source", "author", "title", "link", "source_quote",
                  "thesis", "thesis_quote", "key_arguments", "key_facts", "tone"),
                 "【本部分的任務：鋪開這篇文章】先交代是誰在哪個刊物寫的、文章在回答什麼問題，"
                 "再把作者的主張與他的論據一條一條講清楚（用 key_arguments）。"
                 "兩位主持人在這半段就要開始表態：誰比較買他的說法、誰已經覺得哪裡怪。"
                 "**不要在這半段就下結論或講反方意見**，那是下半段的事（反方的素材也還沒給你）。"),
                (("source", "author", "title", "thesis", "weakest_step",
                  "counterpoint", "counterpoint_source", "taiwan_angle",
                  "key_facts", "tone"),
                 "【本部分的任務：檢驗這篇文章】承接上半段對同一篇文章的討論，不要重新介紹作者。"
                 "先攻 `weakest_step` 指出的那一步（至少聊 6 個回合），再帶入 `counterpoint`，"
                 "**講反方意見時要說清楚那是誰的看法**（照 counterpoint_source 寫，若是「主持人質疑」就說那是自己的疑問）。"
                 "最後落到 `taiwan_angle`，對台灣的讀者或投資人到底意味著什麼。"),
            ]
        pick = lambda pt, keys: {k: pt[k] for k in keys if isinstance(pt, dict) and k in pt}

        def slice_facts(point: Dict, span) -> Dict:
            """Give a phase only its own share of the facts.

            Measured 2026-12-05, and the reason this edition was unusable: three
            of the four phases were each handed the whole best_facts list, so
            each told every fact again. 12 facts came out as 55 mentions -- the
            anchovy paste and the bad-tempered sow seven times each. Going from
            two phases to four did not add content, it multiplied retelling.
            """
            if span is None or "best_facts" not in point:
                return point
            facts = list(point["best_facts"])
            lo, hi = span
            out = dict(point)
            out["best_facts"] = facts[int(lo * len(facts)):int(hi * len(facts))] or facts[:1]
            return out

        half = max(400, target_chars // max(1, len(phases) * len(all_points)))
        for pi, pt in enumerate(all_points):
            last_point = pi == len(all_points) - 1
            for ph, phase in enumerate(phases):
                fields, note = phase[0], phase[1]
                span = phase[2] if len(phase) > 2 else None
                part_specs.append((
                    [slice_facts(pick(pt, fields), span)], half,
                    is_first and pi == 0 and ph == 0,
                    is_last and last_point and ph == len(phases) - 1,
                    note,
                ))
    elif num_parts == 1:
        part_specs = [(all_points, target_chars, is_first, is_last, "")]
    else:
        base_n, rem_n = divmod(len(all_points), num_parts)
        idx = 0
        for pi in range(num_parts):
            cnt = base_n + (1 if pi < rem_n else 0)
            chunk_pts = all_points[idx : idx + cnt]
            idx += cnt
            p_target = target_chars // num_parts
            part_specs.append((chunk_pts, p_target, is_first and pi == 0,
                               is_last and pi == num_parts - 1, ""))


    def _is_duplicate_turn(text: str, recent_texts: List[str]) -> bool:
        norm = re.sub(r"[，。！？、、「」\s]", "", text)
        if not norm:
            return True
        for prev in recent_texts:
            pnorm = re.sub(r"[，。！？、、「」\s]", "", prev)
            if norm == pnorm or (len(norm) >= 12 and (norm in pnorm or pnorm in norm)):
                return True
        return False

    is_light = bool(segment_spec.get("light"))
    long_form = bool(segment_spec.get("essays"))
    unit_noun = "個題目" if is_light else ("篇長文" if long_form else "則新聞")
    unit_cls = "個" if is_light else ("篇" if long_form else "則")

    full_dialogue: List[Dict[str, str]] = []
    prior_points: List[str] = []
    for p_idx, (pts, p_target, p_first, p_last, phase_note) in enumerate(part_specs):
        is_last_part = p_idx == len(part_specs) - 1
        # Anchor on turns per story. Measured: a char-count target alone gets ~38%
        # delivery, because the model writes a tight summary of the material and
        # stops. 2026-12-05: asked for 6,600 chars in segment 1, got 2,527.
        # An essay is one argument discussed for eight minutes, not a headline
        # summarised in two. 4 essays x 35 turns fills the same 30 minutes that
        # 14 stories x 10 turns does.
        turns_per_story = 22 if long_form else 10
        p_turns = max(14, turns_per_story * max(1, len(pts)))
        end_rule = final_ending_note if is_last_part else mid_part_ending_note

        if p_idx == 0:
            p_continuity = f"{opening_note}\n【本部分結尾要求】{end_rule}"
        else:
            last_turn = full_dialogue[-1] if full_dialogue else {"speaker": "HostA", "text": ""}
            next_spk = "HostB" if last_turn["speaker"] == "HostA" else "HostA"
            already_pts = "\n".join(f"- {x}" for x in prior_points)
            # prior_points used to hold the whole talking-point dicts, so this
            # block rendered as Python dict reprs with every key_fact inline.
            # Unreadable, and on 2026-12-05 the model missed it and retold the
            # Mike Waltz appointment from the top, 30 turns after covering it.
            p_continuity = (
                f"請繼續「{segment_spec['title']}」的討論，由 **{next_spk}** 直接開口承接並切入下方全新的新聞素材。\n"
                f"【嚴禁重新開場或自我介紹】這是在同一個單元中段自然接話，絕對不要再說「大家好、我是 {HOST_A_NAME}/{HOST_B_NAME}」或「剛泡好的咖啡／拿鐵還熱著」。\n"
                f"【上一句僅供語境參考（絕對禁止抄寫或重複上一句！）】{last_turn['speaker']}: {last_turn['text']}\n"
                f"【嚴格禁止重複】前面已經聊過以下新聞，接下來**一個字都不要重複**：\n{already_pts}\n"
                f"【本部分結尾要求】{end_rule}"
            )

        prompt = f"""
你正在撰寫台灣最受歡迎的{"週末輕鬆閒聊" if is_light else "國際新聞與財經"} Podcast 雙人對談腳本。

【本單元資訊】
- 單元名稱：{segment_spec['title']}（第 {p_idx+1}/{len(part_specs)} 部分）
- 單元任務：{segment_spec['instructions']}
{phase_note}
- 本部分專屬素材（請全部深入聊透、不要漏掉）：
{json.dumps(pts, ensure_ascii=False, indent=2)}

【事實使用規則 — 違反就是不合格】
- 所有具體數字、金額、百分比、人名、地名、機構名，**只能**用上方素材 `key_facts` 裡出現過的。素材沒給的，一律改用定性描述（「明顯承壓」「大幅波動」），**絕對不要自己推測或補一個看起來合理的數字**。
- 特別注意**地點與主事方不可寫反**：誰對誰做了什麼、事情發生在哪一國，請照 `key_facts` 寫，不要憑印象改寫。
- 素材的 `must_include` 若非空，**每一項都必須在對話中講出來**（通常是當事方的否認或回應）。報導具名個人或企業的指控卻不帶對方回應，就是不合格。
- 不要在稿子裡留下自我更正的痕跡（例如「大跌九成…不對，是九％」），直接寫正確的那一個。
- **不要說「幾年前」「前陣子」，直接講年份**（2026-12-05：素材寫 2015 年，稿子說成「兩年前」）。
  素材給了年份就照講，沒把握距今幾年就不要換算。
- **不要丟出你不會聊的題目**（2026-12-05：稿中突然說「我這禮拜還看到另一篇科技專欄在討論 AI 依賴」，
  然後整段沒再提過一次）。每一個拋出來的話題都要接著聊，不然就不要提。
- **沒把握的學術名詞就不要用**（2026-12-05：稿中出現「康德令式」這種唸出來聽不懂的詞）。
  寧可用大白話講那個概念，也不要用一個你拼不出來的專有名詞。
- **外國人名一律保留英文原文，不要音譯**（同一份稿子裡出現 Stephen Dubner 又出現「史蒂芬」）。
- **要講「距今幾千年」就自己算對**：素材給公元前年份時，請據實換算（公元前 1600 年距今約 3,600 年，不是三千年），或乾脆直接講「公元前一千六百年」。隨口說一個比較圓的數字就是講錯。
- **名稱要唸得清楚 — 聽眾只有耳朵，沒有字幕**（2026-12-05 使用者回報研究單位的名字唸不清楚）：
  - 中文機構全名超過 10 個字就**不要唸全名**，改用簡稱或一句話描述：講「德國圖林根州的考古單位」，不要唸「德國圖林根州紀念碑保護與考古辦公室」。
  - 英文機構名**不要連唸 3 個以上的英文字**。用公認簡稱（MIT、WHO、IMF），或改成中文描述（「一個專做預測研究的機構」，而不是 Forecasting Research Institute）。
  - **頭銜一律不要唸出來**：Associate Fellow、Nonresident Senior Fellow、Distinguished Professor 這種一概省掉，直接說「研究員」「學者」「教授」就好。
  - **同一句不要出現兩個以上的外國人名**：第二個人改說「他的同事」，或移到下一句再講。
  - 外國人名第一次講全名，之後**只用姓**。
- **機構名與人名不要自己音譯**：素材裡是英文的（例如 Chatham House、Brookings Institution、Foreign Affairs），就**保留英文原名**，或使用台灣通行的既有譯名。沒有把握就直接唸英文，**絕對不要自創一個聽起來像的中文音譯**（把 Chatham House 寫成「柴門霍夫研究所」就是把它變成了另一個人）。
{dedup_note}

【銜接要求】
{p_continuity}

【回合數硬性目標 — 這是最重要的量化要求】
- 本部分有 **{len(pts)} {unit_noun}**，**每{unit_cls}至少聊 {turns_per_story} 個回合**，本部分合計**至少 {p_turns} 個回合**。
- 回合數不足就是不合格。每輪 55～95 字，{p_turns} 個回合約 {p_turns * 70} 字。
- {"請把來歷、細節、意外之處、以及跟日常生活的關聯都聊到（不要扯投資或產業意義）" if is_light else "請把每則新聞的背景脈絡、數據意義、受惠與受衝擊方、以及台灣投資人視角都聊到"}，**絕對不要寫成摘要後就收尾**。
- **嚴禁重複繞圈、嚴禁抄寫前文最後幾句、嚴禁進廣告**：每則新聞聊透就流暢切下一則，絕對不要重複講過的新聞。
- 每輪台詞維持 **55～95 字**（每輪太短會讓整集長度不足），保持輕快好朋友聊天的節奏。
- **回合數是硬性下限**：本部分必須寫滿至少 {p_turns} 輪對話，寫不到就是不合格，請繼續往下聊到足夠的輪數。

{STYLE_RULES}{LIGHT_STYLE_OVERRIDE if is_light else ""}
"""
        print(f"[script] Writing segment '{segment_spec['title']}' part {p_idx+1}/{len(part_specs)} (target ~{p_target} chars, ~{p_turns} turns)...")
        resp = client.models.generate_content(
            model=SCRIPT_MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.65,
                max_output_tokens=8192,
            ),
        )
        part_dialogue = _clean_dialogue_lines(resp.text)

        # Programmatic seam dedup: drop any leading turns that repeat recent turns from previous part
        if full_dialogue and part_dialogue:
            recent_texts = [d["text"] for d in full_dialogue[-5:]]
            while part_dialogue and _is_duplicate_turn(part_dialogue[0]["text"], recent_texts):
                part_dialogue.pop(0)

        # Programmatic mid-part guard: strip ANY wrap-up cadence at end of non-final parts
        if not is_last_part:
            while part_dialogue and _CLOSING_RE.search(part_dialogue[-1]["text"]):
                part_dialogue.pop()

        # Ensure speaker alternation across part boundary
        if full_dialogue and part_dialogue and full_dialogue[-1]["speaker"] == part_dialogue[0]["speaker"]:
            for d in part_dialogue:
                d["speaker"] = "HostB" if d["speaker"] == "HostA" else "HostA"
        full_dialogue.extend(part_dialogue)
        prior_points.extend(
            str(x.get("headline", x)) if isinstance(x, dict) else str(x) for x in pts
        )

    # Programmatic guard: prevent premature goodbye in non-final segments
    if not is_last and full_dialogue:
        last_txt = full_dialogue[-1]["text"]
        if _GOODBYE_RE.search(last_txt):
            full_dialogue[-1]["text"] = "我們先休息一下，稍後馬上回來繼續聊下一個單元。"

    char_count = sum(len(d["text"]) for d in full_dialogue)
    print(f"[script] Segment '{segment_spec['title']}' done: {len(full_dialogue)} turns, {char_count} chars.")
    return full_dialogue


def _apply_correction(turn: Dict, corrected: str, sourced_numbers) -> str:
    """Vet one proposed replacement. Returns a rejection reason, or "" if applied."""
    original = turn["text"]
    corrected = _sanitize_taiwan_terms(corrected.strip())
    if not corrected:
        return "空字串"
    if corrected == original:
        return "沒有變動"
    ratio = len(corrected) / max(1, len(original))
    if not 0.6 <= ratio <= 1.6:
        return f"長度變動過大（{ratio:.2f}x）"
    if _FAREWELL_RE.search(corrected) and not _FAREWELL_RE.search(original):
        return "改寫後混入道別語"
    new_numbers = _significant_numbers(corrected) - _significant_numbers(original)
    unsourced = [v for v in new_numbers if not any(abs(v - sv) < 0.01 for sv in sourced_numbers)]
    if unsourced:
        return f"改寫後出現無來源的數字 {[f'{v:g}' for v in unsourced]}"
    turn["text"] = corrected
    return ""


def fact_check_episode(episode: Dict, brief: Dict, date_str: str) -> Dict:
    """Gate 3: a second model pass that looks ONLY for factual problems.

    This replaces the manual proofread. It can only rewrite the text of turns that
    already exist -- it cannot add, remove or reorder them -- and every proposed
    rewrite is vetted against the same number-reconciliation rules before it is
    applied. Any failure here leaves the episode exactly as it was, because a
    missing fact check is recoverable and a missing episode is not.
    """
    report = {"checked": False, "corrections": [], "rejected": [], "error": ""}
    if os.environ.get("FACT_CHECK", "1") == "0":
        report["error"] = "FACT_CHECK=0，跳過"
        print("[factcheck] 已停用，跳過")
        return report

    brief_map = {s.get("id"): s for s in brief.get("segments", [])}
    payload = []
    index: Dict[str, Dict] = {}
    counter = 0
    for seg in episode.get("segments", []):
        turns_payload = []
        for t in seg.get("dialogue", []):
            tid = f"t{counter}"
            counter += 1
            index[tid] = t
            turns_payload.append({"id": tid, "speaker": t["speaker"], "text": t["text"]})
        payload.append({
            "segment_id": seg.get("id"),
            "title": seg.get("title"),
            "sourced_material": brief_map.get(seg.get("id"), {}).get("talking_points", []),
            "dialogue": turns_payload,
        })

    prompt = f"""今天是 {date_str}。你是國際新聞 Podcast 的事實查核編輯。
下面是今天的逐字稿，以及每個單元當初採訪大綱裡「查證過的素材」。

請**只檢查事實正確性**，不要管文風、節奏、用詞或長度（那些已經有別的流程處理）。
請用 Google 搜尋確認你有疑慮的敘述。重點抓這五類：

1. **關係或方位被寫反**：誰對誰做了什麼、事情發生在哪一國、是誰送誰過去、誰制裁誰。
   （例：素材說「烏克蘭兒童被送到北韓的營區」，稿子寫成「北韓在海外設立的營區」就是讀反了。）
2. **數字與素材不符**：金額、百分比、人數、基點與 key_facts 對不上，或單位錯一個數量級。
3. **素材沒給卻憑空出現**的人名、地名、機構名、職稱、日期。
4. **具名指控缺少另一方回應**：報導某個人或企業被指控、被調查，卻沒講出對方的否認或說法。
   素材的 `must_include` 若有列，更是一定要講到。
5. **譯名前後不一致**，或使用中國大陸譯名而非台灣慣用譯名。

輸出純 JSON，不要加任何說明文字：
{{
  "corrections": [
    {{
      "id": "出問題那一句的 id（照抄，例如 t57）",
      "category": "relation|number|unsourced|missing_response|naming",
      "problem": "20 字內說明哪裡錯",
      "find": "**逐字抄錄**要被取代的那一小段原文（8～40 字，一個字都不要改，程式會用它定位）",
      "replace": "取代後的那一小段。只改錯的部分，前後文照抄。**不要重寫整句**，也不要加入素材沒有的新數字。"
    }}
  ]
}}

如果整份稿子沒有事實問題，就回 {{"corrections": []}}。

【逐字稿與素材】
{json.dumps(payload, ensure_ascii=False, indent=2)}
"""

    try:
        client = _get_client()
        print(f"[factcheck] 事實查核中（{SCRIPT_MODEL} + Google 搜尋）...")
        resp = client.models.generate_content(
            model=SCRIPT_MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(
                tools=[types.Tool(google_search=types.GoogleSearch())],
                temperature=0.0,
            ),
        )
        text = resp.text.strip()
        try:
            (OUTPUT_DIR / f"{date_str}_factcheck_raw.txt").write_text(text, encoding="utf-8")
        except Exception:
            pass
        match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
        json_str = match.group(1) if match else text
        if not json_str.startswith("{"):
            start, end = json_str.find("{"), json_str.rfind("}")
            if start == -1 or end == -1:
                raise ValueError("回應裡沒有 JSON")
            json_str = json_str[start : end + 1]
        proposed = json.loads(json_str).get("corrections", []) or []
        report["raw_len"] = len(text)
        print(f"[factcheck] 模型提出 {len(proposed)} 項（原始回應 {len(text)} 字元）")
    except Exception as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
        print(f"[factcheck] ⚠ 查核失敗，稿子原樣保留（{report['error']}）")
        return report

    report["checked"] = True
    seg_of = {
        id(t): seg
        for seg in episode.get("segments", [])
        for t in seg.get("dialogue", [])
    }
    all_turns = list(index.values())
    for c in proposed:
        label = f"{c.get('category','?')}｜{c.get('problem','')}"
        find = str(c.get("find") or c.get("original") or "").strip()
        repl = str(c.get("replace") or c.get("corrected") or "")
        if len(find) < 6:
            report["rejected"].append({"why": "引用太短，無法定位", "detail": label})
            continue
        turn = index.get(str(c.get("id", "")))
        # The id is a hint; the quoted fragment decides. On 2026-12-05 the model
        # named the wrong segment and turn for a real error it had spotted.
        if turn is None or find not in turn["text"]:
            matches = [t for t in all_turns if find in t["text"]]
            if len(matches) != 1:
                report["rejected"].append(
                    {"why": f"定位失敗（引用在稿中出現 {len(matches)} 次）", "detail": label}
                )
                continue
            turn = matches[0]
        if turn["text"].count(find) != 1:
            report["rejected"].append({"why": "引用在該句出現多次，無法安全取代", "detail": label})
            continue
        seg = seg_of.get(id(turn), {})
        sourced = _significant_numbers(
            json.dumps(brief_map.get(seg.get("id"), {}).get("talking_points", []), ensure_ascii=False)
        )
        before = turn["text"]
        why = _apply_correction(turn, before.replace(find, repl), sourced)
        if why:
            report["rejected"].append({"why": why, "detail": label})
        else:
            report["corrections"].append({
                "segment": seg.get("title"), "category": c.get("category"),
                "problem": c.get("problem"), "before": before, "after": turn["text"],
            })

    episode["total_chars"] = sum(
        len(t["text"]) for s in episode.get("segments", []) for t in s.get("dialogue", [])
    )
    print(f"[factcheck] 套用 {len(report['corrections'])} 項、退回 {len(report['rejected'])} 項")
    for c in report["corrections"]:
        print(f"    ✎ [{c['category']}] {c['problem']}")
        # Window on the edit itself. A fixed prefix hid the change whenever it
        # landed past the cut, which is most of the time now that corrections are
        # fragment-sized.
        before, after = c["before"], c["after"]
        head = len(os.path.commonprefix([before, after]))
        start = max(0, head - 16)
        print(f"       舊：{'…' if start else ''}{before[start:head + 40]}")
        print(f"       新：{'…' if start else ''}{after[start:head + 40]}")
    for r in report["rejected"]:
        print(f"    ✗ 退回（{r['why']}）：{r['detail']}")
    return report


def generate_full_episode_script(news_digest: str, date_str: str, mode: str = "full") -> Dict:
    """Orchestrate editorial brief + segmented scriptwriting."""
    if mode == "commentary":
        brief = create_commentary_brief(news_digest, date_str)
    elif mode == "light":
        brief = create_light_brief(news_digest, date_str)
    elif mode == "essay":
        brief = create_essay_brief(news_digest, date_str)
    else:
        brief = create_editorial_brief(news_digest, date_str, mode=mode)
    segments_spec = _build_segments_spec(mode)
    brief_map = {s["id"]: s for s in brief.get("segments", [])}

    episode_segments = []
    previous_closing = ""
    covered_topics: List[str] = []
    total_chars = 0

    for idx, spec in enumerate(segments_spec):
        b_seg = brief_map.get(spec["id"]) or (
            brief["segments"][idx] if idx < len(brief.get("segments", [])) else {"talking_points": []}
        )
        dialogue = generate_segment_script(
            segment_spec=spec,
            brief_segment=b_seg,
            date_str=date_str,
            is_first=(idx == 0),
            is_last=(idx == len(segments_spec) - 1),
            previous_closing=previous_closing,
            covered_topics=covered_topics,
        )
        for pt in b_seg.get("talking_points", []):
            label = pt.get("headline") if isinstance(pt, dict) else str(pt)
            covered_topics.append(str(label)[:70])
        if dialogue:
            # Safeguard: drop first line if LLM accidentally echoed previous closing
            if previous_closing and dialogue[0]["text"] in previous_closing:
                dialogue = dialogue[1:]
        if dialogue:
            previous_closing = f"{dialogue[-1]['speaker']}: {dialogue[-1]['text']}"
            total_chars += sum(len(d["text"]) for d in dialogue)
        episode_segments.append({
            "id": spec["id"],
            "title": spec["title"],
            "dialogue": dialogue,
        })

    episode = _dedupe_and_trim_episode({
        "date": date_str,
        "mode": mode,
        "episode_title": brief.get("episode_title", f"{date_str} 早安國際財經科技"),
        "episode_summary": brief.get("episode_summary", ""),
        "total_chars": total_chars,
        "segments": episode_segments,
    })
    episode["quote_warnings"] = _verify_source_quotes(brief, news_digest)
    episode["fact_check"] = fact_check_episode(episode, brief, date_str)
    episode["number_warnings"] = _report_unsourced_numbers(episode, brief)
    episode["scale_warnings"] = _verify_scale_words(brief, news_digest)
    episode["fact_receipts"] = _verify_fact_receipts(brief, news_digest)
    episode["year_fixes"] = _repair_wrong_future_years(episode, brief)
    episode["year_warnings"] = _report_past_year_as_future(episode)
    episode["double_warnings"] = _report_suspicious_doubles(episode)
    episode["retold_warnings"] = _report_retold_stories(episode, brief)
    try:
        (OUTPUT_DIR / f"{date_str}_factcheck.json").write_text(
            json.dumps(
                {
                    "quote_warnings": episode["quote_warnings"],
                    "fact_check": episode["fact_check"],
                    "number_warnings": episode["number_warnings"],
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    except Exception as exc:
        print(f"[factcheck] (could not save report: {exc})")
    episode = _independent_review_and_polish(episode)
    return episode


def _independent_review_and_polish(episode: Dict) -> Dict:
    """Independent Gemini API editor pass (for Tier-3 fallback) applying personas.md 5-point review."""
    try:
        client = _get_client()
        personas_path = Path(__file__).resolve().parent / "personas.md"
        personas_text = personas_path.read_text(encoding="utf-8") if personas_path.exists() else ""

        flat_refs = []
        lines = []
        idx = 0
        for seg in episode.get("segments", []):
            for turn in seg.get("dialogue", []):
                idx += 1
                flat_refs.append(turn)
                lines.append(f"[{idx:03d}] {turn['speaker']}: {turn['text']}")
        if not lines:
            return episode

        prompt = f"""你是台灣財經科技 Podcast 的獨立審稿總編輯與第一位聽眾。請只依下方節目規範逐句檢查腳本，找出真正需要修正的句子並回傳精簡 JSON 陣列（不需改動的句子不要回傳）。

【節目規範】
{personas_text}

【重點檢查 5 項】
1. 前後矛盾、重複主題、不自然跳題
2. 打破第四面牆（唸出節目分段規則或結尾報菜名）
3. 生硬書面語或中國大陸用語 → 改為道地台灣老友聊天口吻
4. 違反人設或禁詞（不可寫成夫妻同住、無「哈哈/呵呵」、無單字「對，/對！」開頭、用「越來越」、無台灣國內政治）
5. TTS 唸稿地雷（超過 90 字的超長句縮短、羅馬數字改阿拉伯數字、易誤讀簡稱）

【逐句腳本】
{chr(10).join(lines)}

請只輸出純 JSON 陣列，格式如下（最多修正 30 句最關鍵問題，沒問題則回傳 []）：
[{{"idx": 12, "text": "修正後的完整台詞（保留原講者語氣）"}}]
"""
        print(f"[reviewer-api] Running independent Gemini API review pass on {len(flat_refs)} turns...", flush=True)
        resp = client.models.generate_content(
            model=SCRIPT_MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(temperature=0.2),
        )
        raw = (resp.text or "").strip()
        m = re.search(r"```(?:json)?\s*(\[.*?\])\s*```", raw, re.DOTALL)
        jstr = m.group(1) if m else raw
        if not jstr.startswith("["):
            s, e = jstr.find("["), jstr.rfind("]")
            if s != -1 and e != -1:
                jstr = jstr[s : e + 1]
        patches = json.loads(jstr)
        applied = 0
        for item in patches:
            ti = int(item.get("idx", 0)) - 1
            new_txt = _sanitize_taiwan_terms(str(item.get("text", "")).strip())
            if 0 <= ti < len(flat_refs) and 6 <= len(new_txt) <= 110:
                flat_refs[ti]["text"] = new_txt
                applied += 1
        episode["total_chars"] = sum(len(t["text"]) for t in flat_refs)
        print(f"[reviewer-api] Applied {applied} editorial fixes (total {episode['total_chars']} chars).", flush=True)
    except Exception as exc:
        print(f"[reviewer-api] Skipped independent review pass due to error: {exc}", flush=True)
    return episode


def generate_special_episode_script(topic: str, date_str: str, minutes: int = 20) -> Dict:
    """Deep-dive special episode generator for any custom topic using Google Search grounding."""
    client = _get_client()
    total_target = max(1200, int(minutes * 220))

    chapter_templates = [
        {"id": "ch1_intro", "weight": 26, "role": "破題開場與背景脈絡：為什麼這個主題現在這麼重要？用生活化方式帶聽眾入門，交代關鍵背景與歷史起點。"},
        {"id": "ch2_core", "weight": 32, "role": "核心拆解與深度剖析：深入講解背後的技術原理、商業模式、關鍵數據或運作邏輯，把複雜概念講得通俗透徹。"},
        {"id": "ch3_impact", "weight": 28, "role": "產業格局、風險與投資/市場視角：有哪些主要玩家、競爭優勢與潛在風險？對台灣供應鏈、美股或一般人有什麼實際影響？"},
        {"id": "ch4_wrap", "weight": 14, "role": "未來觀察指標與收尾總結：整理 3 個未來值得持續追蹤的關鍵指標，自然簡潔道別（感謝收聽、我們下集見）。"},
    ]
    for ch in chapter_templates:
        ch["target_chars"] = max(400, int(total_target * (ch["weight"] / 100.0)))

    research_prompt = f"""
今天是 {date_str}。你是台灣最受歡迎的財經科技深度 Podcast 總編輯。
請針對聽眾指定的特別企劃主題：「{topic}」，運用 Google 搜尋進行最新、深入的事實查證，規劃一集約 {minutes} 分鐘的深度雙人對談大綱。

【章節架構】
{json.dumps([{"id": c["id"], "role": c["role"]} for c in chapter_templates], ensure_ascii=False, indent=2)}

【嚴格要求】
1. 所有數據、公司、人名、時間軸與案例必須經過 Google 搜尋查證，嚴禁編造。
2. 全程使用道地台灣繁體中文，嚴禁中國大陸用語。
3. 請以純 JSON 格式回覆：
{{
  "episode_title": "吸引人的專題標題（不用加【特別企劃】，系統會自動加上）",
  "episode_summary": "100字以內的專題簡介",
  "sources": ["來源媒體或機構1：主題", "來源2：主題", "來源3：主題"],
  "segments": [
    {{
      "id": "對應章節 id",
      "title": "吸引人的章節小標",
      "talking_points": ["查證後的具體重點1（含數據與案例）", "重點2...", "重點3..."]
    }}
  ]
}}
"""
    print(f"[special] Researching topic '{topic}' with Google Search grounding ({SCRIPT_MODEL})...")
    resp = client.models.generate_content(
        model=SCRIPT_MODEL,
        contents=research_prompt,
        config=types.GenerateContentConfig(
            tools=[types.Tool(google_search=types.GoogleSearch())],
            temperature=0.25,
        ),
    )
    text = resp.text.strip()
    match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    json_str = match.group(1) if match else text
    if not json_str.startswith("{"):
        start, end = json_str.find("{"), json_str.rfind("}")
        if start != -1 and end != -1:
            json_str = json_str[start : end + 1]
    brief = json.loads(json_str)

    raw_title = _sanitize_taiwan_terms(brief.get("episode_title", topic))
    episode_title = raw_title if raw_title.startswith("【特別企劃】") else f"【特別企劃】{raw_title}"
    summary = _sanitize_taiwan_terms(brief.get("episode_summary", f"深度專題對談：{topic}"))
    sources = brief.get("sources") or []
    if sources:
        src_text = " / ".join(_sanitize_taiwan_terms(str(s)) for s in sources[:8])
        summary = f"{summary}\n\n【專題參考來源】{src_text}"

    print(f"[special] Title: {episode_title}")
    brief_map = {s["id"]: s for s in brief.get("segments", [])}

    episode_segments = []
    previous_closing = ""
    total_chars = 0

    for idx, ch in enumerate(chapter_templates):
        b_seg = brief_map.get(ch["id"]) or (
            brief["segments"][idx] if idx < len(brief.get("segments", [])) else {"title": ch["id"], "talking_points": []}
        )
        spec = {
            "id": ch["id"],
            "title": b_seg.get("title", ch["id"]),
            "target_chars": ch["target_chars"],
            "instructions": f"本集特別企劃主題是「{topic}」。本段任務：{ch['role']}",
        }
        dialogue = generate_segment_script(
            segment_spec=spec,
            brief_segment=b_seg,
            date_str=date_str,
            is_first=(idx == 0),
            is_last=(idx == len(chapter_templates) - 1),
            previous_closing=previous_closing,
        )
        if dialogue and previous_closing and dialogue[0]["text"] in previous_closing:
            dialogue = dialogue[1:]
        if dialogue:
            previous_closing = f"{dialogue[-1]['speaker']}: {dialogue[-1]['text']}"
            total_chars += sum(len(d["text"]) for d in dialogue)
        episode_segments.append({
            "id": spec["id"],
            "title": spec["title"],
            "dialogue": dialogue,
        })

    return {
        "date": date_str,
        "mode": "special",
        "topic": topic,
        "episode_title": episode_title,
        "episode_summary": summary,
        "total_chars": total_chars,
        "segments": episode_segments,
    }


def generate_topic_suggestions(news_digest: str, date_str: str) -> List[Dict[str, str]]:
    """Generate 6 timely, high-value deep-dive special episode suggestions based on current news."""
    client = _get_client()
    prompt = f"""
今天是 {date_str}。請根據以下最新國際財經、科技 AI 與產業新聞，搭配 Google 搜尋確認近期最火熱、最值得花 20 分鐘深度拆解的 **6 個特別企劃專題題目**。

【新聞素材】
{news_digest[:8000]}

【要求】
1. 涵蓋美股財經、AI 科技、國際地緣經濟、台灣半導體/供應鏈四大方向，嚴格排除台灣國內政治。
2. 每個題目要具體、有好奇心鉤子（不要太泛），並附上一句 20 字以內的推薦理由。
3. 全程使用道地台灣繁體中文，嚴禁中國大陸用語。
4. 以純 JSON 陣列回覆：
[
  {{"topic": "專題題目1", "tag": "美股財經", "reason": "一句話推薦理由"}},
  ...
]
"""
    print("[suggestions] Generating timely special-episode suggestions...")
    resp = client.models.generate_content(
        model=SCRIPT_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            tools=[types.Tool(google_search=types.GoogleSearch())],
            temperature=0.35,
        ),
    )
    text = resp.text.strip()
    match = re.search(r"```(?:json)?\s*(\[.*?\])\s*```", text, re.DOTALL)
    json_str = match.group(1) if match else text
    if not json_str.startswith("["):
        start, end = json_str.find("["), json_str.rfind("]")
        if start != -1 and end != -1:
            json_str = json_str[start : end + 1]
    items = json.loads(json_str)
    cleaned = []
    for item in items[:6]:
        cleaned.append({
            "topic": _sanitize_taiwan_terms(str(item.get("topic", ""))),
            "tag": _sanitize_taiwan_terms(str(item.get("tag", "焦點"))),
            "reason": _sanitize_taiwan_terms(str(item.get("reason", ""))),
        })
    return cleaned
