# 第三週：方法比較實驗與平台驗證

日期：2026-12-30。環境：由官方原始碼 tag 1.4.1 自行建置的 Eclipse OM2M IN-CSE（Java 8、Linux）、Python 3.13、RDFLib 7，
SGM、模擬設備與 CSE 在同一台主機。未使用 Docker，Compose 設定需在本機另行確認。

## 重現
```bash
docker compose exec app python -m scripts.compare_methods --interval 5
docker compose exec app python -m scripts.plot_comparison
```
情境、設備與每階段的正確成員清單都在 `config/experiment_scenario.json`，正確清單為人工事先設定。

## 三種方法
| 方法 | 作法 |
| --- | --- |
| 固定人工群組 | 初始時由人正確選好，之後不更新 |
| 僅依語義條件 | SPARQL 類別＋位置；不檢查操作，也不使用執行失敗回饋 |
| 本研究方法 | 語義比對＋操作相容性＋執行失敗回饋 |

## 結果（10 個階段合計）
![比較圖](method_comparison.svg)

| 指標 | 固定人工 | 僅語義 | 本研究 |
| --- | --- | --- | --- |
| 合格成員找回率 | 42.9% | 100% | 100% |
| 錯誤入組率 | 60.0% | 58.2% | 3.5% |
| 不相容命令派送數／總派送數 | 11／30 | 39／67 | 1／29 |
| 範圍外設備誤執行數 | 7 | 0 | 0 |
| 群組更新延遲中位數（最大值） | 不更新 | 236 ms（253 ms） | 223 ms（237 ms） |

逐階段資料：[method_comparison.csv](method_comparison.csv)。

指標定義：
- 找回率＝各階段（成員∩正確）總和／正確總和；錯誤入組率＝（成員−正確）總和／成員總和。
- 不相容命令派送：送給已移除的 AE，或 AE 的 ACK 回報失敗。
- 誤執行：不在正確清單的設備成功執行（例如已搬到一樓的燈被關掉）。
- 更新延遲：設備端請求完成到 SGM 確認群組更新完成。包含 100 ms 事件合併時間；初始大量註冊不計入。

## 判讀
- 本研究方法唯一的錯誤在「功能改變但描述未更新」階段。描述沒有變，SGM 在送出命令前無從得知；收到失敗 ACK 後即移出，下一次派送恢復正確。
- 僅語義方法不會漏成員，但持續把不支援關燈、格式不同的設備納入。
- 限制：單一情境、10～11 台模擬設備、每種方法執行一次、同一台主機；延遲不代表實體網路，差距也未做統計檢定。

## 其他平台驗證
| 項目 | 結果 |
| --- | --- |
| verify_platform | 8 項必要功能 PASS；ty=24 不支援（與第一週一致） |
| demo_group | PASS |
| experiment_runner（7 情境），interval=5 及 60 | 均 PASS；interval=60 時，初始之後的 6 個情境都由事件觸發 |
| run_sgm＋run_devices＋admin 三個獨立行程 | 註冊、補全、失敗移出、群組 SPARQL 查詢、新增與刪除第二個任務皆正確 |
| Dashboard | 瀏覽器實際操作：派送、修改樓層、成員更新正常 |
| 單元測試 | 35/35 通過 |

原生 `<semanticDescriptor>` 路徑在 OM2M 1.4.1 無法測試，另以支援 ty=24 的 ACME CSE 驗證可用
（測試時以外部轉接補上 ACME 要求的 RVI 標頭、srv 屬性與各 AE 的 originator，專案本身未內建）。

## 從 OM2M 1.4.1 原始碼確認的行為
- 不處理 `enc.net`，訂閱會收到該資源的所有事件；SGM 只把事件當作「重新判定」的訊號，因此不受影響。
- AE 刪除通知帶 `sud=true`，原本被 NotificationServer 忽略，已改為視為事件。
- `/la` 依只精確到秒的 creationTime 排序，同秒多筆時可能取到舊資料；描述、任務與暫緩清單容器因此設 `mni=1`。
- 通知連續失敗數次後會刪除訂閱；SGM 在定期校正時檢查並補建。
