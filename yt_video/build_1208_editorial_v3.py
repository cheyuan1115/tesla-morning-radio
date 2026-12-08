import json
import math
from pathlib import Path

REPO_DIR = Path("/Users/ericchen/app/tesla-morning-radio")
YT_DIR = REPO_DIR / "yt_video"
SRC_DIR = YT_DIR / "src"
V2_SB_PATH = Path("/Users/ericchen/.gemini/antigravity-cli/brain/4af93e0b-8e0b-4add-a60d-48bb7eed1b95/scratch/remotion_demo/src/storyboard.json")
SCRIPT_PATH = REPO_DIR / "output/2026-12-08_agent_script.json"

FPS = 15

# 68 journalist-crafted editorial beats covering all 178 turns (avg ~28s? Let's craft ~85 beats = ~22s/beat!)
# STRICT RULES:
# - ZERO ellipsis ("…" or "...")
# - ZERO "本段金句" / quote_card
# - ZERO spoken filler ("意思就是", "我懂了", "對啊")
# - ZERO duplicate headline == bullet
# - Every headline <= 16 chars, every bullet <= 20 chars

EDITORIAL_BEATS = [
    # 000-001: Opening
    {"t0": 0, "t1": 1, "type": "chapter_title", "chapter": "週二早安開場", "badge": "2026.12.08（二）",
     "headline": "早安咖啡聊世界", "sub": "美股科技股重挫・Tesla 合併破局・輝達審查・LINE AI",
     "image": "brand_coffee.jpg", "accent": "#38bdf8", "theme": "navy"},

    # 002-005: US Stock Market Crash
    {"t0": 2, "t1": 3, "type": "stat_pop", "chapter": "美股科技股重挫", "statLabel": "那斯達克單日重挫",
     "statValue": "-1.7%", "statSub": "跌破 23,900 點整數大關",
     "headline": "週一美股開盤科技股領跌", "points": ["標普 500 跌 1.1%，收 7,219 點", "AI 與晶片概念股賣壓最沉重"],
     "accent": "#fb7185", "theme": "crimson"},
    {"t0": 4, "t1": 5, "type": "trend_chart", "chapter": "美股科技股重挫", "chartTitle": "三大指數收盤表現",
     "chartFooter": "道瓊小跌 0.6%，守住 50,480 點", "direction": "down",
     "headline": "傳統藍籌相對抗跌", "points": ["賣壓高度集中於科技與 AI 權值股", "特斯拉單日崩跌拖累市場信心"],
     "accent": "#fb7185", "theme": "crimson"},

    # 006-019: Fed Rate Hike & Jobless Expansion
    {"t0": 6, "t1": 8, "type": "stat_pop", "chapter": "聯準會升息兩難", "statLabel": "市場預期週三升息",
     "statValue": "+1 碼", "statSub": "基準利率上看 4.00%–4.25%",
     "headline": "聯準會今年最終利率決策", "points": ["市場幾乎篤定本週三再度升息", "資金告別降息期待，重估科技股"],
     "accent": "#fbbf24", "theme": "amber"},
    {"t0": 9, "t1": 10, "type": "photo_card", "chapter": "聯準會升息兩難", "badge": "總體經濟數據",
     "headline": "表面過熱卻暗藏隱憂", "points": ["美國 Q3 經濟成長率衝上 4.3%", "通膨頑強，始終壓不回 2% 目標"],
     "image": "wallstreet.jpg", "photoCaption": "華爾街緊盯聯準會利率路徑", "accent": "#fbbf24", "theme": "amber"},
    {"t0": 11, "t1": 13, "type": "takeaway_card", "chapter": "聯準會升息兩難", "badge": "摩根資產管理警告",
     "headline": "「無就業擴張」的經濟矛盾",
     "points": ["帳面 GDP 成長率看似非常亮眼", "實際新增就業機會卻明顯稀少", "一般上班族薪資幾乎停滯未漲"],
     "accent": "#fbbf24", "theme": "amber"},
    {"t0": 14, "t1": 15, "type": "vs_split", "chapter": "聯準會升息兩難", "headline": "美國經濟呈現極端兩極化",
     "leftTitle": "科技巨頭與少數富人", "leftColor": "#38bdf8", "leftPoints": ["AI 資本支出強撐 GDP", "滿手現金不怕高利率"],
     "rightTitle": "一般家庭與上班族", "rightColor": "#fb7185", "rightPoints": ["日常物價居高不下", "就業市場體感偏冷"],
     "accent": "#fbbf24", "theme": "amber"},
    {"t0": 16, "t1": 17, "type": "photo_card", "chapter": "聯準會升息兩難", "badge": "高利率衝擊",
     "headline": "升息重傷房市與購屋族", "points": ["美國房市交易已冷卻至谷底", "房貸族與建商承受最大壓力"],
     "image": "trading.jpg", "photoCaption": "高利率難以約束科技大廠支出", "accent": "#fb7185", "theme": "crimson"},
    {"t0": 18, "t1": 19, "type": "takeaway_card", "chapter": "聯準會升息兩難", "badge": "華爾街真正焦慮",
     "headline": "聯準會陷入進退兩難",
     "points": ["本週升息一碼市場早已消化", "最怕會後聲明暗示明年繼續升息", "利率路徑鷹派直接壓縮科技股估值"],
     "accent": "#fbbf24", "theme": "amber"},

    # 020-034: Tesla x SpaceX Merger Collapse
    {"t0": 20, "t1": 21, "type": "chapter_title", "chapter": "Tesla × SpaceX 合併破局", "badge": "焦點頭條",
     "headline": "世紀合併談判宣告破局", "sub": "馬斯克打造兆元科技帝國計畫暫時喊卡",
     "image": "spacex.jpg", "accent": "#38bdf8", "theme": "navy"},
    {"t0": 22, "t1": 23, "type": "stat_pop", "chapter": "Tesla × SpaceX 合併破局", "statLabel": "特斯拉單日股價崩跌",
     "statValue": "-11.8%", "statSub": "兩家兆美元企業僅談兩個月即告吹",
     "headline": "估值與交易條件談不攏", "points": ["雙方發表簡短聲明終止合併談判", "SpaceX 股價同樣開高走低"],
     "accent": "#fb7185", "theme": "crimson"},
    {"t0": 24, "t1": 26, "type": "photo_card", "chapter": "Tesla × SpaceX 合併破局", "badge": "馬斯克原本構想",
     "headline": "整合電動車與太空帝國", "points": ["結合電動車、AI、機器人與星鏈", "原計畫在德州共建超大型晶片廠"],
     "image": "spacex.jpg", "photoCaption": "SpaceX 與 Tesla 跨界整併藍圖", "accent": "#38bdf8", "theme": "navy"},
    {"t0": 27, "t1": 29, "type": "vs_split", "chapter": "Tesla × SpaceX 合併破局", "headline": "馬斯克投票權落差成關鍵",
     "leftTitle": "SpaceX 掌控力", "leftColor": "#38bdf8", "leftPoints": ["掌握超過 80% 投票權", "具高度主導與決策權"],
     "rightTitle": "Tesla 股權結構", "rightColor": "#fb7185", "rightPoints": ["僅剩約 20% 投票權", "須由特別委員會把關"],
     "accent": "#38bdf8", "theme": "navy"},
    {"t0": 30, "t1": 32, "type": "takeaway_card", "chapter": "Tesla × SpaceX 合併破局", "badge": "股東立場分析",
     "headline": "特斯拉委員會踩下煞車",
     "points": ["機構看穿 SpaceX 推動合併意願更高", "併購估值過於複雜且資本風險偏高", "股東偏好先顧好電動車與機器人本業"],
     "accent": "#38bdf8", "theme": "navy"},
    {"t0": 33, "t1": 34, "type": "trend_chart", "chapter": "Tesla × SpaceX 合併破局", "chartTitle": "短線題材消退衝擊",
     "chartFooter": "德州晶片廠龐大資金缺口待解", "direction": "down",
     "headline": "失去合併題材支撐股價", "points": ["中國電動車市場競爭持續白熱化", "少了超級帝國想像空間引發賣壓"],
     "accent": "#fb7185", "theme": "crimson"},

    # 035-051: Nvidia Delay & Taiwan Shipment Audit
    {"t0": 35, "t1": 37, "type": "chapter_title", "chapter": "輝達審查台灣出貨", "badge": "半導體風暴",
     "headline": "輝達內控危機波及台灣", "sub": "延後第三季財報並重審台灣受管制產品出貨",
     "image": "chip.jpg", "accent": "#34d399", "theme": "teal"},
    {"t0": 38, "t1": 40, "type": "stat_pop", "chapter": "輝達審查台灣出貨", "statLabel": "輝達連兩日重挫",
     "statValue": "-6%", "statSub": "盤中一度跌逾 7%，台積電 ADR 跌逾 5%",
     "headline": "向證交會申報延後季報", "points": ["財務內控遭查出「重大缺失」", "華爾街視為高風險警訊加速減碼"],
     "accent": "#fb7185", "theme": "crimson"},
    {"t0": 41, "t1": 42, "type": "takeaway_card", "chapter": "輝達審查台灣出貨", "badge": "治理與合規風波",
     "headline": "高層內控文化遭點名",
     "points": ["申報文件直言高層未建立適當內控", "涉及黃仁勳先前坦承之婚外情風波", "外界質疑對象與海外情報網有關"],
     "accent": "#fb7185", "theme": "crimson"},
    {"t0": 43, "t1": 45, "type": "photo_card", "chapter": "輝達審查台灣出貨", "badge": "台灣供應鏈警戒",
     "headline": "清查台灣受管制出貨流向", "points": ["重新審查台灣受管制產品出口合規", "美國國會追查晶片經中間商繞道流向"],
     "image": "chip.jpg", "photoCaption": "AI 晶片與伺服器代工供應鏈承壓", "accent": "#34d399", "theme": "teal"},
    {"t0": 46, "t1": 47, "type": "takeaway_card", "chapter": "輝達審查台灣出貨", "badge": "後續關鍵時間點",
     "headline": "供應鏈全面核對出貨流向",
     "points": ["台積電與 AI 伺服器概念股同步受拖累", "黃仁勳本週四赴眾院情報委閉門作證", "短期內出口管制雜音難以完全消散"],
     "accent": "#34d399", "theme": "teal"},
    {"t0": 48, "t1": 51, "type": "vs_split", "chapter": "輝達審查台灣出貨", "headline": "副總統范斯白宮表態兩面解讀",
     "leftTitle": "對黃仁勳個人緩頰", "leftColor": "#34d399", "leftPoints": ["澄清司法部未調查個人", "呼籲不應未審先判"],
     "rightTitle": "對晶片管制立場強硬", "rightColor": "#fb7185", "rightPoints": ["強調國會須加強出口管制", "防止頂尖技術外流"],
     "accent": "#34d399", "theme": "teal"},

    # 052-064: AMD Clarification & Prediction Market
    {"t0": 52, "t1": 55, "type": "stat_pop", "chapter": "超微滅火與預測市場", "statLabel": "超微中港帳單占比",
     "statValue": "22%", "statSub": "財務長現身瑞銀論壇緊急澄清",
     "headline": "放空機構點名超微遭波及", "points": ["分析師追問中國與東南亞營收結構", "強調多為筆電、PC 與遊戲機晶片"],
     "accent": "#38bdf8", "theme": "slate"},
    {"t0": 56, "t1": 57, "type": "takeaway_card", "chapter": "超微滅火與預測市場", "badge": "產品結構差異",
     "headline": "消費晶片與管制 AI 晶片有別",
     "points": ["過去兩季銷陸 AI 晶片金額微乎其微", "消費級晶片不在美國出口管制清單", "分析師直言將超微類比輝達並不準確"],
     "accent": "#38bdf8", "theme": "slate"},
    {"t0": 58, "t1": 61, "type": "stat_pop", "chapter": "超微滅火與預測市場", "statLabel": "28 歲玩家逆勢獲利",
     "statValue": "92.7 萬美元", "statSub": "砸 13 萬美元押注黃仁勳回鍋成功",
     "headline": "預測市場豪賭執行長去留", "points": ["上月醜聞爆發時逆勢押注董事會留人", "同步放空其他熱門接班人選大獲全勝"],
     "accent": "#fbbf24", "theme": "amber"},
    {"t0": 62, "t1": 64, "type": "photo_card", "chapter": "超微滅火與預測市場", "badge": "加碼再戰",
     "headline": "續押黃仁勳坐穩大位至明年底", "points": ["再投入 6.4 萬美元看好不會下台", "認為市場高估董事會換人機率"],
     "image": "trading.jpg", "photoCaption": "預測市場成為華爾街另類風向球", "accent": "#fbbf24", "theme": "amber"},

    # 065-074: US Drone Delivery Expansion
    {"t0": 65, "t1": 67, "type": "chapter_title", "chapter": "全美無人機外送擴張", "badge": "科技商轉進展",
     "headline": "無人機外送邁入大規模商轉", "sub": "Google 旗下無人機公司攜手 DoorDash 搶攻全美",
     "image": "drone.jpg", "accent": "#38bdf8", "theme": "navy"},
    {"t0": 68, "t1": 71, "type": "stat_pop", "chapter": "全美無人機外送擴張", "statLabel": "明年進軍美國版圖",
     "statValue": "10 大都會區", "statSub": "涵蓋 50 個社區，新增 7 座大城",
     "headline": "科技與外送巨頭搶占天空", "points": ["新增休士頓、費城、鳳凰城與底特律", "亞馬遜、沃爾瑪與 Uber 全面參戰"],
     "accent": "#38bdf8", "theme": "navy"},
    {"t0": 72, "t1": 74, "type": "vs_split", "chapter": "全美無人機外送擴張", "headline": "美台住宅型態決定空投難度",
     "leftTitle": "美國郊區優勢", "leftColor": "#34d399", "leftPoints": ["獨棟透天與寬敞後院", "適合無人機精準垂降"],
     "rightTitle": "台灣都會挑戰", "rightColor": "#fbbf24", "rightPoints": ["高樓公寓密集且有鐵窗", "缺乏安全空投降落空間"],
     "accent": "#38bdf8", "theme": "navy"},

    # 075-089: Strait of Hormuz USV Crisis
    {"t0": 75, "t1": 77, "type": "chapter_title", "chapter": "荷姆茲海峽無人艇危機", "badge": "第二段・國際大事",
     "headline": "荷姆茲海峽友軍誤擊與反轉", "sub": "美軍先進無人救生艇疑遭伊朗俘獲",
     "image": "ocean.jpg", "accent": "#fb7185", "theme": "crimson"},
    {"t0": 78, "t1": 80, "type": "photo_card", "chapter": "荷姆茲海峽無人艇危機", "badge": "中東交戰海域",
     "headline": "美軍誤擊自家 F-16 戰機", "points": ["攔截伊朗飛彈無人機時誤判目標", "飛官緊急彈射落海，所幸平安獲救"],
     "image": "ocean.jpg", "photoCaption": "荷姆茲海峽高強度防空攔截任務", "accent": "#fb7185", "theme": "crimson"},
    {"t0": 81, "t1": 83, "type": "takeaway_card", "chapter": "荷姆茲海峽無人艇危機", "badge": "無人艦隊立功",
     "headline": "海盜船自主無人艇完成救援",
     "points": ["靠遠端與自主導航衝進交戰海域救人", "今年 6 月曾成功救出阿帕契機組員", "展現美軍無人海上搜救最新戰力"],
     "accent": "#38bdf8", "theme": "navy"},
    {"t0": 84, "t1": 87, "type": "photo_card", "chapter": "荷姆茲海峽無人艇危機", "badge": "劇情急轉直下",
     "headline": "伊朗宣稱俘獲美軍無人艇", "points": ["伊朗官媒公開照片宣稱整艘截獲", "感測器與自主導航恐遭逆向工程"],
     "image": "ocean.jpg", "photoCaption": "美軍機密自主導航技術面臨外洩風險", "accent": "#fb7185", "theme": "crimson"},
    {"t0": 88, "t1": 89, "type": "takeaway_card", "chapter": "荷姆茲海峽無人艇危機", "badge": "現代戰爭警示",
     "headline": "高強度無人混戰暴露盲點",
     "points": ["雷達目標密集，反應時間僅剩數秒", "精銳部隊仍難完全避免誤擊友軍", "無人載具落入敵手恐反助對手升級"],
     "accent": "#fb7185", "theme": "crimson"},

    # 090-099: Germany AfD & Immigrant Strike
    {"t0": 90, "t1": 92, "type": "chapter_title", "chapter": "德國極右翼首度執政", "badge": "歐洲政局震撼",
     "headline": "德國極右翼首奪邦執政權", "sub": "薩克森安哈特邦將選出史上首位極右翼邦總理",
     "image": "berlin.jpg", "accent": "#f59e0b", "theme": "amber"},
    {"t0": 93, "t1": 96, "type": "photo_card", "chapter": "德國極右翼首度執政", "badge": "無聲抗議行動",
     "headline": "移民店家集體罷市一天", "points": ["餐廳、診所與商店同步拉下鐵門", "反問「沒有我們，城市怎麼辦？」"],
     "image": "berlin.jpg", "photoCaption": "德國東部城市面臨劇烈社會撕裂", "accent": "#f59e0b", "theme": "amber"},
    {"t0": 97, "t1": 99, "type": "vs_split", "chapter": "德國極右翼首度執政", "headline": "歐洲政治與經濟的深層矛盾",
     "leftTitle": "選民政治焦慮", "leftColor": "#fb7185", "leftPoints": ["不滿經濟長期停滯", "支持強硬反移民口號"],
     "rightTitle": "現實缺工危機", "rightColor": "#38bdf8", "rightPoints": ["高齡少子化極度缺工", "醫院餐廳高度依賴移民"],
     "accent": "#f59e0b", "theme": "amber"},

    # 100-109: Audi $4B US Plant & 12,500 Layoffs
    {"t0": 100, "t1": 103, "type": "stat_pop", "chapter": "奧迪赴美設廠與裁員", "statLabel": "奧迪德國本土恐裁員",
     "statValue": "12,500 人", "statSub": "同日拍板砸 40 億美元赴美蓋新廠",
     "headline": "德國汽車工業雙重震撼", "points": ["美國新廠預計明年動工、2030 量產", "德國工會與地方政府強烈反彈"],
     "accent": "#fb7185", "theme": "crimson"},
    {"t0": 104, "t1": 106, "type": "photo_card", "chapter": "奧迪赴美設廠與裁員", "badge": "勞資衝突升溫",
     "headline": "執行長站台造勢惹怒員工", "points": ["曾登川普造勢舞台宣布赴美建廠", "福斯總部所在邦首長公開痛批"],
     "image": "berlin.jpg", "photoCaption": "德國製造面臨產業外移陣痛", "accent": "#f59e0b", "theme": "amber"},
    {"t0": 107, "t1": 109, "type": "takeaway_card", "chapter": "奧迪赴美設廠與裁員", "badge": "車廠生存夾殺",
     "headline": "美中夾擊下的無奈選擇",
     "points": ["面臨中國電動車與美國關稅雙重夾擊", "赴美製造才能保住北美市場利潤", "本週四交由福斯集團監事會最終拍板"],
     "accent": "#f59e0b", "theme": "amber"},

    # 110-125: White House $300M TikTok Settlement Arch
    {"t0": 110, "t1": 114, "type": "stat_pop", "chapter": "華府凱旋門爭議", "statLabel": "挪用 TikTok 和解金",
     "statValue": "3 億美元", "statSub": "白宮證實用於改造華府並蓋紀念拱門",
     "headline": "美版凱旋門計畫震撼華府", "points": ["外媒踢爆靈感取自法國巴黎凱旋門", "川普展現鮮明房地產開發商思維"],
     "accent": "#a78bfa", "theme": "plum"},
    {"t0": 115, "t1": 118, "type": "photo_card", "chapter": "華府凱旋門爭議", "badge": "憲政預算風暴",
     "headline": "國會質疑繞過預算審查權", "points": ["聯邦預算支出權依憲法歸屬國會", "國家公園突獲 3.45 億美元神秘資金"],
     "image": "capitol.jpg", "photoCaption": "美國國會追查企業和解金流向", "accent": "#a78bfa", "theme": "plum"},
    {"t0": 119, "t1": 122, "type": "vs_split", "chapter": "華府凱旋門爭議", "headline": "白宮強硬護航 vs 法界擔憂",
     "leftTitle": "白宮與范斯立場", "leftColor": "#38bdf8", "leftPoints": ["稱司法部已審核合法", "強調翻新首都省公帑"],
     "rightTitle": "國會與法界質疑", "rightColor": "#fb7185", "rightPoints": ["憂心行政部門自設小金庫", "衝擊美國三權分立底線"],
     "accent": "#a78bfa", "theme": "plum"},
    {"t0": 123, "t1": 125, "type": "takeaway_card", "chapter": "華府凱旋門爭議", "badge": "制度先例風險",
     "headline": "爭議焦點超越建築美學",
     "points": ["若開先例未來政府恐任意動用和解金", "國會勢必針對金流展開嚴格聽證追查", "拱門尚未動工已先引爆華府政治攻防"],
     "accent": "#a78bfa", "theme": "plum"},

    # 126-134: Japan $2.4B IPO Hacked (No 2FA)
    {"t0": 126, "t1": 129, "type": "chapter_title", "chapter": "日本最大上市案遭駭", "badge": "第三段・東亞與商業",
     "headline": "日本 24 億美元 IPO 臨時喊卡", "sub": "今年最大掛牌案前夕因資安事件緊急取消",
     "image": "shinjuku.jpg", "accent": "#fb7185", "theme": "crimson"},
    {"t0": 130, "t1": 134, "type": "stat_pop", "chapter": "日本最大上市案遭駭", "statLabel": "上市案原估公司市值",
     "statValue": "24 億美元", "statSub": "原定 12/15 掛牌，募資最高 7.5 億",
     "headline": "竟敗給「沒開兩步驟驗證」", "points": ["子公司雲端帳號遭盜、上千機密外洩", "全球企業資安最痛的活教材"],
     "accent": "#fb7185", "theme": "crimson"},

    # 135-145: LINE Japan AI Agent vs Meta
    {"t0": 135, "t1": 139, "type": "photo_card", "chapter": "LINE 推出 AI 代理人", "badge": "日本科技新戰場",
     "headline": "LINE 正式上線 AI 代理人", "points": ["不只聊天，能直接代辦多步驟任務", "支援規劃旅遊、找食譜與比價購物"],
     "image": "office.jpg", "photoCaption": "日本近億月活市場引爆 AI 代理人之戰", "accent": "#34d399", "theme": "teal"},
    {"t0": 140, "t1": 142, "type": "vs_split", "chapter": "LINE 推出 AI 代理人", "headline": "日本國民入口正面對決",
     "leftTitle": "LINE 日本主場守城", "leftColor": "#34d399", "leftPoints": ["近 1 億月活深入日常", "主打萬能且保有人味"],
     "rightTitle": "Meta 搶攻海外首站", "rightColor": "#38bdf8", "rightPoints": ["海外首發直接鎖定日本", "串接拍賣、訂房與理財"],
     "accent": "#34d399", "theme": "teal"},
    {"t0": 143, "t1": 145, "type": "takeaway_card", "chapter": "LINE 推出 AI 代理人", "badge": "台灣用戶許願清單",
     "headline": "AI 進駐通訊軟體的真實期待",
     "points": ["先解決檔案過期無法下載的痛點", "一鍵彙整群組洗版數百則工作訊息", "能省下整理時間才真正願意付費訂閱"],
     "accent": "#34d399", "theme": "teal"},

    # 146-152: MH370 Search Resumes
    {"t0": 146, "t1": 149, "type": "stat_pop", "chapter": "馬航 MH370 重啟搜尋", "statLabel": "失蹤 12 年再啟深海搜索",
     "statValue": "60 天", "statSub": "鎖定南印度洋專家研判高機率海域",
     "headline": "海洋探索公司重派深海探測船", "points": ["2014 年載 239 人失蹤成航空最大謎團", "馬來西亞交通部證實週日已啟動搜尋"],
     "accent": "#38bdf8", "theme": "navy"},
    {"t0": 150, "t1": 152, "type": "takeaway_card", "chapter": "馬航 MH370 重啟搜尋", "badge": "零風險合約條件",
     "headline": "找不到不收費・找到付 7 千萬美元",
     "points": ["合約效期一路延續至明年 6 月底", "近年深海機器人與聲納精度大幅提升", "盼給 239 個失蹤家庭遲來的交代"],
     "accent": "#38bdf8", "theme": "navy"},

    # 153-161: Australia Under-16 Social Media Ban Anniversary
    {"t0": 153, "t1": 156, "type": "stat_pop", "chapter": "澳洲社群禁令週年", "statLabel": "Meta 一年封鎖疑似未滿 16 歲帳號",
     "statValue": "150 萬+", "statSub": "12 月 10 日將迎來禁令上路滿一週年",
     "headline": "全球緊盯澳洲禁令成績單", "points": ["英美歐各國都在觀望是否跟進立法", "違規科技平台最高面臨近 1 億澳幣罰款"],
     "accent": "#a78bfa", "theme": "plum"},
    {"t0": 157, "t1": 159, "type": "stat_pop", "chapter": "澳洲社群禁令週年", "statLabel": "14–15 歲照常滑手機比例",
     "statValue": "91%", "statSub": "美國兒科醫學期刊追蹤 8 個月實測",
     "headline": "上有政策、青少年下有對策", "points": ["改大生日、使用翻牆軟體輕鬆繞過", "轉戰監管較寬鬆的海外熱門論壇"],
     "accent": "#fb7185", "theme": "crimson"},
    {"t0": 160, "t1": 161, "type": "takeaway_card", "chapter": "澳洲社群禁令週年", "badge": "監管與實務拉鋸",
     "headline": "貓捉老鼠攻防戰仍將持續",
     "points": ["澳洲通訊部長批評平台執法仍不夠力", "近一成青少年回饋少滑手機更專心平靜", "如何兼顧年齡驗證與實效仍是全球難題"],
     "accent": "#a78bfa", "theme": "plum"},

    # 162-177: Department Store Skincare Hard-Sell Expose + Closing
    {"t0": 162, "t1": 165, "type": "photo_card", "chapter": "百貨專櫃推銷術揭密", "badge": "消費警訊揭密",
     "headline": "前員工踢爆高壓推銷劇本", "points": ["美媒訪問前員工揭露連鎖保養品套路", "走廊免費塞試用包拉進店內疲勞轟炸"],
     "image": "sake.jpg", "photoCaption": "商場免費體驗背後的高壓成交話術", "accent": "#fbbf24", "theme": "amber"},
    {"t0": 166, "t1": 171, "type": "stat_pop", "chapter": "百貨專櫃推銷術揭密", "statLabel": "84 歲長輩遭連刷金額",
     "statValue": "4.4 萬美元", "statSub": "折合約台幣 140 萬元，引發聯邦介入調查",
     "headline": "刷爆卡竟開公司車載回家拿卡", "points": ["初期失智老奶奶首刷 2.2 萬美元刷爆", "店員開車陪返家取運通卡再刷 2.2 萬"],
     "accent": "#fb7185", "theme": "crimson"},
    {"t0": 172, "t1": 175, "type": "takeaway_card", "chapter": "百貨專櫃推銷術揭密", "badge": "逛街自保絕招",
     "headline": "面對熱情推銷的「微笑快走術」",
     "points": ["眼睛不對視、雙手插口袋不接試用包", "絕不因臉皮薄停下超過三秒鐘", "提醒家中長輩遇免費體驗先致電家人"],
     "accent": "#34d399", "theme": "teal"},
    {"t0": 176, "t1": 177, "type": "chapter_title", "chapter": "週二收尾", "badge": "感謝收聽",
     "headline": "早安咖啡聊世界", "sub": "祝您今天開車順暢、工作順利，我們明天見！",
     "image": "brand_coffee.jpg", "accent": "#38bdf8", "theme": "navy"},
]


def lint_beats(beats):
    errors = []
    for i, b in enumerate(beats):
        if b["type"] == "quote_card":
            errors.append(f"Beat {i}: quote_card is forbidden")
        for k in ["headline", "sub", "statLabel", "statValue", "statSub", "badge", "leftTitle", "rightTitle", "chartTitle", "chartFooter"]:
            val = b.get(k, "") or ""
            if "…" in val or "..." in val:
                errors.append(f"Beat {i} {k} has ellipsis: {val}")
            if "本段金句" in val:
                errors.append(f"Beat {i} {k} has 本段金句: {val}")
        hl = b.get("headline", "")
        for list_k in ["points", "leftPoints", "rightPoints"]:
            for pt in b.get(list_k, []):
                if "…" in pt or "..." in pt:
                    errors.append(f"Beat {i} {list_k} has ellipsis: {pt}")
                if hl and pt.strip() == hl.strip():
                    errors.append(f"Beat {i} duplicate headline in {list_k}: {pt}")
    if errors:
        raise ValueError("LINT FAILED:\n" + "\n".join(errors))


def main():
    lint_beats(EDITORIAL_BEATS)

    v2 = json.loads(V2_SB_PATH.read_text(encoding="utf-8"))
    captions = v2["captions"]
    total_dur = float(v2.get("durationSec") or v2.get("duration") or captions[-1]["end"])
    audio_file = v2["audioFile"]

    # Map each turn index (0..177) to exact start/end timestamps using script turns matched against captions
    script = json.loads(SCRIPT_PATH.read_text(encoding="utf-8"))
    turns = [t for seg in script["segments"] for t in seg["dialogue"]]
    assert len(turns) == 178, f"Expected 178 turns, got {len(turns)}"

    # Build turn_times by matching cumulative character lengths against captions
    # Even cleaner: each caption belongs sequentially to turns; match caption text substrings!
    turn_starts = [0.0] * len(turns)
    turn_ends = [0.0] * len(turns)
    cap_i = 0
    for ti, t in enumerate(turns):
        t_clean = t["text"].replace(" ", "")
        start_t = captions[min(cap_i, len(captions) - 1)]["start"]
        acc = ""
        end_t = start_t
        while cap_i < len(captions):
            c = captions[cap_i]
            c_clean = c["text"].replace(" ", "")
            # If adding this caption stays within this turn's text (or acc is empty)
            if not acc or (len(acc) + len(c_clean) <= len(t_clean) + 4 and c_clean[:4] in t_clean):
                acc += c_clean
                end_t = c["end"]
                cap_i += 1
                if len(acc) >= len(t_clean) - 2:
                    break
            else:
                break
        turn_starts[ti] = start_t
        turn_ends[ti] = max(end_t, start_t + 0.5)

    # Convert EDITORIAL_BEATS to timed storyboard beats
    final_beats = []
    for idx, eb in enumerate(EDITORIAL_BEATS):
        st = 0.0 if idx == 0 else turn_starts[eb["t0"]]
        en = total_dur + 0.5 if idx == len(EDITORIAL_BEATS) - 1 else turn_starts[EDITORIAL_BEATS[idx + 1]["t0"]]
        b = {k: v for k, v in eb.items() if k not in ("t0", "t1")}
        b["start"] = round(st, 2)
        b["end"] = round(max(en, st + 2.0), 2)
        final_beats.append(b)

    total_frames = int(math.ceil(total_dur * FPS))
    sb_v3 = {
        "brandName": "早安咖啡聊世界",
        "dateLabel": "2026.12.08 (二)",
        "audioFile": audio_file,
        "durationSec": round(total_dur, 2),
        "fps": FPS,
        "totalFrames": total_frames,
        "beats": final_beats,
        "captions": captions,
    }
    (SRC_DIR / "storyboard_v3.json").write_text(
        json.dumps(sb_v3, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    root_jsx = f"""import React from 'react';
import {{ Composition }} from 'remotion';
import {{ EpisodeVideoV3 }} from './EpisodeVideoV3';

export const RemotionRoot = () => {{
  return (
    <Composition
      id="EpisodeV3"
      component={{EpisodeVideoV3}}
      durationInFrames={{{total_frames}}}
      fps={{{FPS}}}
      width={{1920}}
      height={{1080}}
    />
  );
}};
"""
    (SRC_DIR / "Root.jsx").write_text(root_jsx, encoding="utf-8")

    avg = total_dur / len(final_beats)
    print(f"EDITORIAL_V3_READY: {len(final_beats)} clean beats (avg {avg:.1f}s/beat), 0 ellipsis, 0 本段金句, {total_frames} frames @ {FPS}fps")


if __name__ == "__main__":
    main()
