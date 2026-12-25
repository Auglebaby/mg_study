# LQ 本地编码兼容与政策检索修复

## 0. 现在是什么状态
本机项目查询恢复 200，多意图可在“继续”后列活动。澳洲预算20万返回0项，新加坡返回3项。申请要求正确进入政策问答。名称缺失仍待恢复。公网未改动。

## 1. 文件在哪
代码位于 backend/lvqing_service/models.py、services/intent_service.py、services/knowledge_service.py。新增测试为 backend/lvqing_service/tests/test_local_regressions.py。无需 DDL。恢复候选在 deliverables/本机名称恢复预览.json。

## 2. 怎么跑起来
仓库根目录 PowerShell 激活 conda activate s_py311，执行 python -m uvicorn backend.lvqing_service.main:app --host 127.0.0.1 --port 8003。本次启动禁用自动入库和种子写入，HF_HUB_OFFLINE=1 使用本机缓存的 BGE 模型。模型未缓存时需先准备模型。

## 3. 怎么用
GET /api/lvqing/projects，无参数。本次实际返回 HTTP 200、code=0 和22个在招项目，名称仍为空。
POST /api/lvqing/recommend 可传 education、country、budget_max。实际澳洲20万返回 recommendations=[]。预算负数预期 HTTP 400、code=4001。
POST /api/lvqing/chat/message 传 message、session_id。“申请要求”识别为 policy_query。模型答复仍须核对来源与时效。
GET /api/lvqing/knowledge/search?query=公司地址 仅在公司与FAQ类别找资料，支持既有 category、min_score 等参数。

## 4. 接真实环境
连接、Dify密钥继续从服务 .env 读取。本次未修改凭证。MySQL项目 tags 字段协商 utf8mb4，但底层含GBK字节，JSON直接读取触发Unicode解码错误并破坏连接状态。兼容类型读取时转换为二进制后按UTF-8、GB18030解析，写入仍保持JSON类型，不修改既存数据。

## 5. 业务代码怎么调用
仓库根目录 s_py311 可执行以下最小示例。前端推荐入口可调用，聊天统一走客服接口。
```python
import httpx
r = httpx.post("http://127.0.0.1:8003/api/lvqing/recommend",
               json={"country": "澳洲", "education": "本科", "budget_max": 200000})
print(r.status_code, r.json()["code"])
```

## 6. 常见问题
项目包序号异常伴随Unicode错误时，检查 tags 原始字节编码。恢复后仍名称空，属于数据缺失。启动迟迟不监听，检查 BGE 模型预热与本机缓存。未匹配项目返回空列表是正常结果。

## 7. 行为边界
编码兼容仅针对项目标签。GB18030兼容不能恢复已被清空的字段，也不代表所有历史文本已修复。活动和项目名称共43条候选，来自种子文件，仅为恢复预览，需核对业务身份、明确确认并审计approved后写库。审计不使用Mock批准真实写入。

## 8. 验收清单
- [x] 项目列表及推荐不再500。
- [x] 多意图继续后列活动。
- [x] 申请要求进入政策问答。
- [ ] 活动与项目缺失名称恢复。
- [ ] 公网部署commit确认及后续公网验收。

## 9. 改动后如何回归
仓库根目录，conda activate s_py311 后执行 python -m pytest backend/lvqing_service/tests -q。修改编码类型、意图规则或检索筛选后运行对应新增回归。隔离测试使用 SQLite 和模拟外部服务，真实 MySQL 及 Dify 另以本机 HTTP 请求验证。本次全套回归 103 项通过。
