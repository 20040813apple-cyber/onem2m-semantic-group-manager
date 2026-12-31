# 模組與資料介面

## 任務定義（sgm/tasks/task_<id> 的 contentInstance）
```json
{"id":"off2fCls","target_class":"Lamp","location":{"floor":2,"room":"classroom"},
 "operation":"turnOff","command_template":{"format":"empty-json","parameters":{}}}
```
- 同一群組要接收多種命令時，以 `operations` 清單取代 `operation`，例如 `"operations":["turnOff","turnOn"]`；成員必須全部支援，發送時再指定其中一種。
- `target_class`、`operation` 的短名稱屬於 `urn:iot:`，也可寫完整 IRI。
- `location` 至少要有 `floor` 或 `room`。
- `parameters` 的值會送出，其名稱與型別也用來比對設備的 OperationInput。
- 可同時存在多個任務，每個任務對應 `grp_<id>` 與 `pending_<id>`；刪除任務容器即刪除群組。

## 命令與 ACK
- 命令：`{"command_id":"…","operation":"turnOff","parameters":{}}`
- ACK：`{"command_id":"…","ae_id":"…","status":"success|failed","operation":"turnOff","state":"OFF","reason":null}`

## 設備描述（RDF）
```
Device  rdf:type <類別>；iot:floor / iot:room，或 iot:locatedIn <本體中的地點>；iot:commandContainer
  └ m2m:hasService → m2m:hasOperation → Operation
        m2m:exposesCommand <命令>；iot:commandFormat；m2m:oneM2MTargetURI <命令容器>
        m2m:hasInput → OperationInput（iot:inputName、m2m:hasDataType）
```
- 命令容器必須位於該 AE 之下，否則整份描述視為無效。
- 沒有 `hasService` 代表「未描述」（暫緩）；有 Service 但沒有 Operation 代表「不支援」（排除）。
- Base Ontology 的命名空間集中在 `src/sgm/profiles.py` 的 `M2M`，請依引用的 TS-0012 版本核對。
  `iot:commandFormat`、`iot:inputName` 為本專案自訂。

## 判定結果
| 結果 | 原因代碼 |
| --- | --- |
| 排除 | type_mismatch、location_mismatch、unsupported_operation、command_format_mismatch、input_name_mismatch、input_type_mismatch |
| 暫緩 | missing_type、unknown_class、missing_location、missing_operations、missing_command_format、incomplete_input_description、missing_descriptor、empty_descriptor、invalid_descriptor、missing_command_container、execution_failed:<原因> |

已能確定不符（例如類型不符）時直接排除，不會因為其他欄位缺漏而暫緩。

## sgm/log
- `membership_changed`：task、group、reason（event／periodic／pre-dispatch）、added、removed、after、event_at、latency_ms、reconcile_ms
- `execution_failed`：ae、operation、command_id、reason

`latency_ms` 從 SGM 收到第一個事件算到群組更新完成；定期校正發現的變更沒有事件時間，為 null。
