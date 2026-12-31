# SGM 模組

| PDF 元件 | 檔案 | 職責 |
| --- | --- | --- |
| ① 變動監聽器 | event_listener.py | CSEBase、AE、desc、ack、任務的訂閱；失效時由定期校正補建 |
| ② 語義比對器 | semantic_matcher.py | SPARQL：`rdf:type`/`rdfs:subClassOf*` 與位置範圍 |
| ③ 相容性檢查器 | compatibility.py | Operation／Command／OperationInput 的名稱、格式、型別 |
| ④ 群組更新器 | group_updater.py | 建立、UPDATE 或刪除 `<group>`，並讀回驗證 |
| 串接 | manager.py、reconciler.py | 任務載入、事件合併、暫緩清單、log、執行失敗回饋 |
| 介面 | selectors.py | `select(profiles, task) -> Selection`；正式方法與「僅語義」基準 |
| 描述 | profiles.py、descriptors.py | RDF 產生／解析；原生 ty=24 或 container fallback |
| 任務 | tasks.py | 任務驗證、命令產生、參數型別比對 |
| 展示／實驗 | runtime.py | 同一行程執行 SGM 與模擬設備，資源加上 session 前綴 |
