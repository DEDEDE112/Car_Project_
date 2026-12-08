# 汽車租賃爭議分析：案件工作台 UI 版

基於 Car_AI_910 改版。正式模式沿用原本的 Excel、processor.py、engine.py、模型、搜尋策略與提示詞。

## 先看介面（不用 API 金鑰）

在這個 Car_AI 資料夾內開啟終端機：

```powershell
python -m pip install -r requirements-preview.txt
python -m streamlit run preview.py
```

點「帶入範例案件」，再點「分析案件」，就能查看兩個畫面。預覽使用固定示意資料，畫面有明確標示；它不會搜尋真實判決或呼叫 AI，不應作為案件分析結果。

## 正式使用

```powershell
python -m pip install -r requirements.txt
python -m streamlit run main.py
```

正式模式需要有效的 `.streamlit/secrets.toml`：

```toml
OPENAI_API_KEY = "你的有效金鑰"
```

新包沒有附帶任何 API 金鑰。可以複製 `.streamlit/secrets.toml.example`，把副檔名 `.example` 移除，再在自己電腦填入金鑰。請勿將 secrets.toml 分享、提交至 git 或放入公開下載檔。

資料夾應包含：

```text
Car_AI/
  main.py
  preview.py
  requirements.txt
  requirements-preview.txt
  .streamlit/
    config.toml
    secrets.toml.example
  src/
    ui.py
    engine.py
    processor.py
  data/
    中古車_dataset_2000~2020.xlsx
    中古車_dataset_2021~2025.xlsx
```

若覆蓋既有專案，先備份原本的 main.py、src/ui.py、requirements.txt，以及既有的 config.toml。替換這些檔案，加入 preview.py 與 requirements-preview.txt。保留自己的 secrets.toml。engine.py、processor.py 與 Excel 在本版未修改。

## 本版修改

- 深藍灰白配色，減少裝飾圖示、星等與宣傳文字。
- 分成「填寫案件」「檢視分析」兩個頁面。
- 表單包含案件名稱、詢問者身分、爭議類型、事件經過、條款、金額與期間。
- 修改案件時保留已送出的草稿；分析結果在頁面重新執行時持續保留。
- 結果分為案件分析、參考判決、案件資料三個分頁。
- 原有五段分析內容僅拆段展示，沒有增加新的法律分析或自行生成判決摘要。
- 判決展示保留全文，不把判決開頭當成命中段落。
- 分數與公式移至收合區，與高／中／低風險標籤分開。
- Markdown 報告包含送出的案件資料、完整 AI 回覆、參考判決全文。
- 首頁不再預先下載模型或建立索引，首次正式送出時才初始化。
- 在 UI 層攔截後端回傳的錯誤文字；未取得明確風險標籤時顯示「未判定」。

## 這次尚未改動的項目

目前仍使用 910 版的距離換算、資訊完整度規則、調和平均指數、500 字元切段、資料篩選與 GPT 提示詞。匹配分數、完整度與綜合指數顯示為 0–100 分，不代表回答正確率或勝訴機率。

未實作 PDF 匯出、逐爭點的結構化後端回覆、真實命中段落標示、評估題庫與 Docker 部署。UI 中的「尚未填寫」只反映選填欄位是否為空，不代表已完成法律必要資訊審核。

「我的身分」會傳給原有提示詞，但後端提示詞仍偏向承租人情境；其他角色的分析效果需後續驗證。

## 常見問題

- 請從含有 main.py 的 Car_AI 資料夾執行命令，以便 Streamlit 讀取 `.streamlit` 設定。
- 預覽只需要 Streamlit 與時區資料；正式模式還需要模型及 API 的網路連線。
- 第一次正式分析會載入模型並建立索引，等待時間取決於電腦及網路；同一程序後續會使用快取。
- 案件與結果目前存在瀏覽器工作階段對應的 session state，並非長期資料庫。重啟伺服器或重新建立工作階段後可能清除，需保存時請下載報告。
- 遇到無法分析時，先檢查套件安裝、API 金鑰、帳戶額度與 data 資料夾。

## 驗證範圍

本次使用 Streamlit 1.64.0 的 AppTest 檢查輸入頁、範例、必填及數字檢查、結果頁、跨頁草稿保留、結果重新執行與錯誤提示，並做 Python 語法檢查。沒有呼叫付費 API 或執行真實向量模型。遠端瀏覽器無法連入本機預覽位址，因此未完成瀏覽器截圖驗收；請先用 preview.py 檢視你電腦上的實際排版。
