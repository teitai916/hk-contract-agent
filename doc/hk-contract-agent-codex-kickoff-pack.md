# 香港勞務分判 AI 商務合約助手 — Codex 開工包

版本：v1.1（2026-12-16，取代 v1.0：補附件清單、OA payload 固定欄位、測試累積口徑）
用途：從零重建或接手續作的完整開工包。業務規則以《業務場景標準化文檔 v1.0》（hk-contract-agent-scenario-standard-v1.md）為準，本包只定工程編排、每階段交付和驗收。

附件清單（交 Codex 時必須連同本包一起給，缺一不可，否則做到一半要猜）：
1. hk-contract-agent-scenario-standard-v1.md（業務規則）
2. domestic-subcontract-template-generation-spec-v0.6.md（Particulars Item 1–37 字段映射、模板生成規則）
3. Standard_Form_of_Domestic_Sub-Contract__Draft_20130124.pdf（標準模板原件，階段 4 鎖定條文來源）
4. hk-contract-agent-stage3-synthetic-samples.md（合成樣本與 ground truth，階段 3/5 驗收）
5. hk-contract-agent-evidence-patch-v2-2026-12-16.md（後續補丁佇列第 1 項規格）

---

## 0. 開工前必讀

1. 先讀業務場景標準化文檔全文，規則不得自行更改；有疑問先問，不要猜。
2. 分工鐵律：LLM 只做抽取/整理；金額、責任映射、累計、門檻、模板條文全部確定性程式；關鍵節點人工確認。
3. 階段門控：每階段做完打包 ZIP 回傳，獨立重跑測試核對，通過才進下一階段。不得跳階段，不得一次做完五階段。
4. 規格凍結：每階段開工前規格版本凍結；中途修訂必須標明舊版作廢和改動章節，實現以最新版為準。
5. 交付清單（每階段 ZIP 必含）：源碼、tests/、requirements.txt（精確釘版）、README 更新。缺 requirements.txt 視為未交付。
6. 測試報告給實際輸出，不編造；fake client 測試不得冒充真模型驗證，真模型驗收另列手動清單。
7. API key 只放 .env，不進代碼、log、前端、ZIP；.env.example 只放佔位。
8. 金額一律 Decimal 字串，拒絕 float；時間戳、審計記錄齊全。
9. 測試累積口徑：下文各階段測試數是當時驗收記錄；從零按序重建時測試只增不減，後一階段總數不得低於前一階段（階段 4 的 47 是階段 3 補丁前數字，重建時應 ≥ 階段 3 的 53），五階段加後續補丁後基準 ≥65，證據驗真補丁 v2 再加 8 項。

## 1. 技術棧（釘版）

- Python 3.11+
- langgraph==1.3.3
- langgraph-checkpoint-sqlite==3.2.0
- fastapi==0.168.0
- httpx==0.29.0
- uvicorn==0.57.0
- openai（階段 3 起，釘實際解析版本）
- python-multipart、python-dotenv、pypdf、reportlab（相應階段起，釘版）
- pip 安裝，不 clone 框架源碼

## 2. 目錄結構

```text
contract_core/    確定性核心（編號、責任、金額、Particulars）
contract_flow/    LangGraph 流程、抽取、Mock OA、API、static/index.html
tests/            每階段測試累積，不刪舊測試
data/             SQLite（checkpoint、mock OA）、PDF 輸出、extraction-debug.log
.env.example / run.bat / README.md / requirements.txt
```

## 3. 階段 1 — 確定性核心

範圍：合約編號校驗（正則、類別/地盤一致）、責任映射與拆分（合計=總額、未知責任方拒絕、重複合併）、本筆/累計金額（只計已批准、累計總額分支、>50000 邊界、負金額、累計內部/外部）、Particulars 1–37 schema 與缺失清單、Item 17 獨立、四項預設值（用戶覆蓋後不標預設）。
不做：OA、LLM、PDF 版式、改寫條文。
驗收：16 測試全過，含剛好 50000 不觸發、80000 歷史 + (-30000) 本筆 = 50000 不觸發、None/空白視為缺失、float 明確拒絕。

## 4. 階段 2A — LangGraph 流程 + Markdown 草稿

流程：validate_case → preview_amounts → confirm_allocations（interrupt）→ calculate_amounts → assemble_particulars → render_markdown → review_draft（interrupt）→ END（2B 接 Mock OA）。
要求：edit 回 preview 重新確認且 draft_version+1；cancel 結束不建單；State 金額 Decimal 字串、thread_id=case_id；警告按版本不重複；Particulars 值與來源（user/document/default）分開記錄。
驗收：24 測試，含 edit 迴圈實測、負 variation、Item 18 與總額不一致警告不阻塞。

## 5. 階段 2B — Mock OA + API

範圍：MockOAAdapter（create_case 冪等鍵 case_id:v{draft_version}、get_status、simulate_decision、list_history 只回每單本筆金額防雙計）、SQLite 持久化、FastAPI 四端點（建立/resume/查詢/mock 決策）、發起人白名單權限、resume 限原發起人、請求模型 extra=forbid（客戶端 history/oa_*/case_id 回 422）、服務端生成 case_id、校驗失敗建立回 200 case_status=failed、mock 決策端點環境開關、錯誤碼 404/409/422、推送前刷新已批准歷史重算（累計變則重生草稿再覆核）。
OA payload 欄位固定（真 OA Adapter 沿用，不可自創鍵名）：`contract_number, initiator, current_total, current_internal, current_external, cumulative_total, cumulative_internal, cumulative_external, exceeds_threshold, draft_markdown, missing_items`（階段 4 起加 `pdf_filename, pdf_sha256`），金額全為字串 Decimal。
驗收：34 測試，含歷史鏈 80000+30000=110000 不雙計、冪等重推不重複建單、越權 403。

## 6. 階段 3 — 文件抽取

範圍：Extractor 接口 + MockExtractor + OpenAI 相容 Adapter（base_url/key/model 走 .env）；候選 schema 固定（服務端 candidate_id、field_key 44 白名單 enum、evidence/confidence）；證據摘錄驗真（原文子串）；衝突組預設不選；allocations 結構化候選；confirm resume 固定 decisions 格式（未知 candidate_id 422、未列出不生效）；上傳上限（單檔 10MB/總量 30MB/10 檔）；模型逾時 60s、429/5xx 重試 1 次；注入防護；抽取失敗降級手填；解析容錯（去 think/代碼塊、擷取首尾大括號、reasoning_content 回退、debug log 不含 key、json_object 重試）。
Prompt 要求：白名單明列、值只填原始值、allocations 陣列示例、currency 必填、同字段多值各出候選、quote 逐字複製。
驗收：53 測試，含合成樣本 ground truth、偽造證據丟棄、衝突組、未知 ID 422、上傳上限。合成樣本包見 hk-contract-agent-stage3-synthetic-samples.md。

## 7. 階段 4 — PDF 終稿

範圍：鎖定標準條文（模板 hash 版本鎖，不符拒絕）、封面/Particulars/Attestation/Appendix A 生成、頁眉合約編號、已填斜體、選項刪除線、缺失下劃線、DRAFT 水印（覆核前）/FINAL 無水印、檔名編號+版本、流程 approve→刷新→render_pdf→推 OA（payload 含 pdf_filename/sha256）、render 失敗不建單可重試、edit 重批版本+1 舊版保留、PDF 下載端點同權限、防路徑穿越、CJK 字型環境變量。
驗收：47 測試 + 樣本 PDF 目視（頁數、頁眉、中文不截斷不重疊）。

## 8. 階段 5 — 可跑版本 + Web UI

範圍：run.bat 一鍵啟動（venv+requirements+uvicorn，印本機 URL）、.env.example 齊全、單頁 UI（建立表單、多檔上傳、抽取確認含證據/信心/衝突、責任確認含金額摘要九格與地盤經理提示、草稿覆核、結果頁 Mock OA 模擬批准/退回、PDF 下載、合成場景一鍵載入、ground truth 對照報告）、無 key 降級 Mock 並明示、只綁 127.0.0.1、README（安裝/配置/啟動/試跑/常見錯誤）。
驗收：56+ 測試；全新 venv 按 README 啟動；Mock 全流程自動驗收；真模型手動清單（填 key→載入合成主場景→核對衝突/證據/對照報告→記錄模型名與結果），不得以 Mock 冒充真跑。

## 9. 後續補丁佇列（按序）

1. 證據驗真補丁 v2（規格已凍結：hk-contract-agent-evidence-patch-v2-2026-12-16.md）：丟棄留底、匹配分級、currency 推斷、零行中文提示；連跑 3 次合成場景判準。
2. 真致遠 OA Adapter：待公司 OA 資訊（版本/環境/流程模板/欄位/附件/狀態回調），接口不變替換 Mock。
3. 脫敏真實樣本校準、OCR、主數據對接、正式認證、Particulars 版式對齊。

## 10. 每階段回傳格式

```text
階段 X 完成
- 改動文件清單
- 測試實際輸出（Ran N tests / OK / skipped 原因）
- 與規格的偏差（如有，逐項說明）
- ZIP 文件名
```
