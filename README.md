# oneM2M Semantic Group Manager (SGM)

本專案為 IoT 課程期末專題，目標是讓 oneM2M 管理端依據任務需求與設備的語義描述，自動選取相容的 Application Entity（AE），在設備新增、變更或移除時更新群組，透過 fanOutPoint 發送命令，並以設備的實際 ACK 確認執行結果。

## 目前完成度

| 功能 | 狀態 | 說明 |
| --- | --- | --- |
| OM2M 環境 | 已完成 | Eclipse OM2M 1.4.1 IN-CSE、Docker Compose、Python 3.12 |
| 平台功能驗證 | 已完成 | 8 項必要功能均通過 |
| 模擬 AE | 已完成 | 設備註冊、移除、屬性與能力變更 |
| 命令接收及回報 | 已完成 | cmd 接收、模擬執行、ack 回報與命令 ID 核對 |
| 基本群組操作 | 已完成 | 建立、更新、刪除 group 及 fanOutPoint |
| 動態群組管理 | 已完成 | Discovery、事件通知與定期校正，自動更新相容成員 |
| RDF/XML 設備描述 | 已完成 | 使用 desc Container/CIN 儲存設備語義描述 |
| 暫時性設備篩選 | 已完成 | MockSelector 依設備類型、位置、操作及命令格式篩選 |
| 自動化整合測試 | 已完成 | 實際 OM2M 的 7 個動態情境通過 |
| 視覺化 Dashboard | 已實作 | 互動操作、群組成員、命令回報與事件紀錄；實際 OM2M 網頁操作待驗證 |
| RDF/SPARQL 語義查詢 | 待整合 | 以正式語義查詢取代 MockSelector |
| 完整相容性檢核 | 待整合 | 整合正式語義選取、操作參數與設備狀態檢查 |
| 效能比較與最終驗收 | 待完成 | 比較固定群組與自動分組、統計成功率及更新延遲 |

**平台限制：** 目前的 OM2M 版本不支援原生 SemanticDescriptor（ty=24），因此改用 desc Container 下的 CIN 儲存 RDF/XML。這是替代方案，不是原生 semantic discovery；最終 SPARQL 查詢將由外部 SGM 執行。

預設任務為關閉二樓教室的相容燈具。SGM 依設備描述篩選成員，再透過 group/fanOutPoint 發送命令，由 AE/cmd 接收並寫入 AE/ack 回報。

## 安裝與啟動

### 環境需求

- WSL2 Ubuntu、Docker Desktop（已啟用 WSL 整合）、Docker Compose。
- GitHub Container Registry 私人 Image 的讀取權限（使用共享 Image 不需要完成 Lab 5/8 或自行編譯 OM2M）。
- GitHub 私人 repository 的存取權限。

### 1. 取得程式碼

```bash
git clone -b feature/dynamic-group-management https://github.com/20040813apple-cyber/onem2m-semantic-group-manager.git
cd onem2m-semantic-group-manager
```

已 clone 過的組員可使用：

```bash
git fetch origin
git switch feature/dynamic-group-management
git pull
```

### 2. 下載共享 OM2M Image 並啟動（推薦）

本專案已發佈私人 OM2M Image：ghcr.io/20040813apple-cyber/onem2m-in-cse:1.4.1。組員須取得 Package 讀取權限，並使用自己的 GitHub 帳號與具有 read:packages 權限的 Personal Access Token (classic) 登入 GHCR。

```bash
docker login ghcr.io
# Username：自己的 GitHub 帳號；Password：自己的 PAT (classic)
test -f .env || cp .env.example .env
docker compose -f docker-compose.shared.yml -f docker-compose.dashboard.yml up -d
docker compose -f docker-compose.shared.yml -f docker-compose.dashboard.yml ps
```

Compose 預設下載共享 Image，無需匯入 om2m-product，也不需自行 build。若出現 denied，請確認 Package 權限和 Token。組員全新電腦重現流程仍待驗證。

### 3. 自行建置 OM2M（選用）

已有 Lab 5/8 的 Linux x86_64 IN-CSE product 時，也可以繼續使用原本的本機建置流程：

```bash
bash scripts/import_product.sh
test -f .env || cp .env.example .env
docker compose -f docker-compose.yml -f docker-compose.dashboard.yml up -d --build
```

已有正確版本的 om2m-product 時跳過匯入；若 product 不在預設位置，將實際目錄傳入 import_product.sh。選擇其中一種 Compose 基礎設定即可，不要在同一時刻混用兩種環境。下方指令預設使用共享 Image；自行建置者將 docker-compose.shared.yml 換成 docker-compose.yml。

確認 OM2M 啟動狀態：

```bash
docker compose -f docker-compose.shared.yml -f docker-compose.dashboard.yml logs --tail=100 om2m
```


- OM2M Resource Tree：http://localhost:8080/webpage/welcome/index.html?context=/~&cseId=in-cse
- oneM2M API：http://localhost:8080/~/in-cse/in-name
- Python app 在 Compose 內使用 http://om2m:8080/~/in-cse/in-name。
- 若主機 8080 已被占用，可在 .env 設定 OM2M_PORT=18080 並重新啟動；容器內仍使用 8080。預設管理憑證僅供本機課程測試，不應公開服務。

## 視覺化展示

啟動 Dashboard：

```bash
docker compose -f docker-compose.shared.yml -f docker-compose.dashboard.yml up -d dashboard
```

開啟 http://localhost:8501 。初次啟動需等待模擬 AE 註冊及初始群組建立。

可以在網頁上：

- 查看二樓、一樓及位置未知的模擬設備。
- 新增、移除設備，修改樓層、命令格式或操作能力。
- 查看自動更新的群組成員與篩選結果。
- 發送群組命令，檢查設備 ACK、事件紀錄與更新延遲。

Dashboard 使用實際 OM2M API，而非固定展示資料；設備行為為模擬。它會建立自己的測試 session，正常停止時清理該 session 的資源。

```bash
# 查看 Dashboard 是否就緒
docker compose -f docker-compose.shared.yml -f docker-compose.dashboard.yml logs --tail=100 dashboard

# 停止 Dashboard（保留 OM2M）
docker compose -f docker-compose.shared.yml -f docker-compose.dashboard.yml stop dashboard
```

若 8501 已被占用，可在 .env 設定 DASHBOARD_PORT=18501 後重新啟動並開啟 http://localhost:18501 。

## 測試方式與驗證結果

### 平台與基本群組

```bash
docker compose -f docker-compose.shared.yml -f docker-compose.dashboard.yml exec app python -m scripts.verify_platform
docker compose -f docker-compose.shared.yml -f docker-compose.dashboard.yml exec app python -m scripts.demo_group
```

平台的 CSEBase、AE、Container/CIN、Group create/update、fanOutPoint、Group delete、Subscription、Discovery 皆 PASS。基本群組測試的 4 次命令與 6 筆 ACK 皆符合預期。

### 動態群組整合測試

```bash
docker compose -f docker-compose.shared.yml -f docker-compose.dashboard.yml exec app python -m scripts.experiment_runner --interval 5 --timeout 45
```

2026-12-28 實際 OM2M 重跑結果：

| 情境 | 預期群組成員 | 結果 |
| --- | --- | --- |
| 初始異質設備 | ae_01, ae_02 | PASS |
| 新增相容設備 | ae_01, ae_02, ae_08 | PASS |
| 設備位置變更 | ae_01, ae_02, ae_03, ae_08 | PASS |
| 移除成員 | ae_01, ae_03, ae_08 | PASS |
| 補齊未知位置資訊 | ae_01, ae_03, ae_06, ae_08 | PASS |
| 命令格式變更 | ae_03, ae_06, ae_08 | PASS |
| 清空群組 | 無 | PASS |

共 7/7 情境通過、19 筆 ACK、無 runtime 或清理錯誤。這是目前 MockSelector 的整合驗證，不代表正式 SPARQL 模組已通過測試。

實驗會輸出 reports/dynamic_experiment.json，包含群組更新時間及命令回報等資料。原始 JSON 不納入 Git。

### 單元測試

```bash
docker compose -f docker-compose.shared.yml -f docker-compose.dashboard.yml exec app python -m unittest discover -s tests -v
```

目前 20/20 測試通過（含模擬 CSE 的 Dashboard 操作測試）。更多測試與命令列操作說明見 [平台驗證紀錄](docs/week1_test_results.md) 及 [動態群組操作](docs/week2_dynamic.md)。

正式語義選取及相容性檢核需透過 select(profiles, task) 介面接入 DynamicRuntime。開發介面請見 [API 文件](docs/api.md) 與 [SGM 模組說明](src/sgm/README.md)。

## 組員協作

目前動態群組及 Dashboard 程式位於 feature/dynamic-group-management 分支，待整合測試後再合併 main。請使用個人開發分支及 Pull Request，避免互相覆蓋修改。

不要上傳 .env、GitHub token、om2m-product、OM2M 資料庫與未審查的原始測試 JSON。組員共享的是相同程式碼與環境設定，不是彼此電腦上的即時 OM2M 資源。
