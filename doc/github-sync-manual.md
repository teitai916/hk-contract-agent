# GitHub 同步操作手冊（香港分判合約助手）

> 適用專案：`E:\work\AI\langgraph`
> 撰寫日期：2026-12-17
> 環境：Windows + Git Bash、Git 2.55.0、未安裝 GitHub CLI（`gh`）
> 手冊內所有指令均為 Git Bash 語法，在專案根目錄執行。

---

## 0. 現況盤點（已實測，請先對照）

推送前必須先理解現況。以下為實際掃描結果：

| 項目 | 現況 | 影響 |
| --- | --- | --- |
| Git 倉庫 | **尚未初始化**（根目錄無 `.git`） | 首次推送等於建立完整歷史，務必一次做對 |
| `.gitignore` | 已存在，但**不完整** | 會誤把合約 PDF、zip、sqlite 推上去 |
| `langgraph-code/` | **內含獨立 `.git`**（527MB，remote 指向 `langchain-ai/langgraph`） | `git add .` 會變成「內嵌倉庫」陷阱 |
| `.env` | 含**真實 API key**（`OPENAI_API_KEY`，51 字元）與 `OPENAI_BASE_URL=https://aihubmix.com` | 絕不可提交；已在 `.gitignore` 內 |
| `.env.example` | 鍵與 `.env` 完全一致、值為空或示範值 | 可安全提交 |
| `requirements.txt` | 含 **UTF-8 BOM**、行尾混用 LF/CRLF | 實測 pip 可正常解析，屬建議修正項 |
| `run.bat` | 換行為 **純 LF**（無 CRLF），無 BOM | 低風險（無 `goto`/label），建議正規化 |
| 根目錄 PDF | `H123B0001-v1-final.pdf` 4.3MB + 標準分判合約範本 1.1MB | 前者為生成合約（敏感），後者為執行必需 |
| zip 檔 | 3 個共 3.9MB，內含 `.env.example` 與合約 PDF | 不應提交 |
| `data/` | 46MB，含 checkpoint/WAL/mock OA sqlite 與 38MB 生成 PDF | 已被 `.gitignore` 覆蓋，但需複核 |
| 程式碼內機密 | 掃描 `sk-*`、硬編碼 key、真實電郵：**無發現** | 可放心提交 |
| 測試框架 | `unittest`（非 pytest），無 `conftest.py` | 與 README 指令一致 |

---

## 1. 決定倉庫範圍與可見性

**目的**：在建立遠端倉庫前先定調，避免事後要改可見性或重寫歷史。

**建議**：
- 設為 **Private**。專案涉及合約流程、金額與責任拆分，即使目前只含合成樣本，日後極可能放入真實合約文字。
- 倉庫名稱建議 `hk-contract-agent`（與 `doc/` 內文件命名一致）。
- 不要把 `langgraph-code/`（上游 LangGraph 原始碼）放進本倉庫，它是參考資料，不是你的產品。

**注意**：GitHub 免費帳號可建立無限 Private 倉庫，無需付費。

**檢查方式**：建立前先確認 GitHub 帳號已登入，且 `git config --global user.name` / `user.email` 為你希望公開顯示的身分（見第 8 步）。

---

## 2. 準備遠端倉庫

**目的**：先有空的遠端倉庫，本地才能掛載 remote。

**操作**（網頁）：
1. 開啟 <https://github.com/new>
2. Repository name：`hk-contract-agent`
3. Description：`香港分判合約助手（本機示範）`
4. Visibility：**Private**
5. **不要勾選**「Add a README file」、「Add .gitignore」、「Choose a license」
   - 原因：本地已有 `README.md` 與 `.gitignore`。若遠端先建 README，首次推送會出現 `rejected (fetch first)`，需額外處理。
6. 建立後複製 HTTPS URL，形如 `https://github.com/<你的帳號>/hk-contract-agent.git`

**注意**：HTTPS 比 SSH 簡單；若之後想改 SSH，隨時可用 `git remote set-url` 切換，不影響歷史。

**檢查方式**：遠端倉庫頁面應顯示「Quick setup — get started by creating a file or cloning this repository」，且無任何檔案。

---

## 3. 處理 `.env` 敏感資訊

**目的**：確保金鑰永不進入 Git 歷史。Git 一旦提交過，事後刪檔也救不回（需重寫歷史 + 輪換金鑰）。

**操作**：
1. 確認 `.env` 在 `.gitignore` 內（目前已在）。
2. 確認 `.env.example` 內所有機密欄位為空值。實測鍵集合與 `.env` 完全相同，可直接提交作為範本。
3. 提交前執行機密掃描：

```bash
# 應只列出 .env 本身（代表被忽略），不應出現在待提交清單
git status --porcelain | grep -i "^\?\?.*\.env$" || echo "OK: .env 未被追蹤"

# 掃描待提交內容是否含金鑰樣式
git diff --cached --name-only | xargs -r grep -nE "sk-[A-Za-z0-9]{16,}|OPENAI_API_KEY\s*=\s*\S+" || echo "OK: 無金鑰"
```

4. **金鑰輪換判斷**：若 `.env` 曾經以任何形式離開本機（截圖、貼到聊天、上傳雲端硬碟），請到 aihubmix 後台重發一組新 key。目前 `.env` 僅存在本機且未初始化 Git，風險低，但輪換成本極小。

**注意**：`data/extraction-debug.log` 會記錄合約文字（README 已說明 key 會遮蔽），必須保持忽略。

**檢查方式**：`git check-ignore -v .env` 應輸出 `.gitignore:<行號>:.env  .env`。

---

## 4. 補完 `.gitignore`（關鍵步驟）

**目的**：現有 `.gitignore` 只擋了 `.env`、`.venv/`、`__pycache__/`、`data/` 下的 sqlite/pdf/log，**漏掉**根目錄 PDF、三個 zip、根目錄 sqlite、`.vscode/` 與 `langgraph-code/`。

**操作**：在 `.gitignore` 末尾追加以下內容（保留原有規則）：

```gitignore
# ---- 以下為 2026-12-17 追加 ----

# 上游 LangGraph 原始碼（含獨立 .git，543MB），屬參考資料不納入本倉庫
/langgraph-code/

# 編輯器與工具設定（含 MCP 端點設定，屬本機環境）
.vscode/
.idea/

# 打包產物
*.zip
*.7z
*.tar.gz

# 生成的合約 PDF（可能含合約文字與金額，敏感）
/H123B0001-*.pdf
/data/pdfs/
*.pdf
# 例外：執行必需的範本 PDF（若決定提交，見第 6 步）
!/Standard Form of Domestic Sub-Contract (Draft 20130124).pdf

# 根目錄 sqlite（現行規則只擋 data/*.sqlite，漏了這顆）
/contract_cases.sqlite
*.sqlite
*.sqlite-shm
*.sqlite-wal

# 執行期產物
*.log
.env
.env.*
!.env.example

# 系統雜項
Thumbs.db
Desktop.ini
.DS_Store
```

**注意**：
- `*.pdf` 加上 `!` 例外那一行是為了讓範本 PDF 可以提交。**順序有意義**：先整體忽略，再逐條豁免。
- 若你決定**不提交**範本 PDF（見第 6 步的版權考量），把 `!` 那一行刪掉即可。
- 不要用 `git add -f` 強制加入任何被忽略的檔案。

**檢查方式**：

```bash
git check-ignore -v langgraph-code/ .vscode/ contract_cases.sqlite \
  hk-contract-agent-stage5.zip H123B0001-v1-final.pdf data/pdfs/
# 每一項都應輸出一條匹配規則
git check-ignore -v ".env.example"
# 應無輸出（代表未被忽略，會被提交）
```

---

## 5. 處理 `langgraph-code/` 內嵌倉庫

**目的**：避免 Git 把上游 repo 當成「內嵌倉庫」加入，產生一個指向他人 commit 的 gitlink，別人 clone 後會得到空目錄。

**操作**：第 4 步的 `/langgraph-code/` 已足以排除。**不要**改用 `git submodule add`——那會把 543MB 的上游歷史綁進你的專案，且你並未修改上游程式碼。

**注意**：`.gitignore` 排除後，該目錄仍留在本機可正常閱讀，只是不進版本庫。

**檢查方式**：

```bash
git status --porcelain | grep langgraph-code || echo "OK: 未被追蹤"
```

若出現 `warning: adding embedded git repository`，代表 `.gitignore` 沒生效，立刻停止 `add` 並回第 4 步。

---

## 6. 大型檔案與二進位決策

**目的**：GitHub 單檔上限 100MB、單次推送上限約 2GB，且二進位檔每次修改都會讓倉庫體積永久增長。

逐項決策：

| 檔案 | 大小 | 建議 | 理由 |
| --- | --- | --- | --- |
| `H123B0001-v1-final.pdf` | 4.3MB | **不提交** | 生成的合約 PDF，含合約條文與金額 |
| `Standard Form of Domestic Sub-Contract (Draft 20130124).pdf` | 1.1MB | **二選一**（見下） | `.env` 的 `CONTRACT_TEMPLATE_PDF` 指向它，缺了無法產出 PDF |
| `data/pdfs/*.pdf` | 38MB | 不提交 | 生成產物，已忽略 |
| `data/*.sqlite*` | 7MB+ | 不提交 | 執行期狀態，已忽略 |
| `doc/hk-contract-agent-chat-test-report-2026-12-17.pdf` | 1.2MB | **建議提交** | 測試報告屬文件資產；先開啟確認內無真實合約文字或金鑰 |
| 三個 `.zip` | 3.9MB | 不提交 | 內含 `.env.example` 與合約 PDF，且屬打包產物 |
| `langgraph-code/` | 543MB | 不提交 | 上游原始碼 |

**範本 PDF 的決策**：
- **選項 A（提交）**：優點是 clone 下來即可執行。前提是你確認該 2013 年標準分判合約範本可合法再散布（它是業界標準表格，通常可內部使用，但若倉庫日後轉公開需自行確認）。
- **選項 B（不提交）**：在 README 增設「執行前請自行取得範本 PDF 並置於專案根目錄」說明。倉庫更乾淨，但他人無法直接跑。

若選 B，請在 README「啟動」章節第 2 點補一句，並把 `.gitignore` 的 `!` 例外行刪除。

**檢查方式**：提交前 `git status --porcelain` 不應出現任何 `.pdf`（除你刻意保留的）、`.zip`、`.sqlite`。

---

## 7. 檢查 `requirements.txt`

**目的**：確保他人 clone 後能重現相同環境。

**現況**：
- 10 個套件全部釘選版本（`==`），無浮動版本，良好。
- 實測 `pip install --dry-run -r requirements.txt` 可正常解析全部 10 項，**BOM 不影響 pip**。
- 檔案開頭有 UTF-8 BOM（`EF BB BF`），結尾行尾混用 LF 與 CRLF。
- 測試用 `unittest`，未列 pytest，正確（無需補）。

**建議操作**（非阻塞，但可消除跨平台隱患）：

```bash
# 移除 BOM 並統一為 LF
python -c "
from pathlib import Path
p = Path('requirements.txt')
b = p.read_bytes()
if b.startswith(b'\xef\xbb\xbf'):
    b = b[3:]
b = b.replace(b'\r\n', b'\n')
p.write_bytes(b)
print('requirements.txt 已正規化')
"
```

**注意**：
- 移除 BOM 後請重新跑一次 `pip install --dry-run -r requirements.txt` 確認無誤。
- 內容本身**不要改動版本號**——那些是已驗證可用的釘版。
- 若日後新增依賴（例如真的引入 pytest），記得同步更新。

**檢查方式**：
```bash
head -c 3 requirements.txt | od -An -tx1   # 應為 6c 61 6e（'lan'），不再有 efbbbf
```

---

## 8. 檢查 `run.bat`

**目的**：確保 Windows 使用者雙擊即可啟動，且不洩漏環境。

**現況**：
- 邏輯正確：`cd /d "%~dp0"` 鎖定腳本目錄 → 檢查 `.venv` → 建立 venv → 安裝釘版 requirements → 以 `127.0.0.1:8000` 啟動 Uvicorn。
- 每一步都有 `if errorlevel 1 exit /b`，失敗即中止，不會帶著壞環境繼續。
- **無 BOM**（正確，BOM 會讓 cmd 解析失敗）。
- 換行為**純 LF**。此腳本不含 `goto` 或 label，LF 在 cmd 下可正常執行，屬低風險；但 CRLF 是 Windows 批次檔的慣例，建議正規化。
- 未硬編碼任何路徑或金鑰，可安全提交。

**建議操作**：

```bash
# 轉為 CRLF（Windows 批次檔慣例）
python -c "
from pathlib import Path
p = Path('run.bat')
b = p.read_bytes().replace(b'\r\n', b'\n').replace(b'\n', b'\r\n')
p.write_bytes(b)
print('run.bat 已轉為 CRLF')
"
```

**注意**：轉換後請實際雙擊 `run.bat` 跑一次，確認服務正常啟動（開 <http://127.0.0.1:8000/>）。

**檢查方式**：`od -c run.bat | head -3` 應看到 `@   e   c   h   o       o   f   f  \r  \n`。

---

## 9. 初始化本地倉庫與基本設定

**目的**：建立 Git 倉庫並確認提交身分。

**操作**：

```bash
cd /e/work/AI/langgraph

# 初始化（明確指定主分支名為 main，避免 master/main 混用）
git init -b main

# 確認全域身分（目前為 teitai916 / zhengduowei@gmail.com）
git config --global user.name
git config --global user.email

# 若想改用 GitHub 隱私信箱（避免真實 Gmail 曝光在 commit 歷史）
# 先到 GitHub Settings > Emails 開啟 "Keep my email addresses private"，取得 <id>+<帳號>@users.noreply.github.com
# git config --global user.email "<id>+<帳號>@users.noreply.github.com"

# Windows 建議：讓 Git 自動處理換行（提交時轉 LF，checkout 時轉 CRLF）
git config --global core.autocrlf true
```

**注意**：
- 提交身分會永久寫入每個 commit。**推送前**改都還來得及，推送後改只影響新 commit。
- `core.autocrlf true` 可避免第 7、8 步的換行議題反覆出現。

**檢查方式**：`git status` 應顯示 `On branch main` 且 `No commits yet`。

---

## 10. 首次加入前的預演（最重要的一步）

**目的**：在真正 `git add` 前看清「到底會提交什麼」，這是避免誤推機密與大檔的最後一道閘門。

**操作**：

```bash
# 1) 先看整體狀態（含未追蹤與被忽略）
git status

# 2) 預演加入（-n = dry-run，只顯示不執行）
git add -A -n

# 3) 檢查被忽略的項目是否都合理
git status --ignored --short | head -40
```

**逐項核對清單**（`git add -A -n` 的輸出**不應**出現以下任何一項）：

- ❌ `.env`
- ❌ `langgraph-code/`（任何路徑）
- ❌ `.venv/`、`.vscode/`
- ❌ `*.zip`
- ❌ `H123B0001-*.pdf`、`data/pdfs/`
- ❌ `*.sqlite`、`*.sqlite-wal`、`*.sqlite-shm`
- ❌ `*.log`
- ❌ `__pycache__/`

**應該**出現的項目：
- ✅ `contract_core/*.py`、`contract_flow/*.py`、`contract_flow/static/*.html`
- ✅ `tests/*.py`、`tests/fixtures/**`
- ✅ `README.md`、`requirements.txt`、`run.bat`、`.gitignore`、`.env.example`
- ✅ `doc/*.md`（與 `doc/*.pdf` 若你決定提交測試報告）
- ✅ 根目錄 `*.md` 規格文件

**注意**：若清單有誤，**不要**用 `git add -f` 硬加，回第 4 步修 `.gitignore` 後重新預演。

---

## 11. 提交

**目的**：建立第一個 commit。

**操作**：

```bash
# 正式加入
git add -A

# 再次確認暫存區（這是最後機會）
git status --short
git diff --cached --stat | tail -5

# 機密最終掃描
git diff --cached | grep -nE "sk-[A-Za-z0-9]{16,}|aihubmix\.com|OPENAI_API_KEY\s*=\s*\S+" \
  && echo "!!! 發現疑似機密，請立即 git reset 並處理 !!!" \
  || echo "OK: 暫存區無機密"

# 提交
git commit -m "chore: 初始化香港分判合約助手專案

- contract_core: 合約編號、金額、責任拆分、Particulars 邏輯
- contract_flow: LangGraph 流程、抽取、PDF 渲染、FastAPI、聊天介面
- tests: 階段 1–5 單元測試與合成樣本夾具
- doc: 情境標準、規格書與測試報告
- 忽略 .env、SQLite、生成 PDF 與上游 langgraph 原始碼"
```

**注意**：
- 若掃描發現機密，執行 `git reset` 取消暫存（**不要**用 `git reset --hard`，那會丟失工作檔案），處理後重新來。
- 首次 commit 訊息建議用 `chore:` 前綴，說明這是初始化。

**檢查方式**：`git log --oneline -1` 應顯示你的 commit；`git show --stat HEAD | tail -20` 可複核檔案清單。

---

## 12. 關聯遠端並推送

**目的**：把本地 main 推上 GitHub。

**操作**：

```bash
# 掛載 remote（把 <你的帳號> 換成實際值）
git remote add origin https://github.com/<你的帳號>/hk-contract-agent.git

# 確認
git remote -v

# 首次推送並設定上游追蹤
git push -u origin main
```

**注意**：
- 推送時會跳出 GitHub 登入視窗（Git Credential Manager）。選「Sign in with your browser」最省事。
- 若出現 `remote: Repository not found`，通常是帳號名打錯，或該倉庫權限不足。
- 若出現 `rejected (fetch first)`，代表遠端已有你沒有的 commit（建立時勾了 README）。處理方式見第 14 節。

**檢查方式**：`git status` 應顯示 `Your branch is up to date with 'origin/main'`。

---

## 13. 推送後驗證

**目的**：確認遠端內容正確、乾淨，且真的能被别人 clone 下來跑。

**操作**：

```bash
# 1) 遠端分支與 commit 是否一致
git ls-remote origin
git rev-parse HEAD
# 兩者的 main 雜湊應相同

# 2) 遠端檔案清單複核（不應有機密/大檔）
git ls-tree -r --name-only origin/main

# 3) 關鍵：clone 到暫存目錄實測（最能驗證 .gitignore 是否正確）
cd /tmp
git clone https://github.com/<你的帳號>/hk-contract-agent.git verify-clone
cd verify-clone

# 確認敏感檔案沒被推上去
ls -la
test ! -e .env && echo "OK: .env 未上傳"
test ! -d langgraph-code && echo "OK: langgraph-code 未上傳"
test ! -d data/pdfs && echo "OK: 生成 PDF 未上傳"

# 4) 檢查體積
du -sh .git

# 5) 實際安裝並跑測試（完整重現驗證）
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
.venv/Scripts/python.exe -m unittest discover -s tests
```

**注意**：
- 第 5 步的測試若失敗，先看是否為範本 PDF 或 Windows 字型路徑（`C:/Windows/Fonts/simsun.ttc`）缺失所致——這是環境差異，不是同步問題。
- 驗證完成後可刪除 `/tmp/verify-clone`。

**檢查方式**：GitHub 網頁上打開倉庫，確認檔案清單與你預期一致、commit 數為 1、且沒有 `.env`。

---

## 14. 常見問題排查

### Q1. `git push` 報 `rejected (fetch first)`
遠端有你沒有的 commit（建立倉庫時勾了 README）。
```bash
git pull --rebase origin main   # 保留你的 commit，把遠端 README 疊在下面
git push -u origin main
```
若你想讓遠端內容完全以本地為準（會覆蓋遠端 README）：
```bash
git push -u origin main --force-with-lease
```
**注意**：`--force-with-lease` 比 `--force` 安全，但首次推送後若已有他人協作請避免使用。

### Q2. 不小心把 `.env` 或 API key 推上去了
```bash
# 1) 立刻到 aihubmix 後台輪換金鑰（這是唯一真正有效的補救）
# 2) 從歷史移除
git rm --cached .env
git commit -m "fix: 移除誤提交的 .env"
# 3) 推送後，歷史仍含舊 key，必須重寫：
pip install git-filter-repo
git filter-repo --invert-paths --path .env
git push origin --force --all
```
**注意**：GitHub 的快取與搜尋索引可能已留存該 key，即使重寫歷史也應視為已洩漏，**務必輪換金鑰**。

### Q3. `warning: adding embedded git repository`
`langgraph-code/` 沒被忽略。回第 4 步確認 `/langgraph-code/` 在 `.gitignore`，然後：
```bash
git rm -r --cached langgraph-code
```

### Q4. 推送被拒：`File exceeds 100 MB`
```bash
# 找出大檔
git ls-tree -r -l HEAD | sort -k4 -n -r | head
```
通常是把 `langgraph-code/.git` 或 `data/` 推了進去。修正 `.gitignore` 後重置：
```bash
git reset --soft HEAD~1   # 回到上一個 commit，保留檔案
# 修好 .gitignore 後重新 add / commit
```

### Q5. `fatal: detected dubious ownership`
```bash
git config --global --add safe.directory E:/work/AI/langgraph
```

### Q6. 換行導致整檔 diff（`^M` 滿天飛）
```bash
git config --global core.autocrlf true
git rm --cached -r .
git reset --hard
```
**注意**：`git reset --hard` 會丟棄未提交變更，執行前確認工作區乾淨。

### Q7. 認證失敗 / 一直要求輸入密碼
GitHub 已停用密碼認證。改用瀏覽器登入或 PAT：
```bash
git config --global credential.helper manager
```
或在 GitHub Settings > Developer settings > Personal access tokens 產生 token（勾 `repo`），推送時密碼欄貼 token。

### Q8. `git status` 顯示 `data/pdfs` 被追蹤但我以為已忽略
`.gitignore` 對**已追蹤**檔案無效。移除追蹤：
```bash
git rm -r --cached data/pdfs
git commit -m "chore: 取消追蹤生成的合約 PDF"
```

### Q9. 想把 zip 或大 PDF 長期納管
用 Git LFS（需先安裝 `git-lfs`）：
```bash
git lfs install
git lfs track "*.pdf"
git add .gitattributes
```
**注意**：LFS 有免費額度（1GB 儲存 / 1GB 月流量），Private 倉庫超額需付費。對本專案而言，直接忽略更簡單。

---

## 15. 日常同步流程（推送後的日常）

```bash
cd /e/work/AI/langgraph

git status                    # 看變更
git add -A                    # 加入（.gitignore 會自動擋掉敏感檔）
git status --short            # 複核
git commit -m "feat: <說明>"
git push
```

**每次提交前的三分鐘檢查**：
1. `git status --short` 有沒有出現 `.env`、`.sqlite`、`.pdf`、`.zip`？
2. `git diff --cached | grep -iE "sk-|api_key"` 有沒有金鑰？
3. commit 訊息是否說清「改了什麼、為什麼」？

**建議**：在 README 補一節「貢獻前請確認未提交 `.env`、SQLite 與生成 PDF」，讓未來的協作者也守同一條線。

---

## 附錄：檔案處置速查表

| 路徑 | 提交？ | 理由 |
| --- | --- | --- |
| `contract_core/` | ✅ | 核心業務邏輯 |
| `contract_flow/`（含 `static/`） | ✅ | 流程、API、介面 |
| `tests/`（含 `fixtures/`） | ✅ | 測試與合成樣本（已確認無真實資料） |
| `doc/*.md` | ✅ | 規格與情境文件 |
| `doc/*.pdf` | ⚠️ 建議提交 | 先確認內無真實合約文字 |
| `README.md`、`requirements.txt`、`run.bat` | ✅ | 執行必需 |
| `.gitignore`、`.env.example` | ✅ | 設定與範本 |
| 根目錄 `*.md` | ⚠️ 取捨 | 與 `doc/` 內 5 份重複（MD5 相同），可只留 `doc/` 版本以免日後分歧 |
| `.env` | ❌ | 含真實 API key |
| `langgraph-code/` | ❌ | 上游原始碼，含獨立 `.git` |
| `.venv/`、`.vscode/` | ❌ | 本機環境 |
| `*.zip` | ❌ | 打包產物，內含合約 PDF |
| `H123B0001-*.pdf` | ❌ | 生成的合約 PDF |
| `Standard Form...20130124.pdf` | ⚠️ 二選一 | 執行必需，但需確認散布權限 |
| `data/**` | ❌ | 執行期狀態與生成產物 |
| `contract_cases.sqlite` | ❌ | 執行期資料庫 |
| `__pycache__/`、`*.pyc` | ❌ | 編譯快取 |

---

## 執行順序速查

```
1. 決定 Private + 倉庫名
2. GitHub 建立空倉庫（不勾 README/.gitignore/license）
3. 檢查 .env / .env.example
4. 補完 .gitignore   ← 最關鍵
5. 確認 langgraph-code 被排除
6. 決定大檔（範本 PDF、測試報告）
7. 正規化 requirements.txt（BOM）
8. 正規化 run.bat（CRLF）
9. git init -b main + 設定身分
10. git add -A -n 預演核對   ← 最後閘門
11. git add -A + 機密掃描 + commit
12. git remote add + git push -u origin main
13. clone 到 /tmp 實測 + 跑 unittest
```
