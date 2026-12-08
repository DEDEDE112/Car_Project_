"""案件工作台。保留原有 RAG 回傳介面，UI 狀態獨立保存。"""
from datetime import datetime
from html import escape
import re
from zoneinfo import ZoneInfo

import streamlit as st


CSS = """
<style>
:root { --ink:#182c43; --muted:#67768a; --line:#dfe5ec; }
.stApp { background:#f5f7fa; color:var(--ink); }
[data-testid="stHeader"] { background:rgba(245,247,250,.95); }
.block-container { max-width:1180px; padding-top:2.5rem; padding-bottom:3rem; }
h1,h2,h3 { color:var(--ink); letter-spacing:-.025em; }
h1 { font-size:2.15rem !important; font-weight:650 !important; }
h2 { font-size:1.35rem !important; }
h3 { font-size:1.06rem !important; }
p,li { line-height:1.8; }
[data-testid="stVerticalBlockBorderWrapper"] > div { border-color:var(--line) !important; }
[data-testid="stForm"] { background:white; border:1px solid var(--line); border-radius:10px; padding:1.5rem; }
[data-testid="stTextInput"] input,[data-testid="stTextArea"] textarea { font-size:.95rem; }
[data-testid="stTextArea"] textarea { line-height:1.8; }
.stButton button,[data-testid="stDownloadButton"] button { border-radius:6px; min-height:2.65rem; font-weight:500; }
.brand { font-size:.98rem; font-weight:700; letter-spacing:.05em; color:#203952; }
.brand small { font-size:.72rem; color:#7b8999; margin-left:12px; font-weight:400; letter-spacing:.1em; }
.eyebrow { font-size:.73rem; color:#718198; letter-spacing:.13em; margin:1.5rem 0 .3rem; }
.intro { color:#627185; font-size:.95rem; margin-bottom:1.6rem; }
.stepbar { display:flex; gap:20px; border-top:1px solid var(--line); border-bottom:1px solid var(--line); padding:13px 0; margin:20px 0 24px; }
.stepbar span { color:#8793a1; font-size:.86rem; }
.stepbar .active { color:#203e5b; font-weight:650; }
.note { color:#68778b; font-size:.86rem; line-height:1.9; }
.aside { border-left:2px solid #d4dfe9; padding:2px 0 2px 20px; margin-top:12px; }
.aside b { color:#223c56; font-size:.92rem; }
.summary { background:white; border:1px solid var(--line); border-radius:10px; padding:26px 28px; margin:15px 0 25px; }
.summary-label { color:#718198; font-size:.76rem; letter-spacing:.08em; margin-bottom:12px; }
.summary p { margin:12px 0 0; line-height:1.9; }
.badge { display:inline-block; border-radius:4px; padding:5px 12px; font-size:.85rem; font-weight:600; }
.risk-high { background:#f9e9e7; color:#913d36; }
.risk-mid { background:#fcf1d9; color:#825d16; }
.risk-low { background:#e7f0ed; color:#346859; }
.risk-unknown { background:#edf0f4; color:#626f80; }
.case-meta { font-size:.82rem; color:#65758a; margin-bottom:12px; }
.footer { border-top:1px solid var(--line); margin-top:36px; padding-top:16px; color:#788697; font-size:.76rem; line-height:1.8; }
@media(max-width:700px) { .block-container { padding:1.3rem 1rem; } h1 { font-size:1.7rem !important; } .summary {padding:20px;} .brand small {display:none;} }
</style>
"""

DEFAULTS = {
    "case_title": "", "case_role": "承租人", "case_type": "車損與維修費",
    "case_story": "", "case_clause": "", "case_amount": "", "case_days": "",
}
TYPES = ["車損與維修費", "營業損失", "押金返還", "違約金", "其他租賃爭議"]
ROLES = ["承租人", "出租人", "其他／協助詢問"]


RISK_RE = re.compile(r"[【\[]?\s*風險等級\s*[:：]\s*[【\[]?\s*([高中低])\s*(?:風險)?\s*[】\]]?")

def _parse_risk_level(report):
    matches = RISK_RE.findall(report)
    return matches[-1] if matches else "未判定"

def _estimate_case_similarity(distances):
    return round(sum(1 / (1 + float(d)) for d in distances) / len(distances), 3) if distances else 0.0


def _estimate_info_completeness(text):
    # 沿用 910 版規則；不把表單自動加上的欄名算進使用者資訊。
    score = .4
    if any(c.isdigit() for c in text) and "元" in text:
        score += .2
    if any(k in text for k in ["天", "月", "年", "期間", "日"]):
        score += .15
    if len(text) > 30:
        score += .15
    score += min(len({k for k in ["折舊", "賠償", "違約", "逸失", "條款"] if k in text}) * .05, .1)
    return min(round(score, 2), 1.0)


def _estimate_confidence_score(similarity, completeness):
    if similarity <= 0 or completeness <= 0:
        return 0.0
    return round(2 * similarity * completeness / (similarity + completeness), 3)


def _make_query(fields):
    lines = [f"詢問者身分：{fields['case_role']}", f"爭議類型：{fields['case_type']}",
             f"事件經過：\n{fields['case_story'].strip()}"]
    for key, label, unit in [("case_clause", "相關合約文字", ""),
                              ("case_amount", "對方求償或爭議金額", "元"),
                              ("case_days", "相關期間", "天")]:
        if fields[key].strip():
            lines.append(f"{label}：{fields[key].strip()}{unit}")
    return "\n\n".join(lines)


def _evidence_text(fields):
    return "\n".join([fields["case_story"], fields["case_clause"],
                      fields["case_amount"] + "元" if fields["case_amount"].strip() else "",
                      fields["case_days"] + "天" if fields["case_days"].strip() else ""])


def _report_sections(report):
    """僅拆分後端既有的五段，不生成或猜測法律結論。"""
    sections = []
    title, lines = "分析內容", []
    for line in report.splitlines():
        heading = re.match(r"^\s*(?:#{1,6}\s*)?(?:\*\*)?([1-5])[.、．)）]\s*(.+?)\s*$", line)
        if heading:
            if any(x.strip() for x in lines):
                sections.append((title, "\n".join(lines).strip()))
            title, lines = heading.group(2).strip(" *#"), []
        else:
            line = RISK_RE.sub("", line).rstrip()
            if line.strip() or lines:   # 避免移除標籤後留下多餘空行
                lines.append(line)
    if any(x.strip() for x in lines):
        sections.append((title, "\n".join(lines).strip()))
    return sections or [("分析內容", report)]


def _parse_cases(raw, distances):
    parts = re.split(r"---\s*參考判決案例\s*\d+\s*---", raw.replace("_x000D_", "\n"))
    cases = []
    for body in parts:
        body = body.strip()
        if not body:
            continue
        header = "\n".join(body.splitlines()[:8])
        court = re.search(r"[^\n]*法院[^\n]*", header)
        case_id = re.search(r"\d+\s*年度[^\n]{1,35}?字第\s*\d+\s*號", header)
        i = len(cases)
        cases.append({"body": body, "court": court.group().strip() if court else "法院資訊請見原文",
                      "id": case_id.group() if case_id else f"參考判決 {i + 1}",
                      "distance": float(distances[i]) if i < len(distances) else None})
    return cases


def _missing_fields(fields):
    return [label for key, label in [("case_clause", "相關合約條款"), ("case_amount", "爭議金額"),
                                    ("case_days", "相關期間")] if not fields[key].strip()]


def _report_download(result):
    return (f"# {result['title']}\n\n分析時間：{result['time']}\n\n"
            f"## 案件資料\n\n{result['query']}\n\n## 分析報告\n\n{result['report']}\n\n"
            f"## 參考判決原文\n\n{result['documents']}\n\n"
            "本報告供學術研究與初步參考，不代表正式法律意見。\n")


def _load_example():
    st.session_state.update(DEFAULTS)
    st.session_state.update({"case_title": "租車維修期間的營業損失爭議", "case_type": "營業損失",
        "case_story": "租車期間發生車損，車輛送修 15 天。業者除了要求支付維修費，也要求每天 3,000 元的營業損失。我想了解應該確認哪些依據。",
        "case_amount": "45000", "case_days": "15"})
    st.session_state["draft_fields"] = {key: st.session_state[key] for key in DEFAULTS}


def _clear_case():
    st.session_state.update(DEFAULTS)
    st.session_state["draft_fields"] = dict(DEFAULTS)
    st.session_state.pop("analysis_result", None)
    st.session_state["page"] = "input"


def _input_page(search_callback, summary_callback, sanity_callback, demo):
    st.markdown('<div class="eyebrow">CASE INTAKE</div>', unsafe_allow_html=True)
    st.title("先把事情說清楚。")
    st.markdown('<p class="intro">整理租賃爭議的經過，讓分析有具體的起點。</p>', unsafe_allow_html=True)
    left, right = st.columns([3, 1], gap="large")
    with right:
        st.markdown('<div class="aside"><b>描述時可以包含</b><p class="note">事件發生的時間與經過<br>雙方目前的主張<br>求償項目與金額<br>你最想釐清的問題</p></div>', unsafe_allow_html=True)
        st.markdown('<div class="aside"><b>你會取得</b><p class="note">案件分析摘要<br>判賠參考與處理建議<br>參考判決原文</p></div>', unsafe_allow_html=True)
        st.button("帶入範例案件", on_click=_load_example, use_container_width=True)
        st.caption("範例僅協助填寫，不代表真實案件結論。")
        if "analysis_result" in st.session_state:
            if st.button("查看上次分析", use_container_width=True):
                st.session_state["page"] = "results"
                st.rerun()

    with left:
        with st.form("case_form"):
            st.subheader("案件資料")
            st.text_input("案件名稱（選填）", key="case_title", placeholder="例如：租車維修費爭議", max_chars=80)
            a, b = st.columns(2)
            a.selectbox("我的身分", ROLES, key="case_role")
            b.selectbox("爭議類型", TYPES, key="case_type")
            st.text_area("事件經過", key="case_story", height=190,
                         placeholder="發生了什麼事？對方提出什麼要求？你希望釐清什麼問題？", max_chars=6000)
            st.text_area("相關合約條款（選填）", key="case_clause", height=100,
                         placeholder="貼上與爭議有關的條款即可。", max_chars=4000)
            a, b = st.columns(2)
            a.text_input("爭議金額／新臺幣（選填）", key="case_amount", placeholder="例如：45000", max_chars=20)
            b.text_input("相關期間／天（選填）", key="case_days", placeholder="例如：15", max_chars=10)
            st.caption("只需填寫事件經過，其餘欄位可稍後補充。送出後會以案件資料搜尋判決並產生分析。")
            submitted = st.form_submit_button("分析案件", type="primary", use_container_width=True)
        if submitted:
            fields = {key: st.session_state[key] for key in DEFAULTS}
            st.session_state["draft_fields"] = dict(fields)
            if len(fields["case_story"].strip()) < 8:
                st.warning("請再補充事件經過，至少輸入 8 個字。")
                return
            for key, label in [("case_amount", "爭議金額"), ("case_days", "相關期間")]:
                value = fields[key].strip().replace(",", "")
                if value and not re.fullmatch(r"\d+(?:\.\d+)?", value):
                    st.warning(f"{label}請填入零或正數，例如 3000；不確定時可以留白。")
                    return
            query = _make_query(fields)
            try:
                with st.spinner("正在確認案件內容…"):
                    check = sanity_callback(_evidence_text(fields))
                if not isinstance(check, dict) or not isinstance(check.get("is_valid"), bool):
                    st.error("未能確認輸入內容，請稍後再試。")
                    return
                if not check["is_valid"]:
                    st.warning(check.get("reason") or "請補充與汽車租賃爭議有關的內容。")
                    return
                with st.spinner("正在搜尋參考判決；首次啟動需建立索引，可能較久…"):
                    documents, distances = search_callback(query)
                if not documents.strip():
                    st.warning("目前沒有取得可供分析的判決，請調整描述後重試。")
                    return
                with st.spinner("正在整理案件分析…"):
                    report = summary_callback(query, documents)
                if not isinstance(report, str) or not report.strip() or report.lstrip().startswith("發生錯誤"):
                    st.error("這次分析未完成。案件資料已保留，請檢查 API 設定或稍後重試。")
                    return
                sim = _estimate_case_similarity(distances)
                comp = _estimate_info_completeness(_evidence_text(fields))
                st.session_state["analysis_result"] = {
                    "title": fields["case_title"].strip() or fields["case_type"],
                    "time": datetime.now(ZoneInfo("Asia/Taipei")).strftime("%Y/%m/%d %H:%M"),
                    "fields": fields, "query": query, "documents": documents,
                    "distances": list(distances), "report": report, "risk": _parse_risk_level(report),
                    "similarity": sim, "completeness": comp,
                    "score": _estimate_confidence_score(sim, comp), "demo": demo,
                }
                st.session_state["page"] = "results"
                st.rerun()
            except Exception as e:
                st.error("分析服務暫時無法使用。輸入內容已保留，請確認套件、模型及 API 金鑰設定後再試。")
                st.exception(e)   # 顯示完整 traceback


def _results_page():
    result = st.session_state["analysis_result"]
    st.markdown('<div class="eyebrow">CASE REVIEW</div>', unsafe_allow_html=True)
    st.title(result["title"])
    st.caption(f"分析時間 {result['time']}  ·  {result['fields']['case_type']}  ·  詢問者：{result['fields']['case_role']}")
    a, b, _ = st.columns([1, 1, 2])
    if a.button("修改案件", use_container_width=True):
        st.session_state["page"] = "input"
        st.rerun()
    b.download_button("下載報告（Markdown）", _report_download(result),
                      file_name="案件分析報告.md", mime="text/markdown", use_container_width=True)
    sections = _report_sections(result["report"])
    core = next((body for title, body in sections if "核心" in title), sections[0][1])
    core = re.sub(r"[*#]", "", core).strip()
    summary = core if len(core) <= 240 else core[:240] + "…"
    level = result["risk"]
    css = {"高": "high", "中": "mid", "低": "low"}.get(level, "unknown")
    label = f"{level}風險" if level != "未判定" else "風險尚未判定"
    st.markdown(f'<div class="summary"><div class="summary-label">分析摘要</div>'
                f'<span class="badge risk-{css}">{label}</span><p>{escape(summary)}</p></div>', unsafe_allow_html=True)
    missing = _missing_fields(result["fields"])
    if missing:
        st.caption("尚未填寫：" + "、".join(missing) + "。若與本案有關，可補充後重新分析。")
    analysis, evidence, case_info = st.tabs(["案件分析", "參考判決", "案件資料"])
    with analysis:
        # 僅調整標題呈現；原始回覆完整保留於下載報告。
        titles = {"客戶問題核心": "爭議核心", "歷年判決趨勢分析": "參考案例分析",
                  "實務判賠參考": "判賠參考", "專業防範建議": "處理建議", "總結風險評估": "風險評估"}
        for title, body in sections:
            st.subheader(titles.get(title, title))
            st.markdown(body, unsafe_allow_html=False)
            st.divider()
    with evidence:
        cases = _parse_cases(result["documents"], result["distances"])
        st.caption(f"本次檢索取得 {len(cases)} 份參考判決。以下保留原文供查核，不代表同類案件的完整統計。")
        for i, case in enumerate(cases, 1):
            with st.container(border=True):
                st.subheader(f"{i:02d}  {case['id']}")
                st.markdown(f'<div class="case-meta">{escape(case["court"])}</div>', unsafe_allow_html=True)
                # 不把判決開頭冒充爭點摘要，也不臆測命中段落。
                with st.expander("閱讀判決全文"):
                    st.text(case["body"])
    with case_info:
        st.subheader("本次送出的案件資料")
        st.text(result["query"])
    with st.expander("分析依據與指標說明", expanded=False):
        a, b, c = st.columns(3)
        a.metric("判決匹配分數", f"{result['similarity'] * 100:.1f} / 100")
        b.metric("資訊完整度", f"{result['completeness'] * 100:.1f} / 100")
        c.metric("分析綜合指數", f"{result['score'] * 100:.1f} / 100")
        st.caption("這些是自訂輔助指標，不代表回答正確率、勝訴機率或法律風險百分比。")
        st.markdown("**匹配分數**：將各判決的搜尋距離換算為 `1 / (1 + d)` 後取平均。")
        st.markdown("**資訊完整度**：沿用文字長度、金額、時間與條款關鍵字的加分規則；不是法律必要資訊的完整查核。")
        st.markdown("**綜合指數**：匹配分數 S 與資訊完整度 C 的調和平均 `2SC / (S + C)`；任一為 0 時設為 0。")
        st.caption("風險等級取自分析報告的明確標籤，與上述綜合指數分開呈現。")


def run_ui(search_callback, summary_callback=None, sanity_callback=None, *, demo=False):
    """main.py 可直接傳入搜尋函式；preview.py 使用明確標示的假資料回呼。"""
    st.set_page_config(page_title="汽車租賃爭議分析", page_icon="▤", layout="wide")
    st.markdown(CSS, unsafe_allow_html=True)
    # Streamlit 會清除未出現在本頁的 widget state；另存草稿才能跨頁保留。
    draft = st.session_state.setdefault("draft_fields", dict(DEFAULTS))
    for key, value in DEFAULTS.items():
        st.session_state.setdefault(key, draft.get(key, value))
    st.session_state.setdefault("page", "input")
    if summary_callback is None or sanity_callback is None:
        from src.engine import check_input_sanity, get_legal_summary
        summary_callback = summary_callback or get_legal_summary
        sanity_callback = sanity_callback or check_input_sanity
    brand, nav = st.columns([4, 1])
    brand.markdown('<div class="brand">租賃案件工作台 <small>RENTAL CASE REVIEW</small></div>', unsafe_allow_html=True)
    nav.button("建立新案件", on_click=_clear_case, use_container_width=True)
    if demo:
        st.info("介面預覽模式：分析結果為固定示意資料，未連線 AI，也不構成法律分析。")
    page = st.session_state["page"]
    if page == "results" and "analysis_result" not in st.session_state:
        page = st.session_state["page"] = "input"
    st.markdown(f'<div class="stepbar"><span class="{"active" if page == "input" else ""}">01　填寫案件</span>'
                f'<span class="{"active" if page == "results" else ""}">02　檢視分析</span></div>', unsafe_allow_html=True)
    if page == "input":
        _input_page(search_callback, summary_callback, sanity_callback, demo)
    else:
        _results_page()
    st.markdown('<div class="footer">汽車租賃爭議分析 · 大學專題<br>分析供學術研究與初步參考，涉及個案權利義務時，請另向專業人士確認。</div>', unsafe_allow_html=True)
