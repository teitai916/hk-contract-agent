# 香港分判合約助手（本機示範）

本專案包含階段 1–5 的本機合約流程：文件抽取候選與證據、逐項人工確認、責任拆分及金額檢查、Particulars 草稿、鎖版模板 PDF、Mock OA，以及樣本 ground-truth 對照報告。

## 啟動

1. 複製 `.env.example` 為 `.env`，設定 `CONTRACT_DEPT_INITIATORS`。名單只用於示範流程。
2. 確認 `.env` 的 `CONTRACT_TEMPLATE_PDF` 指向提供的 2013 PDF，並確認 CJK 字型路徑存在。
3. Windows 執行 `run.bat`；腳本會建立 `.venv`（若不存在）、安裝釘版 requirements，再以 `127.0.0.1` 啟動 Uvicorn。
4. 瀏覽 `http://127.0.0.1:8000/`。

聊天介面可瀏覽 `http://127.0.0.1:8000/chat`；原有 Web 表單仍由 `/` 提供。聊天介面只使用本機既有 API，流程步驟按後端每次回傳的 `interrupt.type` 顯示。刷新頁面時，`sessionStorage` 會還原最後一次 API 回應及當前步驟；「新建個案」會清除該分頁保存的聊天狀態。

`python-dotenv` 由 API 模組啟動時載入 `.env`。SQLite Checkpointer、Mock OA 分別儲存於 `data/contract_checkpoint.sqlite` 和 `data/mock_oa.sqlite`，PDF 存於 `data/pdfs/`。重啟服務不會清除資料；`run.bat` 不會刪除資料目錄。解析重試仍失敗時，前 1000 字模型回應會追加至 `data/extraction-debug.log`；API key 會先遮蔽，但日誌仍可能含合約文字，僅限本機檢視。請勿把 `.env`、SQLite、除錯日誌或生成的合約 PDF 提交到版本庫。

## 本機安全邊界

介面中的發起人選擇只是表單欄位，不是登入或身份驗證；任何能開啟網頁的人都能選取名單成員。這個示範只限本機試跑，不可對外開放、部署至共享主機或轉發埠號。真實上線前須另行接入公司身份驗證、授權及安全審查。

## OpenAI 人工試跑（未由自動測試代替）

Codex 的自動測試使用 MockExtractor，不呼叫 OpenAI。若要人工驗證真模型：

1. 在本機 `.env` 設定 `OPENAI_API_KEY` 和 `OPENAI_MODEL`，不要貼到聊天、程式碼或日誌。OpenAI-compatible 其他平台可設定 `OPENAI_BASE_URL`。
2. 重新啟動 `run.bat`，確認頁面標示 OpenAI Adapter 模式。
3. 在 UI 選擇商務合約部示範發起人，按「載入合成主場景」。合成資料由五類文件組成，不含真實合約資料。
4. 在抽取確認頁核對證據摘錄、信心度和衝突組；主場景的 HK$86,500 與 HK$80,000 必須同時顯示且預設皆未選。選定正式報價後確認責任拆分。
5. 使用「Ground Truth 對照報告」檢視確認前候選的命中／漏抽／錯值／證據丟棄；不要把 Mock 測試通過當成模型品質通過。
6. 完成人工確認和草稿覆核後，確認 Mock OA 建單；只有 `ENABLE_MOCK_OA_DECISIONS=true` 時結果頁才顯示模擬批核／退回按鈕。
7. 扣減場景可獨立載入，核對 `-30000.00` 為字串 Decimal，並確認低信心日期未預選。

需記錄實際模型名稱、日期和逐項報告。這份清單不是 Codex 已執行過真 API 的聲明。

## 端點

- `GET /api/initiators`：只回發起人名稱清單。
- `POST /api/chat-intent`：使用既有 OpenAI 相容模型設定解析固定意圖 schema；Mock／模型錯誤時降級為 `unclear`。端點只解析與回覆，不會推進工作流程。
- `POST /api/contract-cases`：建立手填個案。
- `POST /api/contract-cases/documents`：multipart 文件抽取。
- `POST /api/contract-cases/synthetic-sample`：載入合成主場景或扣減場景。
- `POST /api/contract-cases/{id}/resume`：回覆抽取、責任確認及草稿覆核。
- `GET /api/contract-cases/{id}/extraction-report`：抽取候選（確認前）ground-truth 報告。
- `GET /api/contract-cases/{id}/pdf?version=draft|final`：下載指定版 PDF；路徑由服務端依 case state 組成。
- `POST /api/mock-oa/{id}/decision`：僅在 Mock 決策環境變數開啟時可用；已決定的 OA 單不可再次決定。

## 測試

```powershell
& '.venv\Scripts\python.exe' -m unittest discover -s tests -v
```

## 聊天介面手動驗收清單

在 `http://127.0.0.1:8000/chat` 使用已設定的示範發起人逐項驗收，並為每一步保存截圖或文字記錄：

- [x] 載入合成主場景，檢查候選卡片、證據摘錄、衝突標記及預選狀態；修改一個結構化候選值後確認 JSON 編輯有效。
- [x] 在確認候選前生成 Ground Truth 對照報告，確認報告以對話內容顯示；再確認候選。
- [x] 檢查金額摘要九格及地盤經理審批提示；不改金額／拆分，按一次「確認拆分」即進入草稿覆核。
- [x] 在草稿覆核修改 Particulars JSON 並提交，確認流程先回責任拆分確認，再回草稿覆核；核對草稿及待補清單後批准。
- [x] 檢查 Mock OA 編號及狀態；在模擬決策開啟時按「模擬批核」，確認狀態更新。
- [x] 另開個案，修改拆分令總額不符以觸發 `allocation_mismatch`；確認本筆金額唯讀，只修改拆分行並送出，確認返回 `confirm_allocations` 後再確認一次才前進。
- [x] 在上述流程中途刷新頁面一次，確認個案編號、對話與目前 interrupt 步驟還原，後續操作仍使用原個案。

手動驗收結果（2026-12-17）：使用隔離的臨時 SQLite、MockExtractor 及本機瀏覽器完成上述流程，並將文字結果記錄如下。主場景顯示 11 張候選卡及注入警告；Ground Truth 報告顯示 10 個欄位命中、`missed=[]`、`wrong_values=[]`。改動結構化 allocations 候選後，確認頁摘要為本筆 HK$86,500（內部 HK$56,500／外部 HK$30,000），並出現地盤經理審批提示；未改拆分一次確認即到草稿。修改 Particulars 後先回拆分確認，重新整理後仍還原在該步；再次確認後回草稿，批准並模擬批核後 OA 狀態由 `pending` 更新為 `approved`。第二個個案以本筆 100、拆分 50 觸發 `allocation_mismatch`；本筆欄位 `readOnly=true`，把拆分改為 100 並送出後回 `confirm_allocations`，再確認才到草稿覆核。此臨時實例未設定合約 PDF 模板，因此未驗證 PDF 生成／下載；瀏覽器文字輸出作為本次驗收記錄，沒有保存截圖。自動冒煙測試只驗證 `GET /chat` 回應 200 並包含對話容器。

## 聊天意圖理解層

聊天輸入只把使用者文字、目前步驟和不含證據摘錄／文件原文的個案摘要送至後端 `POST /api/chat-intent`。後端重用 `OPENAI_API_KEY`、`OPENAI_BASE_URL`、`OPENAI_MODEL` 與抽取器共用的 client，以 Structured Outputs 解析固定 intent schema。Mock 或模型不可用時回覆 `unclear`，不會因此中斷流程。解析結果不是動作：修改、確認、批准、取消、模擬 OA 和載入場景都先顯示確認卡；只有按「確認執行」才會走既有 resume／建立／決策 API。純問答及不明意圖不呼叫 resume。聊天文字與未完成確認卡只存在該分頁 `sessionStorage`，不送入後端審計日誌。

候選摘要只傳 `candidate_id`、`field_key`、值及衝突／預選狀態，不傳證據摘錄。聊天「全部採用」使用 `all=true`；同一欄位有多個候選時，助手不會提交，而會列出每個候選 ID 和值供用戶選擇。用戶選定候選 ID 後仍須檢查並確認卡片；非衝突欄位的預選值會保留，同欄位替代值則會移除。模擬批核／退回只在目前步驟為 `result` 且 OA 狀態為 `pending` 時可用，不需要場景參數；將 `main` 等場景附在模擬指令會收到中文提示，不會顯示英文參數錯誤。合成場景載入只限開場步，不能與結果步模擬混用。

## 聊天意圖手動驗收清單

- [ ] Mock 模式輸入任意意圖，助手提示改用按鈕，工作流程沒有變更。
- [ ] OpenAI 模式載入合成主場景後輸入「全部候選都採用」；因主場景存在衝突，助手應先列出 candidate ID 和值、不提交候選；輸入所選 ID 後檢查確認卡，再按「確認執行」走既有 resume。
- [ ] 在責任拆分步輸入「設計部改五萬，業主三萬六千五」；確認卡顯示原樣轉錄的 50000、36500，再執行，確認回到責任拆分預覽。
- [ ] 輸入「為什麼要送地盤經理審批」；助手只根據摘要回答，interrupt／步驟保持不變。
- [ ] 輸入「確認」；檢查確認卡後執行，確認按目前步驟前進。
- [ ] 輸入無法辨識的句子；助手反問或提示使用結構化按鈕，不提交 resume。
- [ ] 在拆分步輸入「批准草稿」；助手說明目前步驟可做的操作，不執行批准。
- [ ] 在請求等待時重新整理；確認顯示請求中斷提示，提供「新建個案」及（已有 case_id 時）「查詢個案狀態」，不把舊請求永久顯示為思考中。
- [x] 合成主場景中輸入「全部採用」；遇到 current_amount 衝突時先列出候選 ID／值，選定 ID 後才顯示確認卡。
- [x] 結果步 OA pending 時輸入「模擬批核 main」應得到中文提示；輸入「模擬批核」應先顯示確認卡，執行後 OA 狀態為 approved。

手動驗收結果：待執行；記錄每項結果，不以假客戶端自動測試代替真模型手動試跑。

### Codex 本地 UI 驗證（2026-12-17）

使用本機瀏覽器、合成主場景、按文件 ID 動態產生 ground-truth 的 MockExtractor，以及只回傳固定結果的測試 intent parser；此記錄驗證前端卡片及既有 API 連接，不代表真模型品質驗收：

- 「全部候選都採用」顯示候選確認卡，按「確認執行」後走既有 resume。主場景同時有 HK$86,500／HK$80,000 金額衝突；全部選取後後端照常標示拆分與本筆金額不相符，沒有繞過金額檢查。
- 在一個有效 HK$86,500 拆分步驟輸入「設計部改五萬，業主三萬六千五」；確認卡原樣顯示 `50000` 和 `36500`，確認後回到責任拆分步驟，摘要顯示內部 50000、外部 36500。
- 「為什麼要送地盤經理審批」只增加問答氣泡，步驟不變；「確認」先顯示卡片，執行後進入草稿覆核；「亂打一句」返回澄清氣泡。
- 將 `sessionStorage` 中的請求狀態設為 in-flight 後刷新，頁面顯示中斷提示及查詢／新建按鈕；聊天輸入和傳送按鈕均停用。

真模型驗收仍未完成：以當前 OpenAI 模式載入合成主場景時，抽取請求回報 `Connection error.`，因此沒有把真模型 intent 結果記作通過，也未記錄模型名稱。完成真模型手動驗收時請回填上方清單及實際模型名稱；以上 Mock UI 記錄不可替代該驗收。此次本地 UI harness 不驗證 PDF 生成。

### Candidate ID 與 OA 模擬補丁驗證（2026-12-17）

使用本機瀏覽器、合成主場景、以樣本 ground-truth 回覆的 `SampleExtractor`，以及回傳固定意圖的 `FakeParser` 完成 UI harness；這只驗證前端及既有 API 串接，不代表真模型測試：

- 在抽取確認步輸入「全部採用」，助手列出 current_amount 的 HK$86,500 與 HK$80,000 兩個候選及各自的 candidate ID，沒有直接提交衝突候選。輸入 HK$86,500 的候選 ID 和 allocations 候選 ID 後，確認卡顯示要採用的欄位和值；確認後摘要使用本筆 HK$86,500。
- 輸入「設計部改五萬，業主三萬六千五」並確認，拆分摘要為內部 HK$50,000、外部 HK$36,500；確認拆分、輸入「批准草稿」並確認後，流程完成且 Mock OA 為 `pending`。
- 結果步輸入「模擬批核 main」收到「模擬批核或退回不需要選擇情境」中文提示，未出現英文參數錯誤。輸入「模擬批核」則先顯示確認卡；確認後 OA 狀態更新為 `approved`。
- 焦點自動測試：12 tests passed。全套自動測試：77 tests passed（詳見本次交付的實際執行記錄）。

本驗證不呼叫 OpenAI。真模型手動驗收仍如上所述尚未完成，不能以固定解析器或這些自動測試替代。
