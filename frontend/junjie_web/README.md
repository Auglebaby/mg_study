# junjie_web · M5-08 洞察看板

M5-08 的前端工作台。页面配置、指标元数据和业务数字均来自 `backend/junjie_service`；前端不直连数据库、不内置指标 SQL，也没有写死的报告数字。

## 启动

需要 Node.js 20+，以及已经连接 MySQL、监听 `127.0.0.1:8005` 的 junjie 服务。

```powershell
# 在仓库根目录，先启动后端（另开终端）
Set-Location backend\junjie_service
python -m uvicorn main:app --host 127.0.0.1 --port 8005

# 启动前端
Set-Location frontend\junjie_web
npm.cmd install
npm.cmd run dev
```

打开 <http://127.0.0.1:5178>。开发服务器只监听回环地址，将 `/api` 代理到 `127.0.0.1:8005`，因此无需为本地开发放开 CORS。

```powershell
npm.cmd run typecheck   # tsc --noEmit
npm.cmd test            # vitest run
npm.cmd run build       # 类型检查并构建静态资源到 dist/
npm.cmd run preview     # 预览生产构建，默认 127.0.0.1:4178；运行时需由网关/代理提供 /api
```

生产构建是纯静态资源，可直接交给同源网关托管并反向代理 `/api`。Vite 开发服务器不是生产部署件。

## 页面怎么工作

- **启动与身份**：先拉公开的 `GET /m5-08/workspace` 与 `GET /m5-08/metrics`。页面若没有已验证会话，显示“连接你的洞察看板”卡片输入会话令牌；`api.ts` 将令牌作为 `X-Session-Token` 发给受保护接口（包括看板列表、数据、历史、预览/创建/更新和摘要），不再发送 `X-User-Id`。鉴权成功并取得看板响应后，以响应的 `viewer` 展示姓名/角色/部门并决定只读或管理员操作；令牌仅存本标签页 `sessionStorage` 的 `junjie.report.session`，退出清空页面状态与令牌。仅当后端在本地 `MOCK_BASE_SERVICES=true` 时可用 `mock_admin`/`mock_manager` 等演示令牌；真实环境应输入统一登录会话，不能把演示令牌带到生产。员工和经理越权仍由服务端拒绝。
- **配置即布局**：每个 `.metric-card` 严格按已保存 `widgets` 顺序渲染，接受 `number / line / bar / pie / table`。环形图只允许百分比类已注册指标；其它计数不会被前端换算成占比。
- **真实评估**：主数据来自 `GET /m5-08/dashboards/{id}/data?report_date=YYYY-MM-DD`。折线、柱状、周期明细的历史点来自同一 `report_type` 下该组件 `metric_key` 的 `GET /m5-08/metrics/evaluate`：自然月/周向前取 6 个统计周期（含当前期），逐点求值，再用返回的 `period` 标注。每个点都是服务端 SQL 聚合结果；无值显示空点/`—`，不补零。
- **日期与刷新**：日期控件筛选当前统计期；刷新按钮立即重取，自动刷新间隔取已保存的 `refresh_interval_seconds`，0 表示仅手动。日期/退出或切换会话会中止过期请求并清空旧评估，避免串口径。页面显示取数时间；业务数字只在请求时生成，不保存为缓存事实。
- **口径透明**：“口径说明”列出服务端随评估返回的公式、描述、来源表、时间范围与参数化 SQL 模板。未注册指标不会出现在选项中；参数值由服务端绑定，浏览器不提交自由 SQL。
- **模板与自定义看板**：仓库 `sql/junjie_m5_08_seed.sql` 提供客户经营、员工日报、投诉、心理四套演示配置。仅管理员可新建/编辑：修改字段与顺序 → 调 `/dashboards/preview` 返回 `persisted=false` 的结构预览 → 用户确认后 `POST /dashboards` 或 `PUT /dashboards/{id}`。写操作只进入 `report_schedule` 的 dashboard 配置，不写业务表或 `report_generation`，不注册报告调度；没有 DELETE 接口。
- **按需 AI 解读**：点击按钮才调 `POST /m5-08/dashboards/{id}/summary`（携带会话令牌），不随自动刷新运行。它复用当前看板评估，仅向上游发送看板标题、类型、范围、注册指标当前值及口径定义。后端只接受严格四键 JSON 并重建白名单结果，再由 `numeric_guard` 对照本次服务端指标值/显式单位/评估周期校验四个文本字段；合格时 `data.summary` 是可解析的紧凑 JSON 且带 `number_guard:{passed:true,basis:"server_metric_values"}`，页面通过 `prettySummary` 格式化并显示“数字已由后端按指标原值校验”。结构/数字不合格最多重试一次（传输错误不重试），仍失败返回脱敏 `5020`，页面不展示原始推理、Markdown、违规数字或半成品；未配置 Dify 返回 `4004`。该校验不证明数字与指标名的语义搭配正确；2026-12-21 已用真实发布应用与经理会话在浏览器成功取得非空解读（3772 tokens），只读非正式参考、不落库，不能称为生产验收。本轮员工单框日报与独立日报分析入口另见 [`单框日报与AI分析使用说明`](../../docs/模块功能使用说明/M3-04_单框日报与AI分析_使用说明.md)。

## 代码地图

| 文件 | 职责 |
| :--- | :--- |
| `src/main.tsx` | React 入口与样式加载 |
| `src/App.tsx` | 启动、会话令牌入口/退出、viewer 权限展示、看板/日期/刷新状态、数据请求、抽屉与 AI 面板 |
| `src/api.ts` / `src/types.ts` | 统一 HTTP 封套、错误、取消、请求载荷归一化；后端契约类型 |
| `src/utils.ts` | 单位与原值格式、严格日期、周期/月年切换、历史周期与展示标签 |
| `src/components/Charts.tsx` | KPI、SVG 折线/柱图、占比环、周期明细与骨架屏 |
| `src/components/EditorModal.tsx` | 仅管理员的配置编辑、增删/重排/预览确认 |
| `src/components/ExplanationDrawer.tsx` | 公式、来源与只读 SQL 口径抽屉 |
| `src/components/Icons.tsx` | 内联 SVG 图标 |
| `src/styles.css` | 视觉体系与响应式；不使用外部字体/CDN |
| `src/utils.test.ts` / `src/api.test.ts` | 日期、数字、周期及提交载荷的纯函数单测 |

## 本地验收与已知边界

- `npm.cmd run typecheck`、`npm.cmd test`、`npm.cmd run build` 均由真实退出码验证。
- `scripts/e2e-acceptance.mjs` 通过本机 Edge（Playwright core）操作真实开发服务器与后端：四套母版、原始值/历史序列/顺序、身份权限、日期与刷新、口径说明、管理员预览确认新建、编辑重排/增删、整页刷新后的配置持久化、AI 未配置提示以及桌面/移动截图。它会在本地库临时建一条名称以 `E2E 验收看板` 开头的配置，并在 `finally` 调同目录 `cleanup-acceptance.py` 定向清理；清理脚本按后端 `.env` 连库、只处理该前缀的 dashboard，需要 Python 环境中已安装后端依赖。脚本仅用于本地测试，不是部署依赖，不要装进生产流水线。可用 `E2E_BROWSER_PATH`、`E2E_PYTHON`、`E2E_EVIDENCE_DIR`、`E2E_WEB_URL`、`E2E_API_URL` 覆盖默认本机路径；证据默认写入已被忽略的 `e2e-artifacts/`。本次交付的实际验收日志与截图在仓库外 `D:/DSH/`。
- 未实现正式登录、用户自助改密、生产网关或公网托管；未执行生产库迁移。M5-08 已有真实 Dify 工作流与页面成功证据，但仍仅本机只读非正式参考，不是生产上线。
