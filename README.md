# oneM2M Semantic Group Manager — Week 1
成大 IoT 第七組期末專案。第一週先確認 OM2M 平台能力、模擬 AE 與群組派送及執行回報。自動語義分組、相容性檢查與實驗比較留待第二、三週。

## 1. 環境建置（WSL2 Ubuntu + Docker Desktop）
沿用 Lab 5/8 的 OM2M 1.4.1 Linux IN-CSE product，無需 MN-CSE。
本 repo 不包含 OM2M 第三方 binary。使用自己的課程編譯成果，且確認授權後才另行分發。
在 WSL 執行：
```bash
cd /mnt/d/IoT/TermProject/Code
bash scripts/import_product.sh
# 如果 product 不在預設位置，傳入完整 Linux 路徑
test -f .env || cp .env.example .env
docker compose up -d --build
docker compose logs -f om2m
```
等待 IN-CSE 啟動後 Ctrl+C 離開 logs（不會停止服務）。本機介面：http://localhost:8080/webpage ；API：http://localhost:8080/~/in-cse/in-name 。
如原始 config.ini 不是預設的 8080/in-cse/in-name，先確認設定再調整 .env 和 compose。不要將舊資料庫複製進映像。
app 與 om2m 在同一 Compose network，callback 使用 http://app:9090/notify，不使用容器自己的 localhost。
預設 admin:admin 僅限隔離的本機課程測試；勿將服務暴露到公網。

## 2. 平台實測

2026-12-21 實測：8/8 必要功能通過；原生 SemanticDescriptor 回傳 501/5001（ty=24 未實作），語義查詢跳過。詳見 [第一週實際驗證紀錄](docs/week1_test_results.md)。
```bash
docker compose exec app python -m scripts.verify_platform
```
檢查 CSEBase、AE、CNT/CIN、群組建立/更新/刪除、fan-out、訂閱通知、Discovery 與原生 SMD / semantic discovery。
實測會寫 reports/platform.json，暫時性的 probe 資源正常結束時會清除。
SMD 與語義查詢為 optional；失敗不代表所有版本都不支援，先檢查 RSC、格式與版本。
Lab 7 曾預期原生 SMD 建立失敗，因此預設使用 RDF/XML fallback，並非假裝建立原生 ty=24。

## 3. 整合展示
```bash
docker compose exec app python -m scripts.demo_group
```
順序：三台 AE、個別控制、群組 ae_01/ae_02 關燈、更新成員至 ae_02/ae_03 開燈、刪除群組。
會比對 cmd、實際通知、設備狀態及寫入 CSE 的 ack；群組派送回應獨立記錄在 reports/demo_group.json。
每個命令使用不同 command_id。正常測試會清除建立的資源；如要在 OM2M 網頁截圖，加 --keep（跳過刪除驗證）。--keep 留存的是資源與最後回報狀態；測試結束後通知接收程序已停止，不會繼續執行新命令。
如果 demo 資源名稱已存在會停止。確認它們是本專案的測試資料且可以刪除才執行：
```bash
docker compose exec app python -m scripts.reset --yes
```
原生 SMD 在平台 probe 確認建立、讀取、更新格式相容後，可用 demo_group --native-smd（同一 RDF/XML 格式）。
不使用 Docker 的情況：在 OM2M 和 Python 同一 WSL 網路中啟動已編譯 IN-CSE，且指定可由 CSE 存取的 --callback（預設 localhost:9090）。從 repo root 執行 python3 -m scripts.verify_platform / demo_group。

## 4. 本地單元測試
```bash
python -m unittest discover -s tests -v
```
這些是純 Python 測試，不能取代真正 OM2M 測試。
停止環境：docker compose down。不要刪除不屬於本專案的容器或資料。

## 5. 組員整合與 GitHub
詳見 docs/api.md。將 Code 作為 Git repo root；Paper 和 Proposal 在 repo 外。
GitHub 建議 Private repository：onem2m-semantic-group-manager。
GitHub 網站建立不含 README 的空 repo，邀請組員為 Collaborator；再執行（替換自己的 URL）：
```bash
git add .
git commit -m "Implement week 1 OM2M platform and demo"
git remote add origin https://github.com/YOUR_ACCOUNT/onem2m-semantic-group-manager.git
git push -u origin main
```
在各自的 feature branch 開發並透過 PR 合併。分享程式、設定範例與經確認的測試紀錄，不上傳 .env、OM2M product、資料庫或原始未審查報告。

## 6. 組員使用預先建置的映像檔

若要讓組員不必重新編譯或匯入 OM2M，可使用已確認授權的相同 Docker Image，詳見 [GitHub 與映像檔共享](docs/github.md)。

## 7. 第二週動態群組管理

開發分支：feature/dynamic-group-management。操作流程、實驗情境及語義選取器介面見 [第二週動態群組管理](docs/week2_dynamic.md)。

## 8. 即時視覺化控制台

執行 `docker compose -f docker-compose.yml -f docker-compose.dashboard.yml up -d dashboard`，再瀏覽 http://localhost:8501 。操作方式見 [第二週動態群組管理](docs/week2_dynamic.md)。
