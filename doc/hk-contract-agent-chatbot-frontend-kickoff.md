# Chatbot 前端開工提示 v1.2（給 Codex，取代 v1.1）

v1.2 修訂（對照 aab1a750 代碼逐行核對後補正，範圍不變、後端仍零改動）：(1) allocation_mismatch 畫面本筆金額必須唯讀——後端該分支只讀 allocations、忽略 current_amount，只改金額會死循環；修正拆分後會回到 confirm_allocations 再確認一次，不是直接前進。(2) confirm_allocations 改值送 edit 後同樣回到 confirm_allocations 重新預覽再確認；只有未改值的 confirm 一次點擊前進。(3) 草稿覆核 approve 後若歷史累計有變，後端會再回 review_draft，必須按 interrupt.type 渲染、不要按固定步驟序號假設下一步。(4) GET 個案不回 interrupt，頁面刷新靠 sessionStorage 保存 case_id/initiator/最後回應還原，並加「新建個案」清除。v1.1 作廢；若 v1.1 已交出，把本版差異作補充提示補發即可，不用重做。
v1.1 修訂：對照現有 aab1a750 代碼補齊 interrupt 類型與 resume payload、候選結構化值的 JSON 編輯、草稿 Particulars 編輯、allocation_mismatch 迴圈、pdf_failed 重試、demo-config 模式提示、Ground Truth 僅合成場景、責任方固定清單、HTML 轉義與全按鈕防重複提交。v1.0 作廢。

在現有香港勞務分判 AI 商務合約助手上新增 chatbot 式前端。後端零改動：不改 LangGraph 流程、業務規則、API 和現有測試；只新增一個聊天頁面調用現有 API。現有 Web 版 index.html 保留，兩種介面共用後端。

## 範圍

新增 `contract_flow/static/chat.html`，FastAPI 加一個靜態路由 `GET /chat` 返回該頁（這是唯一允許的後端改動，如現有靜態掛載已可直接訪問則不改後端）。單頁、無前端框架、無外部 CDN，與 index.html 相同技術約束。

## 交互設計（按鈕 + 結構化輸入，不做自由意圖解析）

對話區氣泡流，底部輸入區隨當前步驟切換控件。每個 LangGraph interrupt 渲染為助手氣泡 + 操作按鈕，用戶操作調現有 resume API，返回的下一個 interrupt 繼續渲染。

1. 開場：助手問發起人（下拉，數據來自 GET /api/initiators；名單為空時顯示「請先在 .env 設定 CONTRACT_DEPT_INITIATORS，然後重啟服務」並停在此步）。選定後調 GET /api/demo-config?initiator=…，以系統氣泡顯示模式：runtime_mode=openai 為真模型（文件文字會送交模型）、mock 為合成候選不呼叫真模型；mock_oa_decisions_enabled 決定第 5 步是否顯示模擬批核/退回。然後逐項收集：唯一合約編號（文字輸入，即時格式提示：`^[HM][A-Z0-9]{3}[ABC][0-9]{4}$`，例 H123B0007；前 4 字為地盤代碼、第 5 字為工程類別，輸入後自動帶出地盤代碼與類別供核對）、地盤代碼、分判商、工程類別（A/B/C 三按鈕）、本筆金額（Decimal 字串）、責任拆分（可增刪行：責任方下拉只限固定七方——外部：業主、總包；內部：工程部、採購部、設計部、工廠、分判商——加金額）。提供「上傳文件並抽取」（文件選擇控件，PDF/TXT/MD/EML，最多 10 檔，走 POST /api/contract-cases/documents，欄位名與 Web 版 FormData 一致）「載入合成主場景」「載入扣減場景」（POST /api/contract-cases/synthetic-sample，scenario=main/deduction）「手填建立」（POST /api/contract-cases）按鈕。合成場景只需已選發起人即可載入，不要求先填表單；手填/上傳在必填欄位未齊時前端先提示、不發請求。抽取是同步請求、真模型可達約 2 分鐘，前端不設短逾時，等待期間禁用全部操作按鈕。
2. 抽取確認（interrupt.type=confirm_extraction）：每個候選一張卡片氣泡——field_key、值（可編輯輸入框，初始值為 JSON.stringify(value)；提交時先 JSON.parse，失敗才按純文字，這樣 allocations 等結構化候選不被壓成字串）、信心度、證據摘錄與 doc_id（evidence 是陣列，可多條，逐條顯示 quote 與 doc_id）、衝突（conflict）/preflight_warning/unknown_responsibility 標記、勾選框（按 default_selected 預選，衝突組預設不選）。extraction_error 存在時顯示原文並提示可手填。底部按鈕：確認勾選候選（POST resume，payload {initiator, action:'accept', decisions:[{candidate_id, action:'accept'|'edit', edited_value?}]}，值改過才用 edit）/ 略過抽取手動繼續（action:'continue'）/ 取消（action:'cancel'）。「生成 Ground Truth 對照報告」按鈕只在合成場景（建立回應含 scenario）顯示，調 GET …/extraction-report?initiator=…，確認候選前生成，報告以氣泡顯示；非合成場景不要顯示（後端會回 422）。
3. 責任拆分確認（interrupt.type=confirm_allocations 或 allocation_mismatch，兩者同一畫面，後者另顯示 interrupt.error 原文）：助手氣泡顯示金額摘要九格（本筆/歷史已批准/累計 × 總額/內部/外部，數據來自 interrupt.amount_summary，前端不重算；amount_summary.preview_error 存在時一併顯示原文）、每行拆分標 internal/external、site_manager_approval_required 為真時顯示「累計金額超過HK$50,000且含內部責任，OA內需送地盤經理審批」提示。confirm_allocations 畫面本筆金額與拆分行可編輯增刪（責任方同第 1 步固定七方）；按鈕：確認拆分（payload {initiator, action: 有改動?'edit':'confirm', current_amount, allocations:[{party,amount}]}）/ 取消（action:'cancel'）。注意後端行為：未改值 confirm 一次點擊直接前進草稿覆核；有改值送 edit 後後端重新預覽並再回 confirm_allocations，必須再按一次確認才前進，前端按返回的 interrupt 重新渲染本步，不要自行跳步。allocation_mismatch 畫面本筆金額唯讀（後端該分支忽略 current_amount，只改金額不會生效），只准改拆分行，送 {action:'edit', allocations}（不要送 confirm）；後端隨後回 confirm_allocations，再確認一次才前進。
4. 草稿覆核（interrupt.type=review_draft）：助手氣泡顯示 draft_markdown 全文（摺疊或捲動區）、金額摘要九格與審批提示、missing_items 待補清單、警告；DRAFT PDF 下載按鈕（GET …/pdf?initiator=…&version=draft，僅 pdf_draft_filename 存在時）。可編輯區與 Web 版一致：本筆金額、責任拆分行、Particulars JSON（textarea，key 為 Item 數字，初始 particulars_input，提交前驗證為 JSON object）。按鈕：覆核批准（action:'approve'）/ 修改後重新確認（action:'edit'，payload 帶 current_amount、allocations、particulars_input）/ 取消（action:'cancel'）。edit 後後端回到責任拆分確認重新走金額確認；approve 後若推送前歷史累計有變，後端會再回 review_draft（金額摘要已更新），前端一律按每次回應的 interrupt.type 渲染，不要假設 approve 必到結果步。
5. 結果：助手氣泡回報 Mock OA 編號、oa_status、PDF 檔名，DRAFT/FINAL 下載按鈕（version=draft/final）；模擬批核/模擬退回只在 demo-config 的 mock_oa_decisions_enabled 為真且 oa_status='pending' 時顯示（POST /api/mock-oa/{oa_case_id}/decision，{decision:'approved'|'returned'}），操作後以 GET …/contract-cases/{case_id}?initiator=… 刷新狀態氣泡。case_status='pdf_failed' 時顯示 pdf_error 原文和「重試 PDF」按鈕（resume action:'retry_pdf'）；cancelled/failed 顯示終止狀態氣泡，不再顯示操作按鈕。
6. 全程：頂部顯示個案編號和狀態，並提供「新建個案」按鈕（清除當前對話與保存狀態，回到開場）。每次 API 回應後把 case_id、initiator 與最後回應存入 sessionStorage，頁面刷新時還原對話與當前步驟（GET 個案端點不回 interrupt，不能靠它重建步驟）；還原後 resume 仍走原 case_id。警告（注入、丟棄、衝突）以系統氣泡顯示原文；錯誤以紅色氣泡顯示後端錯誤文字，不吞錯；抽取等待時顯示「抽取中…」狀態氣泡，完成後替換。所有 resume/建立/決策按鈕點擊後即禁用防重複提交，失敗顯示錯誤並恢復可用（不只確認拆分）。所有後端與文件來源文字（證據摘錄、候選值、警告、draft_markdown、錯誤）插入 DOM 前必須 HTML 轉義，文件內容視為不可信數據。

## 約束

- 不改任何業務規則、金額計算、權限邏輯；所有數字來自 API 返回。
- 不新增後端端點（/chat 靜態路由除外）；不改現有 API 契約。
- 發起人選擇不是登入，頁面保留與 Web 版相同的安全邊界提示；只綁 127.0.0.1。
- API key 不進前端。

## 驗收

1. 現有全部測試仍通過（基準 ≥65，2 字型跳過可接受），給實際輸出。
2. 新增冒煙測試：GET /chat 返回 200 且含對話容器；如有前端邏輯測試框架則補，否則在 README 加手動驗收清單。
3. 手動驗收清單（寫入 README）：載入合成主場景 → 候選卡片（含一個結構化候選改值）→ 對照報告 → 確認候選 → 金額摘要與提示 → 未改值確認拆分一次點擊前進 → 草稿覆核改 Particulars 後重新確認（經責任拆分確認再回覆核）→ 覆核批准 → Mock OA → 模擬批核；另開一個案驗證改拆分令總額不符觸發 allocation_mismatch（金額唯讀）→ 改拆分行送 edit → 回 confirm_allocations 再確認前進；中途刷新頁面一次，確認對話與步驟還原。每步截圖或文字記錄。
4. 交付 ZIP 含源碼、tests/、requirements.txt（釘版不變）、README 更新；回傳時列明改動檔案、實際測試輸出、手動驗收結果，不要編造。

完成後打包 ZIP 並給實際測試輸出，不要編造。
