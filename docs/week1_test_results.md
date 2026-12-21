# 第一週實際驗證紀錄

日期：2026-12-21。環境：WSL2、Docker Compose、Eclipse OM2M 1.4.1 IN-CSE、Python 3.12 app container。

## 平台驗證

執行：`docker compose exec app python -m scripts.verify_platform`

| 功能 | 結果 | 說明 |
|---|---|---|
| CSEBase | PASS | HTTP 200 / RSC 2000，IN-CSE 正常 |
| AE | PASS | AE 可建立、讀取 |
| Container / CIN | PASS | 建立、讀取 cmd 與 cmd2 |
| Group create/update | PASS | 從 2 個成員更新為 1 個，mtv=true |
| fanOutPoint | PASS | 成員 RSC 2001；移出的容器未收到命令 |
| Group delete | PASS | 測試群組刪除成功 |
| Subscription | PASS | 接收驗證通知及 CIN 建立事件通知 |
| Discovery | PASS | 一般 AE 資源查詢成功 |
| SemanticDescriptor | NOT IMPLEMENTED | HTTP 501 / RSC 5001：ResourceType: 24 is not implemented |
| Semantic discovery | SKIPPED | 原生 SMD 不可用，未執行 |

8/8 必要功能通過。語義描述備案：在 AE 下建立 desc Container，將 RDF/XML 字串儲存在 CIN；下一週由 SGM 讀取並進行外部語義查詢。這並不是原生 ty=24。

## 群組控制整合測試

執行：`docker compose exec app python -m scripts.demo_group --keep`

初始群組：ae_01/cmd、ae_02/cmd；更新後：ae_02/cmd、ae_03/cmd。

| 次序 | 命令 | 預期接收 | 實際 ACK 狀態 | 結果 |
|---|---|---|---|---|
| 1 | turnOff | ae_01 | ae_01: OFF | PASS |
| 2 | turnOn | ae_01 | ae_01: ON | PASS |
| 3 | turnOff | ae_01, ae_02 | ae_01: OFF, ae_02: OFF | PASS |
| 4 | turnOn | ae_02, ae_03 | ae_02: ON, ae_03: ON | PASS |

四次命令，共六筆 ACK，均符合預期成員且成功。兩次 fanOutPoint 各回傳兩筆 RSC 2001；程式確認非成員沒有收到該次命令。最終紀錄：ae_01=OFF、ae_02=ON、ae_03=ON。這是模擬設備最後回報的狀態，而非實體設備量測。

使用 --keep 保留 AE、cmd、ack、desc 及群組資源供網頁展示；整合測試中的群組刪除步驟刻意跳過，平台獨立刪除測試已通過。程式結束後，模擬 AE 的通知接收程序也已停止，資源樹仍可查看，但不可把它視為持續在線的設備程序。

## 重現與下一週交接

- 平台探測：8/8 PASS；本機 Python 單元測試：11/11 PASS。
- 語義選取（SGM）、相容性檢查、自動事件監聽、定期校正及完整比較實驗尚未實作。
- 詳細原始回應保留在本機 reports/platform.json、reports/demo_group.json，為避免共享原始識別碼與內部資訊，Git 不追蹤這些 JSON；本文件則可直接共享。
- 如已保留 demo 資源，先確認可清除再執行 `docker compose exec app python -m scripts.reset --yes`，接著不加 --keep 重跑，才可驗證整合刪除。
