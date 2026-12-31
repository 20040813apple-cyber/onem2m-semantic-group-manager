# 詳細操作說明

> 專案簡介與快速開始請見 [README](../README.md)。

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
| RDF/SPARQL 語義比對 | 已完成 | 類別階層（`rdf:type/rdfs:subClassOf*`）與位置範圍 |
| 操作相容性檢查 | 已完成 | Operation／Command／OperationInput 的命令、格式、參數名稱與型別 |
| 暫緩清單與變更紀錄 | 已完成 | `sgm/pending_<任務>`、`sgm/log` |
| 執行失敗回饋 | 已完成 | 失敗 ACK 會記錄原因並移出，待描述更新後重新判定 |
| 任務定義 | 已完成 | 管理端寫入 `sgm/tasks`，可同時存在多個任務 |
| 視覺化 Dashboard | 已完成 | 互動操作、群組成員、命令回報與事件紀錄 |

**平台限制：** 目前的 OM2M 版本不支援原生 SemanticDescriptor（ty=24），因此改用 desc Container 下的 CIN 儲存 RDF/XML。這是替代方案，不是原生 semantic discovery；SPARQL 查詢由外部 SGM 執行。

預設任務為關閉二樓教室的相容燈具。SGM 依設備描述篩選成員，再透過 group/fanOutPoint 發送命令，由 AE/cmd 接收並寫入 AE/ack 回報。

## 安裝與啟動

### 環境需求

- WSL2 Ubuntu、Docker Desktop（已啟用 WSL 整合）、Docker Compose。
- 課程 Lab 5/8 使用的 Eclipse OM2M 1.4.1 Linux x86_64 IN-CSE product。
- GitHub 私人 repository 的存取權限。

### 1. 取得程式碼

```bash
git clone https://github.com/20040813apple-cyber/onem2m-semantic-group-manager.git
cd onem2m-semantic-group-manager
```

已 clone 過的組員可使用：

```bash
git switch main
git pull
```

### 2. 匯入 OM2M product

Repository 不包含 OM2M 編譯產物，需從各自的 Lab 環境匯入相同版本的 IN-CSE（不是 MN-CSE）。

```bash
bash scripts/import_product.sh
```

若 product 不在預設路徑，可將實際 Linux IN-CSE product 目錄當成參數傳入：

```bash
bash scripts/import_product.sh "/path/to/in-cse/linux/gtk/x86_64"
```

app 與 dashboard 容器會安裝 RDFLib；更新程式後請以 `docker compose up -d --build` 重建。

已經有 om2m-product 資料夾且版本正確時，不需要再次匯入。更多共享環境資訊請見 [GitHub 共享操作](github.md)。

### 3. 啟動 Docker

在 repository 根目錄執行：

```bash
test -f .env || cp .env.example .env
docker compose up -d --build
docker compose ps
docker compose logs -f om2m
```

確認 OM2M 啟動後按 Ctrl+C 離開 logs（不會停止容器）。

- OM2M Resource Tree：http://localhost:8080/webpage/welcome/index.html?context=/~&cseId=in-cse
- oneM2M API：http://localhost:8080/~/in-cse/in-name
- Python app 在 Compose 內使用 http://om2m:8080/~/in-cse/in-name。
- 若主機 8080 已被占用，可在 .env 設定 OM2M_PORT=18080 並重新啟動；容器內仍使用 8080。預設管理憑證僅供本機課程測試，不應公開服務。

## 視覺化展示

啟動 Dashboard：

```bash
docker compose -f docker-compose.yml -f docker-compose.dashboard.yml up -d --build dashboard
```

開啟 http://localhost:8501 。初次啟動需等待模擬 AE 註冊及初始群組建立。

可以在網頁上：

- 查看二樓、一樓及位置未知的模擬設備。
- 按「自訂設備」自行填寫名稱、類型、樓層、空間、操作與指令格式；也可建立新類型。資料存於 `config/custom_devices.json`，下次啟動自動加回（實驗腳本不使用此檔）。
- 新增、移除設備，修改樓層、命令格式或操作能力。
- 查看自動更新的群組成員與篩選結果。
- 在「群組列表」查看照明、資訊設備、溫度三個群組，並對各自的 fanOutPoint 發送開啟或關閉命令（成員需兩種操作都支援）。
- 按「新增群組」自行設定名稱、顏色、設備類型、範圍與操作；同一設備可屬於多個群組。資料同樣存於 `config/custom_devices.json`，可在網頁上刪除。
- 內建群組定義在 `config/groups/`，每個 JSON 檔是一個群組；新增檔案即可增加群組，`color` 是網頁顯示的顏色。設備類別定義在 `semantics/*.ttl`，展示用的非照明設備在 `config/group_devices.json`。
- 發送群組命令，檢查設備 ACK、事件紀錄與更新延遲。

Dashboard 使用實際 OM2M API，而非固定展示資料；設備行為為模擬。它會建立自己的測試 session，正常停止時清理該 session 的資源。

```bash
# 查看 Dashboard 是否就緒
docker compose -f docker-compose.yml -f docker-compose.dashboard.yml logs --tail=100 dashboard

# 停止 Dashboard（保留 OM2M）
docker compose -f docker-compose.yml -f docker-compose.dashboard.yml stop dashboard
```

若 8501 已被占用，可在 .env 設定 DASHBOARD_PORT=18501 後重新啟動並開啟 http://localhost:18501 。

## 測試方式與驗證結果

### 平台與基本群組

```bash
docker compose exec app python -m scripts.verify_platform
docker compose exec app python -m scripts.demo_group
```

平台的 CSEBase、AE、Container/CIN、Group create/update、fanOutPoint、Group delete、Subscription、Discovery 皆 PASS。基本群組測試的 4 次命令與 6 筆 ACK 皆符合預期。

### 動態群組整合測試

```bash
docker compose exec app python -m scripts.experiment_runner --interval 5 --timeout 45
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

共 7/7 情境通過、19 筆 ACK、無 runtime 或清理錯誤。正式 SPARQL 模組於 2026-12-30 重跑同樣 7/7 通過。

實驗會輸出 reports/dynamic_experiment.json，包含群組更新時間及命令回報等資料。原始 JSON 不納入 Git。

### 單元測試

```bash
docker compose exec app python -m unittest discover -s tests -v
```

目前 41/41 測試通過（使用記憶體內的模擬 CSE）。更多測試與命令列操作說明見 [平台驗證紀錄](week1_test_results.md) 及 [動態群組操作](week2_dynamic.md)。

## 以獨立行程執行（PDF 的正式架構）

此模式使用正式資源名稱（sgm、sub_sgm_newae、grp_off2fCls），並管理 CSE 上所有 AE，不看名稱。請勿同時執行 Dashboard 或實驗。

終端機 1，啟動 SGM：

```bash
docker compose exec app python -m scripts.run_sgm
```

終端機 2，啟動模擬燈具（可輸入 modify、drift、remove 等指令）：

```bash
docker compose exec app python -m scripts.run_devices
```

終端機 3，管理端：

```bash
docker compose exec app python -m scripts.admin status off2fCls
```

```bash
docker compose exec app python -m scripts.admin send off2fCls
```

要使用照明、資訊設備、溫度三個群組，啟動 SGM 時改用 `--groups`（群組為 grp_light2fCls、grp_it2fCls、grp_temp2fCls）：

```bash
docker compose exec app python -m scripts.run_sgm --groups
```

```bash
docker compose exec app python -m scripts.admin send light2fCls --operation turnOff
```

```bash
docker compose exec app python -m scripts.admin send light2fCls --operation turnOn
```

```bash
docker compose exec app python -m scripts.admin query off2fCls "SELECT ?d ?t WHERE { ?d a ?t . ?d <urn:iot:commandContainer> ?c }"
```

SGM 停止時預設保留群組與紀錄；加上 `--clean` 才會刪除。

介面與資料格式請見 [API 文件](api.md) 與 [SGM 模組說明](../src/sgm/README.md)。

## 與提案的差異

- SGM 是外部 Python AE，透過 HTTP（Mca）操作 CSE；提案寫的是部署在 IN-CSE 內並呼叫內部服務介面。
- OM2M 1.4.1 不支援 ty=24，因此採用提案第七節的備案：描述存於 desc 容器，由 SGM 執行 SPARQL。SGM 也能讀取原生 `<semanticDescriptor>`。
- 定期校正以 `fu=1&ty=2` 列出 AE 再讀取描述，而非 `ty=24`，因為沒有描述的 AE 也必須列入暫緩。
- 沒有合格成員時會刪除 `<group>`，下次有合格成員再建立。

## 組員協作

請使用個人開發分支及 Pull Request，避免互相覆蓋修改。

不要上傳 .env、GitHub token、om2m-product、OM2M 資料庫與未審查的原始測試 JSON。組員共享的是相同程式碼與環境設定，不是彼此電腦上的即時 OM2M 資源。
