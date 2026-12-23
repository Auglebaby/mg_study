# M4-07 升学咨询与 CRM 登记使用说明

## 0. 现在是什么状态

qimei 已对接泽南的预览、确认和查询接口。学生登记后由有权跟进的员工确认。只有泽南返回已执行、独立审计通过、审计编号和对应的 CRM 线索编号，页面才显示已推送。

本机整包已通过新客户建档和已有客户追加咨询两条路径。以 8000 网关和本机 MySQL 回查为准。第 10 节列出本次演示库的实际回执与限制。

## 1. 文件在哪

| 用途 | 仓库根目录下的路径 |
|---|---|
| 预览与确认 | backend/qimei_service/routers/upsell.py、backend/qimei_service/routers/crm.html |
| 业务、授权、回执核实 | backend/qimei_service/services/upsell_service.py、backend/qimei_service/services/zenan_crm.py |
| 原学生服务页面 | frontend/qimei_web/app.js |
| 依赖与配置 | backend/qimei_service/requirements.txt、backend/qimei_service/.env.example、backend/qimei_service/README.md |
| 现有本地表定义 | backend/qimei_service/models.py、backend/qimei_service/migrations.py |
| 验收脚本 | backend/qimei_service/scripts/test_crm_integration.py、backend/qimei_service/scripts/test_crm_write_ops.py、backend/qimei_service/scripts/test_service_receipts.py、backend/qimei_service/scripts/test_upsell_intent.py |

## 2. 怎么跑起来

在仓库根目录使用项目现有 Python 环境和已安装的整包依赖。首次准备环境按整包说明配置 MySQL 和各服务依赖。已有服务优先检查，不单独启动 qimei。

```powershell
python backend/junqin_service/scripts/dev_stack.py status
python backend/junqin_service/scripts/dev_stack.py start --no-mock --no-cvm --gateway-host 127.0.0.1
Invoke-RestMethod http://127.0.0.1:8000/health
```

如需加载新代码，使用相同参数将 start 改为 restart。预期六个上游均正常。健康状态不保证审计与建表完成。

## 3. 怎么用

1. 学生在真实业务视图查看升学项目，自主选择是否授权，登记咨询意向。只聊读研或查看推荐不会自动建立 CRM 线索。
2. 负责该学生的员工或经理在 http://127.0.0.1:8000/workbench/ 登录。保持同一标签页并打开 http://127.0.0.1:8000/api/qimei/upsell/crm 。
3. 选择“预览线索”，核实姓名、脱敏联系方式、项目、地区和重复提示。选“取消”不会创建客户，预览到期后自动失效。新客户由提交员工跟进。已有客户只有姓名、完整联系方式唯一匹配时才可追加咨询，须由原负责人或经理确认，不改原负责人或签约状态。
4. “核实原申请”只查询已发起的申请。出现“待核实”时不要另建一条。

所有接口以 /api/qimei/upsell 为前缀。业务请求使用统一工作台或学生登录态。响应的 code 为 0 表示请求被处理，是否写入另看 push_result.success。

| 入口 | 输入 | 结果 |
|---|---|---|
| PUT /consent | {"consent":true} 或 {"consent":false} | consent、pushed_leads。授权本身不会签发员工确认 |
| POST /leads | {"interest_type":"德国硕士咨询","intended_country":"德国"} | lead.id、lead.status、consent_required |
| GET /leads | 可选 status | items 和 total |
| POST /leads/{id}/push | {} | 首次返回 preview.request_id 和有效期。待核实的申请只返回查询结果 |
| POST /leads/{id}/push/confirm | {"request_id":"从刚才的预览中读取"} | push_result.success、lead.status、lead.zenan_lead_id |

本次追加成功响应节选为 {"code":0,"data":{"push_result":{"success":true,"status":"pushed","zenan_lead_id":1}}}。实际退订拦截示例为 {"code":4001,"message":"学生未授权本次联系","data":null}，HTTP 403。

## 4. 接真实环境

整包使用 MOCK_BASE_SERVICES=false，qimei 的 ZENAN_BASE_URL 指向本机 8002 或受信任的 HTTPS 服务。旧的 ZENAN_LEAD_PUSH_PATH 已移除。统一认证应开启，确保 qimei、泽南和俊杰使用配套的 AUDIT_SERVICE_TOKEN，俊杰需要可用的独立审计工作流和模型。密钥仅在本机受保护的配置中维护。整包启动器未向 qimei 注入审计凭证时，应由本机 qimei 环境读取相同配置。

俊杰服务从 AUDIT_DIFY_BASE_URL、AUDIT_DIFY_API_KEY 读取 M0-04 配置。内网证书需要受信任的 CA 时，AUDIT_DIFY_CA_FILE 指向本机证书文件，保留 TLS 验证。密钥和本机证书不入库。

由库负责人核对 crm_lead 的 merged_into_id、is_merged 及 write_operation_log、write_operation_event，按授权的迁移流程补齐。qimei 不自动修改其他模块表。验收时用明确授权的合成学生，在 CRM 线索详情回查编号、跟进人及来源 qimei_upsell。

## 5. 业务代码怎么调用

下列示例供有权限的员工在统一工作台浏览器控制台操作。仅对授权测试登记执行，先填写登记号，核对后手动确认。不要复制登录凭证。

```js
async function reviewLead(id) {
  if (!Number.isSafeInteger(id) || id < 1) return
  const path = '/api/qimei/upsell/leads/' + id + '/push'
  const post = async (suffix, body) => {
    const r = await fetch(path + suffix, {
      method:'POST', redirect:'error', body:JSON.stringify(body),
      headers:{'Content-Type':'application/json','X-Session-Token':sessionStorage.getItem('workbench:session')}
    })
    const reply = await r.json()
    if (reply.code !== 0) throw Error(reply.message)
    return reply.data
  }
  const {preview,lead,message} = await post('', {})
  if (!preview) return message
  if (preview.has_warnings) return '请先在 CRM 核对疑似重复记录'
  const action = preview.existing_lead_id
    ? '仅追加咨询至 CRM #' + preview.existing_lead_id + '，保留原负责人及状态？'
    : '确认新增并由本人跟进？'
  if (confirm([lead.student_name,lead.contact,lead.interest_type,lead.intended_country,action].join(' · '))) {
    return (await post('/confirm', {request_id:preview.request_id})).message
  }
}
await reviewLead(Number(prompt('已授权的测试登记号')))
```

## 6. 常见问题

| 现象 | 原因与处理 |
|---|---|
| 无法打开 | 检查整包状态与 8000 网关，使用同一工作台标签页 |
| 401 或 403 | 重新登录，检查角色、学生归属和授权，切勿代替学生同意 |
| 409 | 确认过期、资料变更或查重未通过。先核实，再重新预览 |
| 登记 503 | 检查 M0-04 配置与审计回执。不得改用模拟审计完成真实写入 |
| 预览 502 | 检查泽南服务及表结构。对端返回 500 时不显示确认按钮 |
| 结果待核实 | 原操作人查询原申请。审计待复核时联系审计负责人处理 |

## 7. 行为边界

仅传姓名、联系方式、意向国家、咨询方向、来源、登记编号和当前员工编号。对话、心理信息和自由备注不进入该推送。撤销授权会阻止后续提交，再授权不会恢复已退订登记。已进入下游的资料须由下游处理撤回。

确认凭证保存在当前进程内存中，最多十分钟，重启或切换工作进程后需重新预览。整包默认单进程，扩展时需要会话黏性或受保护的共享缓存。推送状态不明时优先回查，不能确认时保留待核实。同步建档或追加跟进的回执，不同步顾问后续活动。

## 8. 验收清单

- [x] 隔离库验证预览未写客户，确认后只创建一条，重复确认不新增。
- [x] 隔离库验证撤回、改项目、回执丢失、审计失败和编号冲突。
- [x] 本机工作台经理登录、列表、窄屏与桌面、预览失败提示、越权和退订拦截。
- [x] 本机真实审计通过后从学生登记到 CRM 入库，按编号回查并复测重复确认。

## 9. 改动后如何回归

在仓库根目录执行。授权、接口、回执或页面变更均需复测。自动化测试不连接业务库，不替代第 8 节的真实验收。

```powershell
python -B -X utf8 -m unittest discover -s backend/qimei_service/scripts -p 'test_crm*.py' -v
python -B -X utf8 backend/qimei_service/scripts/test_service_receipts.py
python -B -X utf8 backend/qimei_service/scripts/test_upsell_intent.py
node --check frontend/qimei_web/app.js
```

## 10. 本机演示库实测（2026-12-22）

整包关闭 Mock，使用演示登录，通过 HTTP 调用统一网关。M0-04 工作流使用 deepseek-v4-flash。以下编号只适用于本次本机数据库，不随代码分发。

| 场景 | 学生侧登记 | CRM 写操作 | MySQL 回查 |
|---|---|---|---|
| 已有授权登记转新客户 | #6，pushed | 操作 #2，审计 #6 approved | crm_lead #4，英国，升学规划，来源 qimei_upsell，状态 new，负责人 #2 |
| 已签约演示客户再次咨询 | #7，登记审计 #5 通过，pushed | 操作 #7，审计 #11 approved | crm_follow_up #3 关联 crm_lead #1，记录人 #2，原负责人 #4，状态 signed |

登记 #7 的原始跟进内容为「[QIMEI-7] 学生主动登记升学咨询 · 德国 · 硕士升学咨询（联调样例）」。本机库记录时间为 2026-12-22 18:29:02。

- 学生端发起员工推送返回 HTTP 403。工作人员预览只产生预案，确认后返回「已在 CRM 档案 #1 追加跟进 #3，原负责人和状态不变。」
- 再次确认返回「已推送 CRM #1，无需重复提交。」详情回查由 0 条跟进变为 1 条，同一演示客户仍只有 1 份档案。未触发通知。
- 之前操作 #3 至 #6 均已撤销，未写入跟进。审计 #10 因模型未返回可解析的 JSON 被拦截。核对无写入后重新预览，最终 #11 通过。两条业务写入的 manual_override 均为 0。
- 仅限本机演示联调，收到明确的非生产档案与保留授权后，经理可在确认接口传入 retain_demo_follow_up_for，值须等于同一次预览的 existing_lead_id，且咨询方向须标明“联调样例”。该字段只补充审计依据，不跳过审计。普通工作台不默认提交该项。
- 本机缺少可选 customer_report 表，已有客户详情返回 HTTP 200 和 report_available=false，未验证客户报告。本轮成功写入使用网关接口，未重新执行整套浏览器流程。
