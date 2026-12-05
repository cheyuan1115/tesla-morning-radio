import re

# Hidden Taiwan Mandarin pronunciation map for Qwen3-TTS (applied ONLY before TTS, never shown in text)
TW_PRONUNCIATION_MAP = [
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


def apply_tw_pronunciation(text: str) -> str:
    """Clean awkward particles and apply Taiwan Mandarin phonetic overrides for Qwen3-TTS."""
    text = _format_iso_dates(text)
    text = re.sub(r"^[欸哎]\s*[，,]?\s*", "", text)
    text = re.sub(r"([，。！？!?\s])[欸哎](?=[，。！？!?\s\u4e00-\u9fff])", r"\1", text)
    text = text.replace("哈囉", "嗨")
    text = re.sub(r"囉(?=[，。！？!?]|$)", "了", text)
    text = re.sub(r"[耶喔](?=[，。！？!?]|$)", "", text)
    for src, dst in TW_PRONUNCIATION_MAP:
        text = text.replace(src, dst)
    text = _fix_zhe(text)
    return text.strip()
