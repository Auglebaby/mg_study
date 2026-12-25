# 紫南同学 · 演示样例数据

> 全部为**虚构数据**，仅用于演示与测试。手机号、邮箱在界面与接口返回中默认脱敏。
> 生成脚本：`scripts/gen_zenan_demo_samples.py`（`python scripts/gen_zenan_demo_samples.py` 可完整重建下面 3 份文件）。

## 文件清单

| 文件 | 类型 | 内容 | 适合演示 |
| --- | --- | --- | --- |
| `zenan_文本咨询样例.txt` | 文本 | 一条带标签的咨询记录：周予安 / 21 岁 / 南京信息工程大学软件工程 / GPA 3.4 / 雅思 6.5 / 意向新加坡+德国硕士 / 预算 20-30 万/年 / 2027 秋季 | 文本抽取、入线预览、建线索 |
| `zenan_批量导入样例.xlsx` | Excel | 4 行客户（林知远、苏曼琪、陈嘉豪、许若溪），17 列模板字段齐全（含原始描述） | 工作台 Excel 直接上传、批量任务导入 |
| `zenan_简历样例.pdf` | PDF 简历 | 林知远的中文简历：个人信息 / 教育背景 / 语言能力 / 实习经历 / 留学意向 | PDF 文件上传与简历抽取（带页码 evidence） |
| `zenan_演示导入样例.csv` | CSV | 2 行最小示例（林知远、苏曼琪） | 模板格式对照、CSV 导入 |

## 工作台演示路径

入口：`http://127.0.0.1:8000/workbench/#zenan` →「信息源与抽取」（员工账号即可，如陈顾问）。

1. **文本**：打开 `zenan_文本咨询样例.txt` 复制全文 → 粘贴到「文本信息源」→ 点「仅做抽取测试（不落库）」。
   预期：出现「最近一次抽取结果」表，23 个字段中约 18 个有值（姓名=周予安、手机号=139****1111、学历=bachelor_graduated、意向国家/地区=新加坡……），无值字段显示 `—`。
   - 想落库就点「提交文本并抽取」；想在下方信息源列表看到记录可再点「刷新信息源」。
2. **Excel**：在「文件 / Excel 信息源」选择 `zenan_批量导入样例.xlsx` → 点「上传文件并抽取」。
   预期：提示「Excel 已入库：共 4 行」，并显示「Excel 入库结果（4 行）」表（行号 2–5、信息源 #编号、解析状态 success、姓名、手机号、抽取字段数 17–18）。
3. **PDF 简历**：选择 `zenan_简历样例.pdf` → 点「上传文件并抽取」。
   预期：提示「文件已入库并抽取（信息源 #编号）」，并显示 23 字段抽取表（姓名=林知远、手机号=139****0011、邮箱=l***@example.com、学历=bachelor_graduated、意向国家/地区=新加坡、意向学位=master、时间线=2027-09 等）。
4. **语音**：点「浏览器录音转文字」，允许麦克风后对着说话；识别出的文字会写入文本框，**不会自动提交**，检查后再点「提交文本并抽取」。
   - 仅 `http://127.0.0.1` / `localhost` 或 `https://` 等安全上下文可用；公网 HTTP IP 访问时浏览器不提供语音识别，工作台会给出提示，不会回退为上传音频。

## 接口快速验证

```powershell
# 登录拿会话 token（工作台同款）
$login = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/junqin/auth/demo-login" `
  -ContentType "application/json" -Body '{"role_code":"employee","portal_scope":"workbench"}'
$token = $login.data.session_token
```

```python
# Python 示例（推荐，避免 PowerShell 5.1 中文 JSON 编码问题）
import httpx
from pathlib import Path

base = "http://127.0.0.1:8000"
token = httpx.post(f"{base}/api/junqin/auth/demo-login",
                   json={"role_code": "employee", "portal_scope": "workbench"}).json()["data"]["session_token"]
h = {"X-Session-Token": token}

# 1) 文本抽取（不落库）
text = Path("docs/样例数据/zenan_文本咨询样例.txt").read_text(encoding="utf-8")
r = httpx.post(f"{base}/api/zenan/extraction/extract", headers=h,
               json={"text": text, "operator_id": "4"}, timeout=60)
print(r.json()["data"]["fields"]["name"]["value"])   # -> 周予安

# 2) PDF 简历上传并抽取
with open("docs/样例数据/zenan_简历样例.pdf", "rb") as f:
    r = httpx.post(f"{base}/api/zenan/sources/file", headers=h,
                   data={"auto_extract": "true", "operator_id": "4"},
                   files={"file": ("zenan_简历样例.pdf", f, "application/pdf")}, timeout=90)
print(r.json()["data"]["parse_result"]["extraction"]["fields"]["intended_country"]["value"])  # -> 新加坡

# 3) Excel 上传（4 行，返回 items[]）
with open("docs/样例数据/zenan_批量导入样例.xlsx", "rb") as f:
    r = httpx.post(f"{base}/api/zenan/sources/file", headers=h,
                   data={"operator_id": "4"},
                   files={"file": ("zenan_批量导入样例.xlsx", f, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}, timeout=90)
data = r.json()["data"]
print(data["total"], [it["fields"]["name"]["value"] for it in data["items"]])  # -> 4 ['林知远', '苏曼琪', '陈嘉豪', '许若溪']
```

## 常见问题

- **抽取结果里 `major` 标 `ambiguous`？** 文本里「专业：软件工程」与「意向专业」等同时出现，规则通道保留候选并标冲突，属预期行为；切真实 Dify 后会走 LLM 合并。
- **上传后页面没刷新出结果？** 点「刷新信息源」；工作台是本地网关直出，改 JS 后需 `Ctrl+Shift+R` 强制刷新一次。
- **Excel 上传提示权限/404？** 确认用的是工作台员工账号登录（`/api/junqin/auth/demo-login`），并已过网关 `8000` 而非直连 `8002`。
- **样例会不会覆盖真实数据？** 不会。每次上传是新增 `customer_source` 记录；演示前可先在「线索与推荐」搜名字确认没有重复客户。

## 相关使用说明

- `docs/模块功能使用说明/M1-01-M1-02_多格式输入与信息抽取_使用说明.md`（§3.5 浏览器录音转文字、§3.6 演示样例数据）
- `docs/模块功能使用说明/M1-10_批量任务与失败处理_使用说明.md`
- `docs/模块功能使用说明/M3-01_意向客户录入_使用说明.md`
