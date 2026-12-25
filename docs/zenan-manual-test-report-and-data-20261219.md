# 泽楠服务手动测试报告与数据包（2026-12-19）

> 依据：`镁学AI系统_公网入口与全员功能测试用例` 工作表「泽楠_客户研判与写安全」ZN-01~ZN-10。
> 实测对象：本地 `127.0.0.1:8002`（分支 `feat/zenan`，HEAD `5b952dd`，真实 Dify EX-01~EX-09 + 真实 MySQL `education_service_demo`）。
> 注意：公网 `http://<CVM_PUBLIC_IP>` 运行的代码含鉴权（`X-Session-Token`），不带 token 返回 401；本地 8002 分支暂无鉴权层。公网 `/health` 的 `upstreams.zenan=true`。

## 一、测试结果总表

| 用例 | 结果 | 实测要点 |
| --- | --- | --- |
| ZN-01 服务健康 | 通过 | 本地 `/health` 返回 `code=0`，`audit_mode=dify`、`llm_extract_mode=dify`，全部模块 enabled；网关 `/health` 各 upstream 为 true |
| ZN-02 多格式抽取 | 通过 | 同一段文本（含意向国家和冲突年份）分别走文本与 txt 文件，规则 6 字段、Dify 14 字段，合并 14 字段一致；`timeline` 冲突保留候选值并标记复核；手机/邮箱已掩码。观察项：曾出现一次 Dify 返回空抽取（模型波动），重试正常 |
| ZN-03 规则引擎与匹配 | 通过 | 完整画像 evaluate/recommend 命中；去掉硬门槛字段 `education` 后产品与通道变为 `needs_info/待补充`，`match_degree=null`，仍给 `next_questions` |
| ZN-04 意向客户录入 | 通过 | intake preview → write-ops preview → confirm（Dify 审计 approved）→ 生成线索 `#87`、回执 `CJ-000087`、跟进人=陈顾问(4)，历史出现 create(new) 记录 |
| ZN-05 意向客户查询 | 已修复 | GET 筛选、角色可见范围（员工 9 查员工 4 的线索返回 403/4030）正常；原缺陷：自然语言查询“德国 contacting 的线索”被解析出多余 `name=contacting` 导致 0 条；**已修复**（规则解析与 EX-07 结果清洗均剔除英文状态词，不再当作姓名） |
| ZN-06 状态更新 | 通过 | 员工 4 将线索 87 new→contacting：preview → confirm 审计 approved/executed，历史新增状态记录；无 `lost_reason` 改为 lost 在预览阶段被拒 |
| ZN-07 二次确认与审计 | 通过 | 取消后 confirm 返回 409；首次 confirm 执行；重复 confirm 幂等返回、无重复落库；`primary_model=deepseek-v4-flash`（与审计模型相同）被硬拒 4003 `AUDIT_MODEL_SAME_AS_PRIMARY`，无变更 |
| ZN-08 查重与归并 | 通过（需手工造前置数据） | 同名同手机号两条线索查重 `exact`/`confirm_merge`；合并审计 approved/executed：来源线索 88 标记 `is_merged=1, merged_into_id=87` 且保留，跟进记录 182 迁移到 87，`customer_merge_log` 留痕。注：通过 `crm.lead.create` 建重复线索（`allow_duplicate=true`）时 Dify 审计判 pending（理由是测试），因此测试前置数据用 SQL 直接插入 |
| ZN-09 脱敏与内部研判隔离 | 已修复 | 线索列表/详情、抽取结果中的手机与邮箱均已掩码（如 `138****2222`、`t***@example.com`）；原缺陷：对外推荐视图仍输出 `match_degree=62.33`（等于内部 `fit_score`）与 `match_label` 负向标签；**已修复**：`external` 视图不再返回 `match_degree/match_label`，且不展示 `not_matched` 产品（`include_not_matched` 只在 `internal` 生效） |
| ZN-10 批量与重试 | 已修复 | 原缺陷：两行正常+一行“缺字段”的 Excel 全部成功（3/3），不会进入失败清单；**已修复**：Excel/CSV 行缺姓名或手机号/邮箱时判失败并进失败清单（错误含“缺少必填字段”），同批正常行不受影响；`partial_success`、失败条目 `item_index`、重试后 `attempts` 递增且成功条目不重复、`failed-items` 与 `failures/export`（`x-batch-failed-count`）均正常 |

本次测试残留已清理，库恢复到测试前基线：`crm_lead 80`、`crm_follow_up 180`、`customer_source 60`、`batch_job 0`、`write_operation_log 0`、`write_operation_event 0`、`ai_audit_log 100`、`profile_evidence 0`、`potential_customer_profile 35`、`customer_merge_log 0`、`customer_profile 50`。

## 二、发现的问题（建议修复）

1. ~~**自然语言查询把英文状态词当姓名关键词**（ZN-05）~~ **已修复**：`lead_service.parse_natural_query` 与 `lead_query_client.sanitize_query_parse` 均剔除英文状态词，`德国 contacting 的线索` 不再解析出 `name`，可正常命中。
2. ~~**对外推荐视图仍暴露原始分值与负向标签**（ZN-09）~~ **已修复**：`recommendation_service` 对 `external` 不返回 `match_degree/match_label`，且不展示 `not_matched` 产品；`internal` 视图保留供内部排查。
3. ~~**Excel 缺字段行不算失败**（ZN-10）~~ **已修复**：Excel/CSV 行缺姓名或手机号/邮箱时判失败并进失败清单；口径已确定为“缺必填字段行判失败”。

## 三、手动测试数据包

### 通用说明
- 本地地址 `http://127.0.0.1:8002`；管理员/经理 `operator_id=2`（manager），员工 `operator_id=4`（陈顾问）、`operator_id=9`（曹顾问）。
- 写操作 `primary_model` 请用 `qwen-plus`（不要用 `deepseek-v4-flash`，那会触发“审计模型与主模型相同”的 4003 硬拒）。
- 写操作流程固定：`POST /api/zenan/write-ops/preview`（拿 `request_id`、`confirm_token`）→ `POST /api/zenan/write-ops/confirm`（带 `request_id`、`confirm_token`、`confirm_turn_id`、`conversation_id`、`operator_id`、`operator_role`）。
- 真实 Dify 审计可能返回 `pending`（待人工复核，不写入），换更具体的业务理由或重试。

### ZN-01 健康检查
```powershell
Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8002/health
Invoke-WebRequest -UseBasicParsing http://<CVM_PUBLIC_IP>/health
```

### ZN-02 多格式输入与画像抽取
测试文本（直接复用，含意向国家和冲突入学年份）：
```text
我叫林晓雨，女，22岁，本科在读，就读于星海大学计算机专业，预计2026年6月毕业，想去新加坡读硕士，申请计算机相关专业，预算30万元。目前雅思6.5。之前说2025年9月入学，后来又提到2026年9月入学。
```
- 文本：`POST /api/zenan/profile/extract`，body：`{"text":"<上面文本>","operator_id":"2"}`
- 文件：`POST /api/zenan/sources/file`（multipart：`file=zn02_sample.txt`、`operator_id=2`、`auto_extract=true`），再 `GET /api/zenan/sources/{source_id}`
- 期望：`name=林晓雨`、`gender=female`、`age=22`、`intended_country=新加坡`、`intended_major=计算机`、`budget=30万`、`ielts=6.5`；`timeline` 为歧义字段并带候选值与复核提示；手机号/邮箱掩码。

### ZN-03 规则引擎与产品匹配
完整画像：
```json
{"fields":{"age":23,"education":"bachelor_graduated","budget":30,"ielts":6.5,"intended_country":"新加坡","intended_major":"计算机","core_demand":["读研深造"],"gender":"M","school":"星海大学","major":"计算机专业","gpa":85},"source_type":"agent_chat","record_snapshot":false}
```
- `POST /api/zenan/profile/engine/evaluate`，body 同上
- `POST /api/zenan/recommendation/recommend`，body 加 `"top_n":3,"view":"external","include_not_matched":true`
- 去掉硬门槛字段重试：复制上述 `fields`，删除 `education` 后再次调用 recommend
- 期望：完整时匹配通过；删除 `education` 后产品 `eligibility=needs_info`、`eligibility_label=待补充`、`match_degree=null`，并返回 `next_questions`。

### ZN-04 意向客户录入
测试文本（唯一合成数据，用前可改手机号避免与历史数据重复）：
```text
我叫周雨桐，女，24岁，本科毕业，电话 13800009901，邮箱 zhouyutong@example.com，想去新加坡读硕士，申请计算机专业，预算30万，计划2026年9月入学。
```
1. `POST /api/zenan/leads/intake/preview`：`{"text":"<上面文本>","operator_id":4,"operator_role":"employee"}`
2. `POST /api/zenan/write-ops/preview`：
```json
{"action_id":"crm.lead.create","params":{"customer_name":"周雨桐","contact_info":"13800009901 / zhouyutong@example.com","gender":"F","age":24,"education_level":"本科毕业","intended_country":"新加坡","intended_major":"计算机","source_channel":"referral","owner_employee_id":4,"allow_duplicate":false,"background_info":"{\"budget\":\"30万\",\"timeline\":\"2026年9月入学\",\"core_demand\":\"新加坡计算机硕士\"}"},"conversation_id":"zn04-conv","turn_id":"zn04-t1","operator_id":4,"operator_role":"employee","reason":"客户主动咨询并同意录入","user_message":"确认录入线索","primary_model":"qwen-plus"}
```
3. `POST /api/zenan/write-ops/confirm`：`{"request_id":"<预览返回>","confirm_token":"<预览返回>","confirm_turn_id":"zn04-t2","conversation_id":"zn04-conv","operator_id":4,"operator_role":"employee","user_confirmation":"确认录入"}`
4. `GET /api/zenan/leads/{lead_id}?operator_id=4&operator_role=employee`、`GET /api/zenan/leads/{lead_id}/history?operator_id=4&operator_role=employee`
- 期望：确认且审计 approved 后才有线索；回执 `receipt_no`、`owner_employee_id=4`、历史含 `create: new`；列表/详情中手机邮箱掩码。

### ZN-05 意向客户查询
- `GET /api/zenan/leads?operator_id=4&operator_role=employee&status=new&intended_country=新加坡`
- `GET /api/zenan/leads?operator_id=9&operator_role=employee`
- `GET /api/zenan/leads/{lead_id}?operator_id=9&operator_role=employee`（跨员工查看应 403/4030）
- `POST /api/zenan/leads/search`：`{"query":"我的新线索","operator_id":9,"operator_role":"employee","limit":20}`、`{"query":"看看新加坡新线索","operator_id":4,"operator_role":"employee"}`
- 现有种子数据可用：员工 4 持有线索 31（黄嘉怡，new，新加坡），员工 9 持有线索 36（new，新加坡），经理 2 持有线索 57（孙子涵57，contacting，德国）。
- 已修复：`{"query":"德国 contacting 的线索","operator_id":2,"operator_role":"manager"}` 不再解析出 `name=contacting`，可正常命中；也可用 `{"query":"德国 跟进中 的线索","operator_id":2,"operator_role":"manager"}` 或 GET 参数 `status=contacting&intended_country=德国`。

### ZN-06 状态更新
用 ZN-04 新建的 `lead_id`（员工 4 名下，状态 new）：
1. `POST /api/zenan/write-ops/preview`：
```json
{"action_id":"crm.lead.update_status","params":{"lead_id":<id>,"target_status":"contacting"},"conversation_id":"zn06-conv","turn_id":"zn06-t1","operator_id":4,"operator_role":"employee","reason":"客户已电话沟通，进入跟进","user_message":"确认更新线索状态","primary_model":"qwen-plus"}
```
2. confirm（同上流程，`confirm_turn_id=zn06-t2`）。
3. 无原因流失：preview `{"lead_id":<id>,"target_status":"lost"}`（不传 `lost_reason`）→ 应被拒。
4. `GET /api/zenan/leads/{lead_id}/history?operator_id=4&operator_role=employee` → 应看到 new→contacting 记录。

### ZN-07 二次确认与独立审计
用同一个 `lead_id`：
1. 取消样本：preview（`target_status=qualified`，`turn_id=t1`）→ `POST /api/zenan/write-ops/cancel` body `{"request_id":"<rid>","conversation_id":"zn07-conv","turn_id":"t2","operator_id":4,"operator_role":"employee","reason":"取消本次预案"}` → 再 confirm 该 `rid` 应 409。
2. 正常确认 + 重复确认：preview（`target_status=qualified`，`turn_id=t4`）→ confirm（`t5`）→ 再 confirm 同一 `rid/token`，期望幂等返回且业务表/日志不重复。
3. 审计拒绝样本：preview（`target_status=signed`，`primary_model":"deepseek-v4-flash"`，`reason":"客户确认报名并签署协议"`）→ confirm 期望 4003 `AUDIT_MODEL_SAME_AS_PRIMARY`，无业务变更。
4. 核对业务表与 `write_operation_log`（状态、审计字段）以及 `ai_audit_log`。

### ZN-08 查重与归并
前置数据：同名同手机号两条线索。可先用 ZN-04 创建线索 A（如 周雨桐 / 13800009901）；再直接 SQL 造线索 B 和 B 的跟进记录：
```sql
INSERT INTO crm_lead(customer_name, contact_info, gender, age, education_level, intended_country, intended_major, source_channel, status, owner_employee_id, remark, background_info, is_merged, create_time, update_time)
VALUES ('周雨桐','13800009901','F',24,'本科毕业','新加坡','计算机','referral','new',4,'ZN-08 测试来源线索','{"note":"ZN-08 duplicate source"}',0,NOW(),NOW());
-- 记下上面的 id 作为 B；再插入 B 的跟进记录
INSERT INTO crm_follow_up(lead_id, employee_id, follow_type, content, next_plan, create_time)
VALUES (<B> ,4,'phone','ZN-08 来源线索跟进记录：已电话确认需求','下周发送项目手册',NOW());
```
1. `POST /api/zenan/dedupe/check`：`{"customer_name":"周雨桐","contact_info":"13800009901","limit":20}` → 期望 `is_duplicate=true`、`match_level=exact`、`suggested_action=confirm_merge`、`matched_by=["name","phone"]`；此接口只读。
2. `POST /api/zenan/write-ops/preview`：`{"action_id":"crm.lead.merge","params":{"source_lead_id":<B>,"target_lead_id":<A>},"conversation_id":"zn08-conv","turn_id":"zn08-t1","operator_id":4,"operator_role":"employee","reason":"两名同名同手机号重复线索，保留主记录，合并来源线索并迁移跟进记录","user_message":"确认合并重复线索","primary_model":"qwen-plus"}`
3. confirm → 期望 `merged=true`、`moved_follow_ups=1`、`merge_log_id` 有值；`crm_lead` 中 B 为 `is_merged=1, merged_into_id=<A>` 且保留；`crm_follow_up` 原 B 的跟进记录 `lead_id` 变为 A；`customer_merge_log` 新增一条；再次 dedupe/check 只剩 A。

### ZN-09 脱敏与内部研判隔离
- 线索列表/详情：用含手机和邮箱的 `contact_info`（如 `13800003333 / test.user@example.com`）创建线索后，`GET /api/zenan/leads?operator_id=4&operator_role=employee` 与 `GET /api/zenan/leads/{id}` 应显示 `138****3333 / t***@example.com`。
- 对外推荐：`POST /api/zenan/recommendation/recommend` 用 ZN-03 的完整画像 + `"phone":"13800003333","email":"test.user@example.com"`，分别 `view=external` 与 `view=internal`。
- 期望（依据用例）：手机与邮箱均掩码；external 不出现 `dimensions/rule_id/fit_score/tier/weights/score_model_source/missing_fields/match_degree/match_label` 等内部字段，也不返回 `eligibility=not_matched` 的产品（`include_not_matched=true` 在 external 下也不生效）；internal 才返回上述字段与不符合产品。

### ZN-10 批量部分失败与重试

方式 A（Excel，用例原路径）：表头 `姓名,手机号,意向国家`，正常行 `周雨桐,13800009901,新加坡`、`陈一,13800009902,德国`；再放一行缺姓名或缺手机号/邮箱的失败行（如 `,13800009903,英国`）。上传：
`POST /api/zenan/batch/jobs/excel`（multipart：`file=zn10_failrow.xlsx`、`run_async=false`、`created_by=2`、`created_role=manager`）。
注：缺姓名或缺手机号/邮箱的行判失败并进失败清单（错误含“缺少必填字段”），正常行成功，任务 `partial_success`；失败清单可查看、可导出，重试只重跑失败条目。

方式 B（更直观，JSON 接口）：`POST /api/zenan/batch/jobs`：
```json
{"job_type":"extract_source","items":[{"text":"我叫周雨桐，女，24岁，本科毕业，电话 13800009901，想去新加坡读计算机硕士"},{"text":"我叫陈一，男，23岁，本科在读，电话 13800009902，想去德国读机械"},{"foo":"bar"}],"run_async":false,"created_by":2,"created_role":"manager"}
```
- 期望：`job.status=partial_success`、`total=3, succeeded=2, failed=1`；失败条目报“条目缺少可处理的输入（text / record / 文件 / source_id）”。
- 查看：`GET /api/zenan/batch/jobs/{job_id}`、`GET /api/zenan/batch/jobs/{job_id}/failed-items`
- 重试仅失败条目：`POST /api/zenan/batch/jobs/{job_id}/retry`，body `{"run_async":false}`（或指定 `item_ids`）→ 失败条目 `attempts` 递增，成功条目不变且不重复。
- 失败清单下载：`GET /api/zenan/batch/jobs/{job_id}/failures/export`（xlsx，表头：序号/条目/错误原因/尝试次数/完成时间；响应头 `x-batch-failed-count`、`Content-Disposition` 文件名 `batch_{job_id}_failures.xlsx`）。
