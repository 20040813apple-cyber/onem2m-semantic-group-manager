# 第二週：動態群組管理（開發分支）

> 第二週當時的紀錄。文中的 MockSelector 已由 `src/sgm/selectors.py` 的 SPARQL＋相容性檢查取代，現況請見 [README](../README.md) 與 [第三週紀錄](week3_results.md)。

本分支不修改第一週 demo 資源。每次執行會產生唯一的 w2_<random>_ 前綴，並僅操作該次 session 的 AE、群組及訂閱；正常退出後清除。請勿同時執行第一週或其他使用 callback port 9090 的測試。

## 一鍵實驗

在 WSL 的 repo 根目錄：

```bash
docker compose up -d
docker compose exec app python -m scripts.experiment_runner --interval 5 --timeout 45
```

輸出為實際測試結果，儲存在 reports/dynamic_experiment.json（不納入 Git）。測試使用 7 台設備，之後註冊第 8 台；每個階段驗證成員、命令派送及 ACK。以下是預期，不是已完成的 OM2M 實際量測：

| 階段 | 預期群組 |
|---|---|
| 初始異質設備 | ae_01, ae_02 |
| 新增符合條件設備 | ae_01, ae_02, ae_08 |
| ae_03 位置改至二樓 | ae_01, ae_02, ae_03, ae_08 |
| 移除 ae_02 | ae_01, ae_03, ae_08 |
| 補全 ae_06 位置 | ae_01, ae_03, ae_06, ae_08 |
| ae_01 改為不相容命令格式 | ae_03, ae_06, ae_08 |
| 移除全部合格成員 | 空，刪除該 session group 以避免誤派送 |

記錄每輪成員變更與實際 CMD/ACK、mutation 到觀察成員收斂的時間（membership_observed_ms，含 HTTP 等待，非純演算法延遲）、校正時間（reconcile_ms）、失敗與清理狀態。固定人工組與正式語義方法的比較仍待整合。

## 互動展示（模擬 AE 持續運作）

```bash
docker compose exec app python -m scripts.run_dynamic --interval 5
```

在 dynamic> 提示輸入：

```text
status
send
modify ae_03 {"floor":2}
status
remove ae_02
modify ae_06 {"floor":2}
modify ae_01 {"command_format":"legacy"}
status
send
quit
```

修改後稍候再查 status，或 send（送出前強制校正）。在 OM2M 網頁可以看到本 session 資源。quit 或 Ctrl+C 後正常清除；若程式被強制終止，可先在網頁查看唯一 session 前綴，再執行 `docker compose exec app python -m scripts.cleanup_dynamic w2_XXXXXXXX_`（將 XXXXXXXX 換成實際 8 位小寫十六進位 ID）預覽；確認該 session 已停止且可刪除後才加 --yes，不要清空 CSE。

## 模組分工

- src/device_simulator.py：設備長時間接收 cmd、執行與寫入 ack；接受新增、修改、刪除。
- src/sgm/event_listener.py：CSEBase 訂閱，先嘗試 net=3,4，若不支援退回 3；根訂閱不支援則依 periodic 校正。desc 子資源建立通知另行訂閱。
- src/sgm/reconciler.py：以 Discovery 找出當次 session AE，讀取 RDF/XML fallback；缺少欄位或無 cmd 暫緩入組。
- src/sgm/group_updater.py：僅當會員變化才更新，空群組直接刪除，派送之前重新確認。
- src/sgm/mock_selector.py：暫時的純 Python 規則選取，**非 SPARQL、非正式語義推論**。
- src/sgm/runtime.py：單一事件 worker + 5 秒定期校正（可調）；通知觸發提早校正。
- config/dynamic_devices.json、config/dynamic_task.json：暫定測試資料和任務，待組員確認。
- scripts/experiment_runner.py：七個場景與結果紀錄。

## 與組員串接

正式選取器需提供 select(profiles, task)，回傳 Selection(eligible, rejected, pending)，eligible 是完整 CSE-relative cmd URI 清單；不得回傳不在本輪 discovery 的 URI。Profile 中保留 RDF/XML 原文，讓組員可用 RDFLib 解析及 SPARQL 查詢。既有 mock 只按明示類別、樓層、位置、操作與指令格式判斷，正式本體階層、輸入參數/狀態前置條件等留給組員。

DynamicRuntime(..., selector=your_selector) 可直接注入，第一週不受影響。正式模組整合後再執行三種方法比較。

## 測試與限制

本機測試：`python -m unittest discover -s tests -v`。
包含第一週 11 項測試與第二週 7 項測試（含使用 FakeCSE 的七階段流程、漏通知定期校正及清理隔離）。FakeCSE 不代表真的 OM2M 測試。原生 SMD 未支援，沿用 desc Container/CIN。暫定模擬器以記憶體管理狀態與去重，同一行程內有效；命令通知遺漏不保證補派，且沒有跨行程持久化。正式系統事件可靠性、所有操作支援及實機執行結果仍須實測。

開發驗證：18/18 本機測試通過；實際 CSEBase net=[3,4] 訂閱驗證通知已收到。另行從 Windows 主機啟動完整 OM2M 測試時，環境安全審查中止，未產生完整報告；仍需透過上述 Docker 內部網路指令執行。

補充實測：session w2_7c003ea1_ 前兩個階段 PASS；location_change 成員正確且 fanOutPoint 四筆 RSC 2001，但三筆 ACK 回讀不符。推測原因為 /la 在同秒多筆 CIN 時取到舊紀錄；已改為以 CREATE 回傳的 rn 直接 GET 該筆 ACK，並以完整內容比對。新增 FakeCSE 舊 /la 及真正錯誤 ACK 的回歸測試，19/19 本機測試通過；需重新執行真實 OM2M 整合測試。原 FAIL 報告已另外保留在 reports/。

## 本機互動視覺化控制台

在 WSL 的 repo 根目錄執行：

```bash
docker compose -f docker-compose.yml -f docker-compose.dashboard.yml up -d dashboard
```

開啟 http://localhost:8501 。控制台使用獨立 dashboard container 與自己的 callback (http://dashboard:9090/notify)，不需要改動 app 容器，且僅綁定主機的 localhost。畫面以實際 session 資源、reconciler 判定及已驗證 ACK 為資料來源，不是預先寫死的展示。

可從設備卡片切換樓層、指令格式、關燈能力，新增或移除設備，再對群組發送關燈命令。適合課堂展示，但目前仍是 MockSelector 暫定規則，非正式 SPARQL。畫面每 0.7 秒取得 runtime 狀態；校正本身仍依事件與 periodic 觸發。

停止且正常清除 dashboard session：

```bash
docker compose -f docker-compose.yml -f docker-compose.dashboard.yml stop dashboard
```

若 8501 被占用，先在 .env 設 DASHBOARD_PORT=18501 再啟動。不要使用 down 停掉其他服務。Dashboard 使用獨立 session，不會修改第一週測試 AE；如果強制終止，依先前的 cleanup_dynamic 操作。
