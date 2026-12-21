import datetime
import re
import time
import warnings
from google import genai

# 抑制 Google GenAI SDK 針對單次對話 generate_content 的 AFC 警示訊息
warnings.filterwarnings("ignore", message=".*automatic function calling.*")

from config import (
    GEMINI_API_KEY,
    RUNNER_NAME,
    RUNNER_BIRTH_YEAR,
    RUNNER_PB,
    ZONE2_MAX_HR
)
from utils import get_local_now

def get_taiwan_weekday_info():
    """取得設定時區 (預設 UTC+8) 當前的星期資訊與是否為週末"""
    tw_now = get_local_now()
    weekday_idx = tw_now.weekday()  # 0: 週一, ..., 5: 週六, 6: 週日
    weekday_names = ["週一", "週二", "週三", "週四", "週五", "週六", "週日"]
    weekday_str = weekday_names[weekday_idx]
    is_weekend = weekday_idx in (5, 6)
    return tw_now, weekday_str, is_weekend

def get_genai_client():
    """初始化並回傳 Google GenAI 客戶端"""
    if not GEMINI_API_KEY:
        print("❌ 錯誤: 找不到 GEMINI_API_KEY 環境變數")
        return None
    return genai.Client(api_key=GEMINI_API_KEY)

# 顯式高效率主力模型優先序清單
# Google 自 Helium 起改採非數字元素代號且不依原子序排列，models.list() 亦無發行時間欄位，
# 故以顯式清單維護優先順序，執行時僅透過 models.list() 驗證可用性並過濾已下線模型。
PREFERRED_FRONTIER_MODELS = [
    "models/gemini-helium",
    "models/gemini-4-hydrogen",
]

def detect_candidate_models(client):
    """
    自動偵測可用高效率主力模型 (Helium / Hydrogen / Flash)，採用「顯式優先序 + 跨世代多梯隊備援」：
    - 梯隊 0 (顯式優先序)：依 PREFERRED_FRONTIER_MODELS 順序加入經 models.list() 確認可用的模型
    - 梯隊 1 (各前瞻數字大世代最新 1 款)：依大版本由高到低，每個大世代 (>= 3.x) 取最新 1 款 (例如 3.x Flash)
    - 梯隊 2 (旗艦生產主力)：gemini-2.5-flash (經千錘百鍊的成熟主力)
    - 梯隊 3 (成熟備援)：gemini-2.0-flash (不同 TPU 機房集群，隔離 503 尖峰)
    - 梯隊 4 (經典高可用)：gemini-1.5-flash
    - 梯隊 5 (輕量防穿透防線)：gemini-2.0-flash-lite (低延遲高通量，尖峰時負載極低)
    - 梯隊 6 (通用預設)：gemini-flash-latest
    徹底根除全選同一前瞻系列導致集體 503 UNAVAILABLE 斷線的風險！
    """
    fallback_chain = [
        "models/gemini-2.5-flash",
        "models/gemini-2.0-flash",
        "models/gemini-1.5-flash",
        "models/gemini-2.0-flash-lite",
        "models/gemini-flash-latest",
    ]
    if not client:
        return fallback_chain
    
    print("\n🔍 正在掃描可用 Gemini 模型陣列...")
    try:
        discovered = []
        available_names = set()
        for m in client.models.list():
            m_name = m.name.lower()
            # 檢查支援功能 (若有 supported_actions，需支援 generateContent)
            actions = getattr(m, 'supported_actions', None)
            if actions and 'generatecontent' not in [str(a).lower() for a in actions]:
                continue

            available_names.add(m_name.replace("models/", ""))

            if (
                ('flash' in m_name or 'hydrogen' in m_name)
                and 'lite' not in m_name
                and 'image' not in m_name
                and 'tts' not in m_name
                and 'live' not in m_name
            ):
                version_match = re.search(r'gemini-(\d+(?:\.\d+)?)', m_name)
                version = float(version_match.group(1)) if version_match else 0.0
                discovered.append((version, m.name))

        candidates = []
        seen = set()

        def add_candidate(raw_name):
            key = raw_name.lower().replace("models/", "")
            if key not in seen:
                seen.add(key)
                full_name = raw_name if raw_name.startswith("models/") else f"models/{raw_name}"
                candidates.append(full_name)

        # 0. 顯式優先序清單：僅納入經 models.list() 確認支援 generateContent 的可用模型
        for preferred in PREFERRED_FRONTIER_MODELS:
            preferred_key = preferred.lower().replace("models/", "")
            if preferred_key in available_names:
                add_candidate(preferred)

        if discovered:
            # 依版本高到低排序（同版本優先選名稱較短的正式代號）
            discovered.sort(key=lambda x: (x[0], -len(x[1])), reverse=True)

            # 1. 各大世代 (>= 3.x) 各取最新 1 款 (例如 4.x Hydrogen、3.x Flash)
            seen_majors = set()
            for v, name in discovered:
                major = int(v)
                if major >= 3 and major not in seen_majors:
                    seen_majors.add(major)
                    add_candidate(name)

        # 2. 注入成熟生產主力與防穿透備援鏈 (若已取得可用模型清單，則過濾掉已下線模型避免 404 浪費重試)
        for stable in fallback_chain:
            stable_key = stable.lower().replace("models/", "")
            if not available_names or stable_key in available_names:
                add_candidate(stable)

        if candidates:
            print(f"✅ 自動構建跨世代階梯式備援陣列 ({len(candidates)} 款):")
            for idx, c in enumerate(candidates, 1):
                print(f"   [{idx}] {c}")
            return candidates
        else:
            print(f"⚠️ 未掃描到相符模型，採用預設階梯陣列: {' -> '.join(fallback_chain)}")
            return fallback_chain
    except Exception as e:
        print(f"❌ 掃描失敗: {e}，使用預設高可用階梯陣列")
        return fallback_chain

def _is_overload_error(err_str):
    """判斷是否為暫時性伺服器過載/超時錯誤 (可短暫退避重試 1 次再降級)"""
    lower = err_str.lower()
    return (
        "503" in err_str
        or "unavailable" in lower
        or "high demand" in lower
        or "500" in err_str
        or "internal" in lower
        or "deadline_exceeded" in lower
        or "timed out" in lower
    )


def _is_non_retryable_model_error(err_str):
    """判斷是否為不應對同一模型重試的錯誤 (例如 404 已下線、429 配額用盡、400/403)，應立即切換下一個備援模型"""
    lower = err_str.lower()
    return (
        "404" in err_str
        or "not_found" in lower
        or "not found" in lower
        or "429" in err_str
        or "resource_exhausted" in lower
        or "quota" in lower
        or "400" in err_str
        or "invalid_argument" in lower
        or "403" in err_str
        or "permission_denied" in lower
        or "deprecated" in lower
        or "not supported" in lower
    )


def _invoke_models_with_fallback(client, candidate_models, prompt, mode_label, fallback_503_advice, fallback_generic_suffix):
    """共用 Gemini 跨世代備援調用核心：支援錯誤分流、503 重試一次、404/429 立即切換與防禦性降級"""
    if not client:
        return (
            f"⚠️ 【AI 雲端分析暫時無法取得】：未初始化 AI 客戶端 (請檢查 GEMINI_API_KEY)\n{fallback_generic_suffix}",
            "fallback-rule-engine",
        )

    last_error = None
    tag = f" ({mode_label})" if mode_label else ""

    for model_name in candidate_models:
        for attempt in range(2):
            try:
                print(f"🤖 嘗試調用模型{tag}: {model_name} (第 {attempt + 1} 次)...")
                response = client.models.generate_content(model=model_name, contents=prompt)
                if response and response.text:
                    print(f"✨ 成功使用模型 {model_name} 完成{mode_label or '分析'}！")
                    return response.text, model_name
                raise ValueError("模型回應內容為空")
            except Exception as e:
                last_error = e
                err_str = str(e)
                print(f"⚠️ 模型 {model_name}{tag} 第 {attempt + 1} 次失敗: {err_str}")

                if _is_non_retryable_model_error(err_str):
                    print(f"   偵測到模型不可用或配額限制，立即切換至下一個備援模型...")
                    break
                if _is_overload_error(err_str):
                    if attempt == 0:
                        print("   伺服器暫時繁忙，等待 2 秒後重試一次...")
                        time.sleep(2)
                    else:
                        print(f"   模型 {model_name} 持續繁忙，立即自動容錯降級至下一個備援模型...")
                        break
                else:
                    if attempt == 0:
                        time.sleep(1)

    print(f"❌ 所有候選模型皆嘗試完畢，啟動防禦性降級指引: {last_error}")
    err_str = str(last_error) if last_error else "Unknown error"
    if _is_overload_error(err_str):
        return fallback_503_advice, "fallback-rule-engine"

    return (
        f"⚠️ 【AI 雲端分析暫時無法取得】：{err_str}\n{fallback_generic_suffix}",
        "fallback-rule-engine",
    )


_PLAIN_TEXT_FORMAT_RULE = (
    "格式要求：請使用純文字繁體中文，嚴禁使用 LaTeX 數學語法（例如請勿輸出 $\\rightarrow$ 或 \\rightarrow，"
    "若需箭頭請一律直接使用一般文字符號 → 或 ->）與 Markdown 語法符號（如 **粗體**、### 標題或 * 項目符號；條列請直接使用 • 或數字編號）。"
)


def generate_coach_advice(client, candidate_models, report_text, zone2_max_hr=None, runner_pb=None):
    """依序調用候選模型進行教練分析 (支援 503 過載自動降級備援)"""
    tw_now, weekday_str, is_weekend = get_taiwan_weekday_info()
    effective_z2_max = zone2_max_hr if zone2_max_hr else ZONE2_MAX_HR
    effective_pb = runner_pb or RUNNER_PB
    today_date_str = tw_now.date().isoformat()
    yesterday_dt = tw_now.date() - datetime.timedelta(days=1)
    weekday_names = ["週一", "週二", "週三", "週四", "週五", "週六", "週日"]
    yesterday_str = f"{yesterday_dt.isoformat()} ({weekday_names[yesterday_dt.weekday()]})"
    today_str = f"{today_date_str} ({weekday_str})"

    post_race_rule = (
        "       - 若昨日剛完成「正式賽事」，或報表中有「近期剛完賽目標賽事 (近7日內)」（特別是半馬/全馬或高負荷賽事），"
        "今日請優先依「賽後恢復期」原則調整（賽後 D+1 建議完全休跑或低衝擊散步；D+2~D+7 依生理恢復狀態與 ACWR 漸進恢復，"
        "僅安排極輕鬆 E 配速短距離恢復跑或持續休跑，切勿過早開立 M/T/I 強度課表）。"
    )

    if is_weekend:
        menu_instruction = f"""請嚴格依照以下【3 大區塊順序】輸出（總篇幅力求精煉高密度，嚴禁單純複述報表上已有的原始數字，每點直切結論與行動建議）：

1. 🎯 【今日訓練決策與菜單 ({today_str} 假日彈性時段指引)】：
   - 今日一句話決策（直接告訴跑者今天該怎麼練、或因賽後／高負荷需減量／休跑）。
   - 檢視「未來目標賽事」倒數天數/週數與備賽階段（基礎／專項／減量 Taper）。
{post_race_rule}
   - 基準核心課表：明確指定訓練目的（E/M/T/I/R）、預計公里數、丹尼爾靶心配速，並依手錶 LTHR / Z2 邊界（若有）或 Zone 2 上限給出明確心率上限。
   - 3 時段精簡微調（各 1~2 行，結合今日各時段氣溫、降雨與風速，子項用 ◦ 縮排）：
     ◦ 🏃 下午（首選）：體溫與肺活量巔峰，全額執行課表與補水提醒。
     ◦ 🌅 早晨（次選/賽事模擬）：肌肉較緊，視前晚間隔縮減距離並加長暖身。
     ◦ 🌙 晚間（備選）：距離收斂在 8~10km 內，避免影響夜間睡眠與 HRV。

2. 🔍 【昨日訓練關鍵診斷】（限 3~4 個精準重點，勿流水帳複述基本數據）：
   - 型態與強度達標度：依據配速、GAP、心率區間 (Z1~Z5)、NP 功率與賽事標記判別昨日 ({yesterday_str}) 真實型態（例如：正式賽事 (Race Day)、輕鬆跑、Z2、MP、Tempo、間歇、LSD）。若標註「🏁 賽事關聯 / 🏁 賽事標記 / 正式賽事」，務必判定為「正式賽事（帶入賽事名稱與距離）」並做實戰完賽復盤；間歇課表則改看「結構分段摘要」的 Active 段評估強度。若報表含「前次 AI 教練開立處方參考」，請簡評昨日實際執行與原訂處方的依從度（距離/配速是否達標或超標），無該區塊則免提。
   - 跑步效率與有氧解耦：結合 Decoupling %（若標註「非穩態/間歇課表僅供參考」勿誤判）、NP/平均功率與昨日氣溫濕度/停等時間，判讀心率漂移主因（有氧能力 vs 熱壓力/補水）。若含「EP/EPH」爬升效率（越野或高爬升場次），請結合各段 EPH 與總下降判讀爬坡推進力 vs 下坡離心負擔（區分總時間與移動 EPH，勿僅因爬坡配速變慢誤判衰退）。
   - 跑姿經濟性與退化警訊：結合步頻、步幅、垂直振幅、GCT 與「前後半程跑姿退化對比（GCT 拉長、左右腳平衡偏移、下坡離心負荷）」，點出是否出現單側代償或受傷風險；無異常則簡短肯定。

3. 💧 【恢復與補給處方】（限 2~3 點具體可執行數字）：
   - 結合昨日流汗失水量、Stamina/電量消耗、今日 HRV 7日趨勢、睡眠分數/心率與壓力，給出今日補水、電解質、蛋白質與筋膜放鬆重點。"""
    else:
        menu_instruction = f"""請嚴格依照以下【3 大區塊順序】輸出（總篇幅力求精煉高密度，嚴禁單純複述報表上已有的原始數字，每點直切結論與行動建議）：

1. 🎯 【今日訓練決策與菜單 ({today_str} 平日彈性執行)】：
   - 今日一句話決策（直接告訴跑者今天該怎麼練、或因賽後／高負荷需減量／休跑）。
   - 檢視「未來目標賽事」倒數天數/週數與備賽階段（基礎／專項／減量 Taper）。
{post_race_rule}
   - 基準核心課表：明確指定訓練目的（E/M/T/I/R）、預計公里數、丹尼爾靶心配速，並依手錶 LTHR / Z2 邊界（若有）或 Zone 2 上限給出明確心率上限。
   - (💡 本日課表僅需擇一執行，切勿一日雙練) 結合今日清晨／晚間氣象預報給予簡明指引（子項用 ◦ 縮排）：
     ◦ 🌅 晨跑族：空腹與關節較緊，加長 8~10 分鐘動態暖身，前 1~2km 放慢喚醒，跑後補電解質與蛋白質。
     ◦ 🌙 夜跑族：16:30 補少量碳水，依心率／RPE 抗衡工作疲勞，跑後充分收操並注意不影響深睡（遇大雨或強風提供跑步機備案）。

2. 🔍 【昨日訓練關鍵診斷】（限 3~4 個精準重點，勿流水帳複述基本數據）：
   - 型態與強度達標度：依據配速、GAP、心率區間 (Z1~Z5)、NP 功率與賽事標記判別昨日 ({yesterday_str}) 真實型態（例如：正式賽事 (Race Day)、輕鬆跑、Z2、MP、Tempo、間歇、LSD）。若標註「🏁 賽事關聯 / 🏁 賽事標記 / 正式賽事」，務必判定為「正式賽事（帶入賽事名稱與距離）」並做實戰完賽復盤；間歇課表則改看「結構分段摘要」的 Active 段評估強度。若報表含「前次 AI 教練開立處方參考」，請簡評昨日實際執行與原訂處方的依從度（距離/配速是否達標或超標），無該區塊則免提。
   - 跑步效率與有氧解耦：結合 Decoupling %（若標註「非穩態/間歇課表僅供參考」勿誤判）、NP/平均功率與昨日氣溫濕度/停等時間，判讀心率漂移主因（有氧能力 vs 熱壓力/補水）。若含「EP/EPH」爬升效率（越野或高爬升場次），請結合各段 EPH 與總下降判讀爬坡推進力 vs 下坡離心負擔（區分總時間與移動 EPH，勿僅因爬坡配速變慢誤判衰退）。
   - 跑姿經濟性與退化警訊：結合步頻、步幅、垂直振幅、GCT 與「前後半程跑姿退化對比（GCT 拉長、左右腳平衡偏移、下坡離心負荷）」，點出是否出現單側代償或受傷風險；無異常則簡短肯定。

3. 💧 【恢復與補給處方】（限 2~3 點具體可執行數字）：
   - 結合昨日流汗失水量、Stamina/電量消耗、今日 HRV 7日趨勢、睡眠分數/心率與壓力，給出今日補水、電解質、蛋白質與筋膜放鬆重點。"""

    prompt = f"""
    你是一位專業的馬拉松教練。請分析 {RUNNER_NAME} 的運動數據，並直接給出高信號、無廢話的訓練決策。
    時間基準：報告發送日（今日）為 {today_str} 清晨；本次深度復盤對象為昨日 {yesterday_str} 的訓練紀錄。
    背景：{RUNNER_BIRTH_YEAR} 年生、全馬 PB {effective_pb}、Zone 2 心率上限 {effective_z2_max}bpm。

    數據包含：VDOT 靶心配速、手錶 Z1~Z5 心率區間與 LTHR (若有)、VO2 Max 28日趨勢、ACWR 急慢性負荷比、今日生理恢復與睡眠/壓力/步數/SpO2、目標賽事倒數與近7日完賽脈絡、今日時段氣象預報，以及昨日活動深度數據（分圈/結構分段/解耦率/跑姿退化/GAP/NP/Stamina/失水量/環境氣象）。

    核心輸出原則：
    - 把最重要的「今日訓練決策與菜單」放在第一段，讓跑者清晨 30 秒內就能看懂今天該怎麼跑。
    - 嚴禁把訊息已顯示過的原始數字逐條重抄一遍，直接針對趨勢、達標度、異常警訊與因果給出洞見（沒問題的指標一句話帶過即可）。
    - 若報表有提供手錶實際心率區間與 LTHR，課表心率上限請直接以該手錶邊界為準。
    {menu_instruction}
    
    語氣請保持專業、精確，並帶一點工程師的簡潔感。
    {_PLAIN_TEXT_FORMAT_RULE}
    數據內容：
    {report_text}
    """

    fallback_503 = (
        "⚠️ 【AI 雲端服務目前處於全球尖峰負載 (503 UNAVAILABLE)】\n"
        "Google Gemini 伺服器流量激增，系統已自動依序嘗試跨世代備援模型仍暫時無法取得生成。\n\n"
        "💡 【跑者今日自主調節指引】：\n"
        "• 請依據報表上方【丹尼爾 VDOT 靶心配速指針】自主鎖定今日課表配速。\n"
        "• 檢視【ACWR 體能負荷比】：若在 0.8~1.3 甜點區可照常執行基準課表；若 > 1.3 請主動縮減 20% 跑量或降為輕鬆跑 (E 配速)。\n"
        "• 賽事倒數提醒：專項準備期請著重特定靶心配速穩定度，注意水分補給與跑後充分放鬆！"
    )
    fallback_generic_suffix = "💡 建議依據報表上方【丹尼爾 VDOT 靶心配速】與【ACWR 體能負荷比】自主調配今日課表。"

    return _invoke_models_with_fallback(
        client,
        candidate_models,
        prompt,
        mode_label="",
        fallback_503_advice=fallback_503,
        fallback_generic_suffix=fallback_generic_suffix,
    )


def generate_rest_day_advice(client, candidate_models, report_text, zone2_max_hr=None, runner_pb=None):
    """依序調用候選模型進行休息日/超補償教練分析 (支援 503 過載自動降級備援)"""
    tw_now, weekday_str, is_weekend = get_taiwan_weekday_info()
    effective_z2_max = zone2_max_hr if zone2_max_hr else ZONE2_MAX_HR
    effective_pb = runner_pb or RUNNER_PB
    today_date_str = tw_now.date().isoformat()
    yesterday_dt = tw_now.date() - datetime.timedelta(days=1)
    weekday_names = ["週一", "週二", "週三", "週四", "週五", "週六", "週日"]
    yesterday_str = f"{yesterday_dt.isoformat()} ({weekday_names[yesterday_dt.weekday()]})"
    today_str = f"{today_date_str} ({weekday_str})"

    post_race_rest_rule = (
        "       - 若報表顯示「昨日目標賽事日」或「近期剛完賽目標賽事 (近7日內)」（例如剛完成半馬/全馬），"
        "即使 ACWR 下降或單日 HRV 回升，仍須優先遵守賽後漸進恢復期（全馬後一週以完全休息、步行或極短程輕鬆慢跑為主，嚴禁急於重啟高強度課表）。"
    )

    if is_weekend:
        rest_instruction = f"""請嚴格依照以下【3 大區塊順序】輸出（精簡高信號，嚴禁單純複述報表已有數字）：

1. 🎯 【今日訓練重啟／休整指引 ({today_str} 假日)】：
   - 今日一句話決策（適合重啟跑步，或繼續休整恢復）。
   - 結合「近期剛完賽目標賽事」、「未來目標賽事」倒數週期與今日氣象預報，判斷當前處於賽後修復或哪一階段：若恢復就緒，開立明確課表（訓練目的 E/M/T/I/R、公里數、丹尼爾配速、依手錶 LTHR/Z2 設定的心率上限，附下午／早／晚時段簡明調整）；若仍高疲勞或處賽後恢復週，明確建議繼續休跑並預告明日方向。
{post_race_rest_rule}

2. 🔍 【週期負荷與超補償診斷】（限 2~3 點精準判讀）：
   - 結合 ACWR、VO2 Max 趨勢、HRV 7日趨勢與個人基準、靜止心率/起床電量/壓力/睡眠品質與近7日賽事，直說身體目前是處於賽後修復、減量恢復、甜點期還是疲勞警戒；若含「前次 AI 教練開立處方參考」，順帶確認昨日休跑是否符合前次休整規劃。

3. 💧 【保養與營養修復重點】（限 2~3 點具體數字）：
   - 針對今日給出滾筒/伸展處方、具體補水與優質蛋白質建議。"""
    else:
        rest_instruction = f"""請嚴格依照以下【3 大區塊順序】輸出（精簡高信號，嚴禁單純複述報表已有數字）：

1. 🎯 【今日訓練重啟／休整指引 ({today_str} 平日)】：
   - 今日一句話決策（適合重啟跑步，或繼續休整恢復）。
   - 結合「近期剛完賽目標賽事」、「未來目標賽事」倒數週期與今日氣象預報，判斷當前處於賽後修復或哪一階段：若恢復就緒，開立明確課表（訓練目的 E/M/T/I/R、公里數、丹尼爾配速、依手錶 LTHR/Z2 設定的心率上限，附晨跑／夜跑二擇一簡明調整）；若仍高疲勞或處賽後恢復週，明確建議繼續休跑並預告明日方向。
{post_race_rest_rule}

2. 🔍 【週期負荷與超補償診斷】（限 2~3 點精準判讀）：
   - 結合 ACWR、VO2 Max 趨勢、HRV 7日趨勢與個人基準、靜止心率/起床電量/壓力/睡眠品質與近7日賽事，直說身體目前是處於賽後修復、減量恢復、甜點期還是疲勞警戒；若含「前次 AI 教練開立處方參考」，順帶確認昨日休跑是否符合前次休整規劃。

3. 💧 【保養與營養修復重點】（限 2~3 點具體數字）：
   - 針對今日給出滾筒/伸展處方、具體補水與優質蛋白質建議。"""

    prompt = f"""
    你是一位專業的馬拉松耐力運動教練。
    時間基準：報告發送日（今日）為 {today_str} 清晨；跑者昨日 ({yesterday_str}) 為「休息日 / 無運動紀錄」。
    背景：{RUNNER_NAME}，{RUNNER_BIRTH_YEAR} 年生、全馬 PB {effective_pb}、Zone 2 心率上限 {effective_z2_max}bpm。
    
    核心輸出原則：把最重要的「今日訓練重啟／休整指引」放在最頂部，30 秒內就能看完決策；嚴禁單純重抄報表已有數字，直接針對趨勢與恢復品質給出洞見。
    {rest_instruction}

    語氣請保持專業、鼓勵、精準，並帶一點工程師的科學簡潔感。
    {_PLAIN_TEXT_FORMAT_RULE}
    歷史與統計數據：
    {report_text}
    """

    fallback_503 = (
        "⚠️ 【AI 雲端服務目前處於全球尖峰負載 (503 UNAVAILABLE)】\n"
        "Google Gemini 伺服器流量激增，系統已自動依序嘗試跨世代備援模型仍暫時無法取得生成。\n\n"
        "🌿 【今日休整自主指引】：\n"
        "• 今日為排定之體能休整日，重點在於讓自律神經與下肢肌群獲得超補償 (Supercompensation)。\n"
        "• 建議進行 15~20 分鐘下肢筋膜滾筒放鬆或溫和伸展，補足水分與優質蛋白質。\n"
        "• 靜待心肺與神經疲勞完全消退，儲備下次課表的飽滿體能！"
    )
    fallback_generic_suffix = "🌿 今日為排定之休整日，建議進行主動伸展與充足休息。"

    return _invoke_models_with_fallback(
        client,
        candidate_models,
        prompt,
        mode_label="休整模式",
        fallback_503_advice=fallback_503,
        fallback_generic_suffix=fallback_generic_suffix,
    )
