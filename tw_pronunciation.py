import re

# Hidden Taiwan Mandarin pronunciation map for Qwen3-TTS (applied ONLY before TTS, never shown in text)
TW_PRONUNCIATION_MAP = [
    # Reported by ear 2026-12-05: 發酵 and 酵母菌 came out 發「教」and「教」母菌.
    # Qwen3-TTS reads the mainland value of every character below. Scanning 6,596
    # generated turns for characters whose Taiwan reading differs showed how much
    # was riding on it: 俄 146 times (俄羅斯 82, 俄烏 23) in news episodes alone,
    # 酵 118, 菌 68, 諷 38. Each replacement is an unambiguous homophone of the
    # TAIWAN reading, and never shows up in the text a human reads.
    ("酵", "笑"),            # ㄒㄧㄠˋ, not jiào -- 發酵, 酵母
    ("菌", "俊"),            # ㄐㄩㄣˋ, not jūn -- 細菌, 酵母菌
    ("俄羅斯", "餓羅斯"),    # ㄜˋ, not é
    ("俄烏", "餓烏"),
    ("俄國", "餓國"),
    ("俄", "餓"),
    ("諷刺", "鳳刺"),        # ㄈㄥˋ, not fěng
    ("嘲諷", "嘲鳳"),
    ("諷", "鳳"),
    ("垃圾", "樂色"),        # ㄌㄜˋ ㄙㄜˋ, not lā jī
    ("獺祭", "踏祭"),        # ㄊㄚˋ ㄐㄧˋ, not tǎ jì
    ("獺", "踏"),            # 水獺／海獺／獺祭在台灣皆讀四聲 ㄊㄚˋ
    # 輾壓／輾過／輾碎的「輾」在台灣讀 ㄋㄧㄢˇ（同「碾」）。OpenCC t2s 會把
    # 「輾」原樣轉成簡體「辗」，而簡體的「辗」只有 zhǎn 一個音，所以 TTS 念成
    # 「zhǎn 壓」。改寫成「碾」（簡繁同形，讀 niǎn）即可。
    # 只改這幾個詞，不改單字「輾」——「輾轉」讀 ㄓㄢˇ 是對的。
    ("輾壓", "碾壓"),
    ("輾過", "碾過"),
    ("輾碎", "碾碎"),
    ("拚", "拼"),            # OpenCC t2s 保留「拚」，簡體 TTS 會誤讀成 pàn/pēng；一律轉「拼」pīn
    ("砲", "炮"),            # OpenCC t2s 保留石字旁「砲」，簡體 TTS 不認得會亂唸成「瓦」（砲轟→瓦轟）；一律轉火字旁「炮」pào
    ("矽", "戲"),            # 大陸寫「硅」，簡體 TTS 不認識「矽」會誤讀成 xū（噓）；台灣讀四聲 ㄒㄧˋ（矽谷、矽晶圓、矽光子）
    ("業績", "業機"),        # ㄐㄧ, not jì
    ("成績", "成機"),        # ㄐㄧ, not jì
    ("績效", "機效"),        # ㄐㄧ, not jì
    # Reported by ear 2026-12-10 in the 日本機場大當機 segment: 當機 came out
    # ㄉㄤ ㄐㄧ (dāng jī). The crash sense is ㄉㄤˋ ㄐㄧ -- 蕩 (t2s -> 荡, dàng only)
    # is an unambiguous homophone. 當機立斷 really IS dāng, so it is pinned to
    # 噹 (t2s -> 当, dāng) on the line above, which also removes the substring
    # 當機 before the next rule can see it. Order matters: keep them adjacent.
    ("當機立斷", "噹機立斷"),
    ("當機", "蕩機"),        # ㄉㄤˋ, not dāng -- 當機, 大當機, 當機了
    ("檔案", "擋案"),        # ㄉㄤˇ, not dàng
    ("檔次", "擋次"),        # ㄉㄤˇ, not dàng
    ("液體", "意體"),        # ㄧˋ, not yè
    ("溶液", "容意"),        # ㄧˋ, not yè
    ("包庇", "包屁"),        # ㄆㄧˋ, not bì
    ("打烊", "打洋"),        # 台灣口語習慣讀二聲 ㄉㄚˇ ㄧㄤˊ（不打洋）
    ("倒楣", "島梅"),        # 台灣讀三聲 ㄉㄠˇ ㄇㄟˊ，避免 TTS 誤讀成四聲 ㄉㄠˋ ㄇㄟˊ
    ("倒霉", "島梅"),        # 同上（簡繁異體）
    ("賓果", "Bingo"),       # 台灣口語直接說英文 Bingo，唸中文「賓果」不自然
    ("微調", "維條"),        # 必須放「微→維」前面，否則「維調」會被 TTS 把調誤讀成四聲 diào
    ("微", "維"),            # 台灣讀二聲 ㄨㄟˊ（超微、微軟、稍微、微笑），大陸讀一聲 wēi
    ("超酷", "超庫"),        # 鎖定「酷」四聲 kù，避免 TTS 滑音或誤讀
    ("好酷", "好庫"),        # 同上
    ("很衰", "很雖"),        # 台灣口語「倒楣」義的衰讀 suī（雖），保留衰退／衰落讀 shuāi
    ("好衰", "好雖"),
    ("真衰", "真雖"),
    ("超衰", "超雖"),
    ("太衰", "太雖"),
    ("夠衰", "夠雖"),
    ("衰爆", "雖爆"),
    ("衰透", "雖透"),
    # 2026-12-12 聽出來的：嚇阻唸成 ㄒㄧㄚˋ ㄗㄨˇ。嚇是破音字，威嚇／恐嚇／嚇阻
    # 都讀 ㄏㄜˋ，只有嚇到／嚇人讀 ㄒㄧㄚˋ。赫（t2s 後仍是赫）只有 hè 一個音，
    # 是乾淨的同音替身。只換「嚇阻」，不動「嚇到」「嚇人」那類。
    ("嚇阻", "赫阻"),
    ("威嚇", "威赫"),
    ("恐嚇", "恐赫"),
    # 2026-12-13 聽出來的：屏息以待的「屏」讀三聲 ㄅㄧㄥˇ（同「餅」），避免 TTS 誤讀成二聲 píng。
    ("屏息", "餅息"),
    ("屏氣", "餅氣"),
    # 2026-12-16 聽出來的：阿公阿嬤的「嬤」經 OpenCC 轉簡體「嬷」後，TTS 會誤讀成大陸音 mó（老嬷嬷）；台灣讀四聲 ㄇㄚˋ（同「罵」）。
    ("阿嬤", "阿罵"),
    ("嬤", "罵"),
    # 2026-12-16 聽出來的：中鏢的「中」讀四聲 ㄓㄨㄥˋ（同「仲」），避免 TTS 誤讀成一聲 zhōng。
    ("中鏢", "仲鏢"),
    ("中標", "仲標"),
    ("中獎", "仲獎"),
    ("中彈", "仲彈"),
    ("中計", "仲計"),
    ("命中", "命仲"),
    # 2026-12-17 聽出來的：因為後面有 ("擊", "集")，會把「重擊」變成「重集」，導致 TTS 誤讀成二聲 chóng jí；
    # 必須在 ("擊", "集") 之前先把「重擊」鎖成「仲集」（四聲 zhòng jí），順手防重創／重罰／重傷／重挫。
    ("重擊", "仲集"),
    ("重創", "仲創"),
    ("重罰", "仲罰"),
    ("重傷", "仲傷"),
    ("重挫", "仲挫"),
    ("重摔", "仲摔"),
    # 2026-12-19 聽出來的：執行長的「長」偶爾會被 TTS 誤讀成二聲 cháng（長短的長），鎖成三聲「掌」zhǎng。
    ("執行長", "執行掌"),
    ("董事長", "董事掌"),
    ("財務長", "財務掌"),
    ("營運長", "營運掌"),
    ("技術長", "技術掌"),
    ("策略長", "策略掌"),
    ("秘書長", "秘書掌"),
    ("參謀總長", "參謀總掌"),
    # 2026-12-22 聽出來的：因為前面把「業績」轉成「業機」，「業績長紅」變成「業機長紅」，
    # 導致 TTS 把「機長」的長誤讀成三聲 zhǎng。用無歧義同音字「常」(cháng) 鎖定「長紅」，
    # 並先保護少數讀三聲 zhǎng 的皮膚症狀詞（長紅疹／長紅斑／長紅點）。
    ("長紅疹", "掌紅疹"),
    ("長紅斑", "掌紅斑"),
    ("長紅點", "掌紅點"),
    ("長紅", "常紅"),
    # 2026-12-20 聽出來的：峇里島的「峇」經 OpenCC t2s 保留後，簡體 TTS 不認得（大陸寫「巴厘島」）會誤讀；
    # 台灣讀一聲 ㄅㄚ（同「巴」），一律轉「巴」。
    ("峇里島", "巴里島"),
    ("峇里", "巴里"),
    ("峇", "巴"),
    ("NYSE", "N Y S E"),     # 避免 TTS 把 NYSE 誤讀成單字，拆開字母穩唸 N-Y-S-E
    ("愈來愈", "越來越"),    # 台灣口語習慣講「越來越」
    # Ear-tested 2026-12-06 on Base-bf16: 對厚/對吼/對齁/對喔/對耶/喔對喔 either
    # sound unnatural or swallow the trailing particle; 對啊 / 對呀 / 對喲 work cleanly.
    ("喔對喔", "對喲"),
    ("對厚", "對喲"),
    ("對吼", "對喲"),
    ("對齁", "對喲"),
    ("對喔", "對喲"),
    ("對耶", "對呀"),
    ("頭髮", "頭法"),        # ㄈㄚˇ, not fà
    ("髮型", "法型"),
    ("理髮", "理法"),
    ("髮", "法"),
    ("攜帶", "西帶"),        # ㄒㄧ, not xié
    ("攜手", "西手"),
    ("攜", "西"),
    ("蝸牛", "瓜牛"),        # ㄍㄨㄚ, not wō
    ("寂寞", "急寞"),        # ㄐㄧˊ, not jì
    # 血 is only rewritten inside compounds that take ㄒㄧㄝˇ in Taiwan. No
    # catch-all: 血緣 and 心血 keep ㄒㄩㄝˋ, so replacing every 血 would trade one
    # wrong reading for another.
    ("血液", "寫亦"),        # ㄒㄧㄝˇ ㄧˋ, not xuè yè
    ("血壓", "寫壓"),
    ("血糖", "寫糖"),
    ("血型", "寫型"),
    ("出血", "出寫"),
    ("流血", "流寫"),
    ("牽一髮", "牽一法"),
    ("人人自危", "人人自維"),
    ("皮皮剉", "皮皮錯"),
    ("黏著度", "黏卓度"),
    ("黏著", "黏卓"),
    ("附著", "附卓"),
    ("著陸", "卓陸"),
    ("膠著", "膠卓"),
    ("都會區", "嘟會區"),
    ("大都會", "大嘟會"),
    ("都會生活", "嘟會生活"),
    ("都會交通", "嘟會交通"),
    ("都市", "嘟市"),
    ("首都", "首嘟"),
    ("煞車", "殺車"),
    ("切削", "切蕭"),
    ("剖析", "拆解"),
    ("質", "直"),
    ("意思", "意似"),
    ("曝露", "瀑露"),
    ("暴露", "瀑露"),
    ("曝光", "瀑光"),
    ("突擊", "圖集"),
    ("擊", "集"),
    ("邏輯", "羅集"),
    ("企業", "氣業"),
    ("企圖", "氣圖"),
    ("企劃", "氣劃"),
    ("成長期", "成長奇"),
    ("長期", "常奇"),
    ("期", "奇"),
    ("前夕", "前細"),
    ("除夕", "除細"),
    ("夕陽", "細陽"),
    ("衝突", "衝圖"),
    ("突破", "圖破"),
    ("突發", "圖發"),
    ("突然", "圖然"),
    ("危機", "維機"),
    ("危險", "維險"),
    ("危及", "維及"),
    ("危急", "維急"),
    ("研究", "研就"),
    ("息", "習"),
    ("主角", "主腳"),
    ("角色", "腳色"),
    ("配角", "配腳"),
    ("跌", "蝶"),
    ("共識", "共是"),
    ("意識", "意是"),
    ("知識", "知是"),
    ("常識", "常是"),
    ("辨識", "辨是"),
    ("見識", "見是"),
    ("認識", "認是"),
    ("賞識", "賞是"),
    ("技術成熟", "技術到位"),
    ("相當成熟", "相當到位"),
    ("越來越成熟", "越來越到位"),
    ("不夠成熟", "不夠到位"),
    ("還沒成熟", "還沒到位"),
    ("市場成熟", "市場穩健"),
    ("成熟市場", "穩健市場"),
    ("哈囉", "嗨"),
]


def _format_iso_dates(text: str) -> str:
    """Convert YYYY-MM-DD into natural spoken Mandarin date (e.g., 二零二六年十二月四號)."""
    digits = "零一二三四五六七八九"

    def _num_cn(n: int) -> str:
        if n < 10:
            return digits[n]
        if n < 20:
            return "十" + ("" if n == 10 else digits[n - 10])
        tens, ones = divmod(n, 10)
        return digits[tens] + "十" + ("" if ones == 0 else digits[ones])

    def _repl(m: re.Match) -> str:
        y, mo, d = m.group(1), int(m.group(2)), int(m.group(3))
        y_cn = "".join(digits[int(c)] for c in y)
        return f"{y_cn}年{_num_cn(mo)}月{_num_cn(d)}號"

    return re.sub(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", _repl, text)


# ─────────────────────────────────────────────────────────────────────
# Arabic numerals -> spoken Mandarin.
#
# Qwen3-TTS reads a digit run one digit at a time: "2,650 億美元" came out as
# "二六五零億", "5%" never became "百分之五", and "12 月 4 日" was spelled out.
# The model writes Chinese numerals most of the time but not always, so convert
# whatever is left here, in the hidden pronunciation layer, where it never
# changes the text a human reads.
# ─────────────────────────────────────────────────────────────────────

_CN_D = "零一二三四五六七八九"
_UNITS = ("", "十", "百", "千")


def _cn_below_10k(n: int, colloquial: bool) -> str:
    """0-9999. colloquial=True reads a leading 2 as 兩 (兩百五十三, not 二百五十三)."""
    if n == 0:
        return _CN_D[0]
    out = ""
    digits = str(n)
    length = len(digits)
    for i, ch in enumerate(digits):
        d = int(ch)
        pos = length - i - 1          # 0=ones, 1=tens, 2=hundreds, 3=thousands
        if d == 0:
            if out and not out.endswith(_CN_D[0]) and int(digits[i:]) != 0:
                out += _CN_D[0]
            continue
        if d == 1 and pos == 1 and not out:
            out += _UNITS[pos]        # 十五, not 一十五
            continue
        name = _CN_D[d]
        if d == 2 and colloquial and pos >= 2:
            name = "兩"               # 兩百, 兩千
        out += name + _UNITS[pos]
    return out


def _cn_int(n: int, colloquial: bool = True) -> str:
    if n < 0:
        return "負" + _cn_int(-n, colloquial)
    if n < 10000:
        return _cn_below_10k(n, colloquial)
    for scale, name in ((10 ** 12, "兆"), (10 ** 8, "億"), (10 ** 4, "萬")):
        if n >= scale:
            high, low = divmod(n, scale)
            head = _cn_int(high, colloquial)
            if colloquial and head == "二":
                head = "兩"           # 兩萬, 兩億 -- never 二萬
            out = head + name
            if low:
                # 兩億零三百 needs the 零; 兩億三千 does not.
                if low < scale // 10:
                    out += _CN_D[0]
                out += _cn_int(low, colloquial)
            return out
    return _cn_below_10k(n, colloquial)


def _cn_number(token: str, colloquial: bool = True) -> str:
    """"2,650" -> 兩千六百五十 ; "3.2" -> 三點二"""
    token = token.replace(",", "").strip()
    if not token:
        return token
    if "." in token:
        whole, _, frac = token.partition(".")
        head = _cn_int(int(whole), colloquial) if whole else _CN_D[0]
        return head + "點" + "".join(_CN_D[int(c)] for c in frac if c.isdigit())
    try:
        return _cn_int(int(token), colloquial)
    except ValueError:
        return token


def _cn_digits(token: str) -> str:
    """Read digit by digit, which is how a year is said: 2027 -> 二零二七."""
    return "".join(_CN_D[int(c)] for c in token if c.isdigit())


def _speak_numbers(text: str) -> str:
    # Percentages first, so the number inside is not consumed by a later rule.
    text = re.sub(r"([\d,]+(?:\.\d+)?)\s*%", lambda m: "百分之" + _cn_number(m.group(1)), text)
    # A year is read digit by digit, unlike every other number.
    text = re.sub(r"(?<!\d)(\d{4})\s*年", lambda m: _cn_digits(m.group(1)) + "年", text)
    # Dates.
    text = re.sub(r"(?<!\d)(\d{1,2})\s*月\s*(\d{1,2})\s*[日號]",
                  lambda m: f"{_cn_int(int(m.group(1)), False)}月{_cn_int(int(m.group(2)), False)}號", text)
    text = re.sub(r"(?<!\d)(\d{1,2})\s*月(?!\s*\d)",
                  lambda m: _cn_int(int(m.group(1)), False) + "月", text)
    text = re.sub(r"(?<!\d)(\d{1,2})\s*[日號](?!\s*\d)",
                  lambda m: _cn_int(int(m.group(1)), False) + "號", text)
    # Hardware and form names: F-16 -> F十六, 10-Q -> 十Q.
    text = re.sub(r"(?<![A-Za-z0-9])([A-Za-z]{1,3})-(\d{1,3})(?![0-9])",
                  lambda m: m.group(1) + _cn_int(int(m.group(2)), False), text)
    text = re.sub(r"(?<![A-Za-z0-9])(\d{1,3})-([A-Za-z]{1,3})(?![A-Za-z])",
                  lambda m: _cn_int(int(m.group(1)), False) + m.group(2), text)
    # Scaled amounts, then anything still left.
    text = re.sub(r"([\d,]+(?:\.\d+)?)\s*(兆|億|萬|千|百)",
                  lambda m: _cn_number(m.group(1)) + m.group(2), text)
    # Not \w: a Han character counts as a word character in Python, so this rule
    # used to skip every number glued to its unit. "78歲" survived into the audio
    # as "七八歲"; only a number that happened to have a space before its unit
    # ("2,650 億") was being converted at all.
    text = re.sub(r"(?<![A-Za-z0-9.])([\d,]+(?:\.\d+)?)(?![A-Za-z0-9%])",
                  lambda m: _cn_number(m.group(1)), text)
    # The digits often arrived spaced off from their unit ("高達 2,650 億"), and
    # the gap becomes an audible pause once they are words.
    text = re.sub(r"(?<=[一-鿿])\s+(?=[一-鿿])", "", text)
    return text


_ZHU_WORDS = ("著作", "著名", "顯著", "显著", "卓著", "昭著", "原著", "名著", "編著", "编著", "合著", "著稱", "著称", "著述", "專著", "专著")


def _fix_zhe(text: str) -> str:
    """OpenCC t2s keeps 著 (read as zhù in Simplified Chinese). Convert particle 著 -> 着 except true zhù words."""
    placeholders = {}
    for i, w in enumerate(_ZHU_WORDS):
        if w in text:
            token = f"__ZHU{i}__"
            placeholders[token] = w
            text = text.replace(w, token)
    text = text.replace("著", "着")
    for token, w in placeholders.items():
        text = text.replace(token, w)
    return text


_ROMAN_NUMERALS = {
    "II": "二", "III": "三", "IV": "四", "V": "五", "VI": "六",
    "VII": "七", "VIII": "八", "IX": "九", "X": "十", "XI": "十一", "XII": "十二",
}


def _speak_roman_numerals(text: str) -> str:
    """Convert standalone Roman numerals (II..XII) after spaces so 'GTA VI' reads 'GTA 六', not 'gtavi'."""
    # Never touch single 'I' (English pronoun) or words like 'X' when standalone Twitter/X (only convert X if preceded by a title word, so restrict to II..IX + XI..XII).
    pat = r"(?<=[A-Za-z0-9\s])(VIII|VII|XII|III|IV|VI|IX|XI|II|V)(?=$|[^A-Za-z0-9])"
    return re.sub(
        r"(?<=\s)(VIII|VII|XII|III|IV|VI|IX|XI|II|V)(?=$|[^A-Za-z0-9])",
        lambda m: _ROMAN_NUMERALS[m.group(1)],
        text,
    )


def apply_tw_pronunciation(text: str) -> str:
    """Clean awkward particles and apply Taiwan Mandarin phonetic overrides for Qwen3-TTS."""
    text = _format_iso_dates(text)
    text = _speak_roman_numerals(text)
    text = _speak_numbers(text)
    text = re.sub(r"^[欸哎]\s*[，,]?\s*", "", text)
    text = re.sub(r"([，。！？!?\s])[欸哎](?=[，。！？!?\s\u4e00-\u9fff])", r"\1", text)
    text = text.replace("哈囉", "嗨")
    text = re.sub(r"囉(?=[，。！？!?]|$)", "了", text)
    text = re.sub(r"[耶喔](?=[，。！？!?]|$)", "", text)
    for src, dst in TW_PRONUNCIATION_MAP:
        text = text.replace(src, dst)
    text = _fix_zhe(text)
    return text.strip()
