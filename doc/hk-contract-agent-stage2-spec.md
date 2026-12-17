# 香港勞務分判 AI 商務合約助手：階段 2 規格

> 前置：階段 1 已收貨（16 tests passed）
> 目標：用 LangGraph 跑通「輸入 → 校驗 → 人工確認 → Markdown 草稿 → Mock OA」完整流程
> 本階段不做：真致遠 OA、主數據對接、PDF 正式版式、LLM 文件抽取（階段 3）

## 1. 範圍切分

階段 2 分兩個里程碑，逐個驗收：

- **2A：LangGraph 流程 + Markdown 草稿**（無 LLM、無 OA）
- **2B：Mock OA + 狀態回寫 + 最小 API**

PDF 最終版、文件抽取 LLM、真 OA 分別留待階段 3/4，不要在本階段偷做。

## 2. Particulars Schema 補完

階段 1 只有 `dict[int, Any]`。階段 2 建立欄位定義表，每項包含：

```python
@dataclass(frozen=True)
class ParticularField:
    item: int            # 1-37
    name_zh: str         # 中文名稱
    name_en: str         # 英文名稱（按模板）
    value_type: str      # text / date / money / percent / choice / list
    source: str          # user / default / extracted / blank
```

- 37 項名稱以模板生成規格 v0.6 的 Item 表為準，不可自行改名。
- 草稿組裝結果要能輸出每項的「值 + 來源」，供 Markdown 標註和審計。
- Item 18 合約價如有填寫，必須與本筆金額（責任拆分總額）核對（v0.6 規則）：不一致寫入 warnings 並在覆核彈窗明示，不自動改數、不阻止生成。
- 順手修階段 1 小債：`summarize_allocations` 非 Decimal 拋 ValueError。

## 3. LangGraph State

```python
class ContractState(TypedDict):
    case_id: str
    initiator: str
    contract_number: str
    site_code: str
    subcontractor: str
    work_category: str                 # A/B/C，發起人確認
    pricing_contract_type: str | None  # Item 17，獨立
    current_amount: str                # Decimal 以字串存，避免序列化問題
    allocations: list[dict]            # [{party, amount(str)}]
    particulars_input: dict[str, Any]  # 用戶輸入，key 為 item 字串
    amount_summary: dict | None        # 本筆/累計 總額/內部/外部 + exceeds_threshold
    draft_markdown: str | None
    missing_items: list[int]
    errors: list[str]
    oa_case_id: str | None
    oa_status: str | None              # pending/approved/returned/cancelled
    case_status: str                   # running/cancelled/completed/failed
    draft_version: int                 # 每次 render_markdown +1；2B 冪等鍵用
    history: list[dict]                # 已批准歷史快照（2A 傳入；2B 由 Mock OA 查）
    audit: Annotated[list[dict], operator.add]   # 必須用 reducer，否則每節點覆寫
    warnings: Annotated[list[str], operator.add]
```

金額在 State 內一律字串，進出節點時轉 Decimal；禁止 float。

## 4. 節點與邊（2A）

```text
START
  -> validate_case          # D：編號格式、A/B/C 一致、地盤碼一致、核心欄位
  -> preview_amounts        # D：用 history 快照先算累計，供確認彈窗顯示
  -> confirm_allocations    # H：interrupt 彈窗確認責任拆分與金額
       ├─ confirm -> calculate_amounts
       └─ cancel  -> END（case_status=cancelled，寫審計）
  -> calculate_amounts      # D：確認後以最終拆分重算（階段1核心）
  -> assemble_particulars   # D：階段1核心 + schema，缺失清單、Item 18 一致性
  -> render_markdown        # D：生成覆核稿，draft_version +1
  -> review_draft           # H：interrupt 人工覆核
       ├─ approve -> push_mock_oa（2B）/ END（2A）
       ├─ edit    -> 回到 preview_amounts（帶修改值重算、再確認）
       └─ cancel  -> END（case_status=cancelled，寫審計）
```

- D = 確定性程式，H = 人工確認。2A 沒有 LLM 節點。
- `validate_case` 失敗：寫入 errors 直接 END，不進確認彈窗。
- 確認彈窗要顯示累計金額，所以確認前必須先 `preview_amounts`；確認後再 `calculate_amounts` 以最終拆分定版，兩次用同一階段 1 核心函數。
- 拆分合計不符時，`confirm_allocations` 在節點內迴圈再次 `interrupt`（帶差額），不可 END、不可當例外拋出；用戶修正後同一節點繼續。
- 每次 edit 重算金額和草稿，`draft_version` 遞增，audit 記錄第幾版。

## 5. Interrupt 彈窗內容

### confirm_allocations
顯示：合約編號、A/B/C、本筆金額（可負）、責任拆分表、內部/外部匯總、累計總額、是否 > HK$50,000。
用戶可：確認 / 修改拆分 / 取消。拆分合計不等於本筆金額時不可確認：節點再次 interrupt 顯示差額，等修正或取消，不結束流程。

### review_draft
顯示：Markdown 草稿、缺失清單（Item 編號+名稱）、warnings。
用戶可：批准推送 / 回去修改 / 取消。缺失非核心項不阻止批准，但彈窗要明示「以下項目留空，線下補填」。

Resume payload 格式固定：`{"action": "approve"|"edit"|"cancel", "allocations": [...], "particulars_input": {...}}`，edit 時只傳改動欄位。

## 6. Markdown 草稿格式

```markdown
# 分判商合約草稿（覆核稿）
合約編號：H123B0001
地盤：H123｜分判商：XXX｜類別：B 合約外工程
本筆金額：HK$80,000（外部 50,000／內部 30,000）
累計金額：HK$80,000（已批准歷史 0）｜>HK$50,000：是

## Particulars of Agreement
| Item | 項目 | 內容 | 來源 |
| 1 | ... | ... | 用戶輸入 |
| 25 | 正常工作時間 | 週一至週六 08:00–17:00 | 預設 |
| 17 | 計價類型 | （留空） | 缺失 |

## 缺失清單（線下補填）
- Item 17 計價類型
```

- 合約編號在標題區（對應 PDF 封面+頁眉的預演）。
- 金額格式：千分位、負數用 − 號、保留 2 位小數。
- 來源欄：用戶輸入／預設／缺失，階段 3 增加「文件抽取」。

## 7. Mock OA（2B）

```python
class MockOAAdapter:
    def create_case(self, payload: dict, idempotency_key: str) -> str: ...
    def get_status(self, oa_case_id: str) -> str: ...
    def simulate_decision(self, oa_case_id: str, decision: str) -> None: ...  # approved/returned/cancelled
```

- payload 含：合約編號、發起人、本筆/累計 總額/內部/外部、Markdown 草稿、缺失清單。
- 冪等：idempotency_key = f"{case_id}:v{draft_version}"，同一鍵重推不建新單；edit 出新版後是新鍵。
- 狀態回寫：approved 後，該個案金額進入「已批准歷史」，下一個同編號個案累計要包含它。
- 歷史查詢介面先用本地 JSON/SQLite 存 Mock 個案；真 OA 時換 Adapter，圖不改。

## 8. 最小 API（2B）

```text
POST /api/contract-cases                 建立個案並啟動圖，返回 case_id + 第一個 interrupt
POST /api/contract-cases/{id}/resume     提交確認/修改/取消，返回下一個 interrupt 或結果
GET  /api/contract-cases/{id}            查狀態、草稿、缺失清單、OA 狀態
POST /api/mock-oa/{oa_case_id}/decision  模擬 OA 批准/退回/取消（僅開發用）
```

- Checkpointer：SQLite，thread_id = case_id；重啟後可 resume 未完成個案。
- 權限先做最簡：請求帶 initiator，校驗在商務合約部名單（本地設定）內，否則 403。地盤經理不在名單，自然不可發起。

## 9. 驗收測試（先寫測試）

### 2A
1. 正常個案走完：validate → confirm(approve) → 草稿生成，金額/缺失正確。
2. 編號格式錯 / A/B/C 不一致 → errors 非空，不出現 interrupt。
3. 拆分合計不符 → confirm 階段拒絕，修正後可繼續。
4. 扣減個案：歷史 80,000 + 本筆 −30,000，草稿顯示累計 50,000、>50,000 為否。
5. review 選 edit 改金額 → 重算並生成新版草稿，audit 有兩版記錄。
6. review 選 cancel → 結束且不推送，狀態 cancelled。
7. 缺失清單含 Item 17、不含預設項 25/26/30/35。
8. 中斷後用同一 thread_id resume，狀態不丟失。
9. Item 18 金額與本筆金額不一致 → warnings 有記錄、草稿照常生成；一致或留空 → 無此 warning。
10. confirm 彈窗顯示的累計金額與最終草稿累計一致（preview 與定版同源）。

### 2B
11. approve 後 Mock OA 建單，payload 金額與草稿一致。
12. 同一 idempotency_key 重推不建第二單。
13. Mock 批准後，新同編號個案累計包含已批准金額；退回/取消不包含。
14. 非商務合約部 initiator 建案 → 403。
15. API 全流程：create → resume(confirm) → resume(approve) → GET 查到 oa_case_id。

## 10. 給 Codex / Claude Code 的開工提示（2A 先行）

```text
按階段2規格實現 2A。先寫第9節 2A 全部測試並確認失敗，再寫最小實現。
依賴：langgraph（釘版本，Python 3.11+）、langgraph-checkpoint-sqlite；其餘用標準庫。
複用階段1 contract_core，不要重寫金額/責任/Particulars 規則；順手修 summarize_allocations 的 Decimal 校驗。
State 金額用字串存 Decimal；節點只做規格寫明的事，不引入 LLM、FastAPI、PDF。
interrupt 的 payload/resume 格式嚴格按第5節。遇到規格未定先停下來列出，不要猜。
完成後給我：檔案清單、測試命令、實際測試輸出，不要編造。
```
