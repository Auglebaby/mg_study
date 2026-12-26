# PAGES-01 镁学 · 学院年鉴使用说明

> 2026-12-26。展示站提供项目介绍、架构探索和五角色离线演示。

## 0. 现在是什么状态

三页均可在本机静态服务或项目子路径下浏览。无需登录、数据库或 Dify。演示只用合成数据，不调用业务服务。发布工作流需在 GitHub 启用 Pages 后实际运行。Gitee 推送不会触发 GitHub Actions。

## 1. 文件在哪

以下路径和命令均相对仓库根目录。

| 内容 | 路径 |
| --- | --- |
| 主页、插图、交互 | `site/index.html`、`site/styles.css`、`site/app.js`、`site/assets/` |
| 离线演示 | `site/demo/` |
| 架构与截图来源 | `frontend/junqin_web/arch/`、`docs/junqin/prototypes/`，仅读取 |
| 构建与自检 | `site/build.py`，仅依赖 Python 标准库，无建表脚本 |
| 浏览器回归 | `site/smoke.cjs`，另需 Playwright 和 Chromium |
| 部署、业务系统说明 | `.github/workflows/deploy-pages.yml`、`README.md` |

## 2. 怎么跑起来

安装 Python 3.11 或更高版本。在仓库根目录的 PowerShell 中执行，保持窗口打开。

```powershell
python site/build.py --out _site
python -m http.server 8080 --bind localhost --directory _site
```

浏览器打开 `http://localhost:8080/`，预期看到校园版画和四项指标。按 Ctrl+C 停止。只演示业务时，也可直接在浏览器打开 `site/demo/index.html`。

## 3. 怎么用

- 首页点截图放大，按 Escape 或点关闭返回。进入架构页选中 Gateway 查看上下游，在 Dify 页筛选业务服务，或在业务链路中逐步播放。图中接口路径仅供说明。
- 学生点击待办查看文书、面试和费用。确认前先核对预览。打开 A3，九个选项对应 `visible_scopes`，会签勾选对应 `can_confirm_documents`。取消文书查看会同时关闭会签。预览后选择确认变更，再切换到监护人。若只关闭抽屉，原授权保持不变。
- 员工选择学生后可切换角色查看同一位学生。班主任和主管能查看两类预警，主管还能查看服务质量。CRM 的 `waiting_api` 表示等待接口接入，尚未送达。

在另一 PowerShell 窗口检查静态响应。成功预期为 HTTP 200，失败示例预期为 404，表示该文件未发布。本站没有业务请求体、返回字段或业务错误码。

```powershell
curl.exe -s -o NUL -w "%{http_code}" http://localhost:8080/demo/
curl.exe -s -o NUL -w "%{http_code}" http://localhost:8080/build.py
```

## 4. 接真实环境

1. 将含工作流的 master 同步到 GitHub，进入 Settings → Pages → Build and deployment，Source 选 GitHub Actions。
2. 在 Actions 中选 Deploy Mg Study Pages，选择 master 并运行，或再次推送 master。检查部署步骤返回的网址及三页导航。详见 [GitHub Pages 发布来源设置](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site)。

无需向 Pages 添加业务密钥。若要运行真实业务系统，另按根目录 README 配置。发布前另行确认仓库本身的可见性，静态产物脱敏不改变源码访问权限。

## 5. 业务代码怎么调用

在第 2 节的本地服务运行期间，可从仓库根执行以下命令打开业务链路。嵌入站内导航时从主页使用 `./arch/#chains` 和 `./demo/`，保留目录末尾斜线。

```powershell
python -m webbrowser "http://localhost:8080/arch/#chains"
```

业务系统只应把这里当作展示链接，禁止传入真实会话、档案和个人数据。

## 6. 常见问题

| 现象 | 原因 | 解决 |
| --- | --- | --- |
| 端口被占用 | 已有静态服务 | 换用其他空闲端口并同步修改网址 |
| 架构图空白 | 用文件协议打开 ES 模块 | 按第 2 节通过 HTTP 访问构建产物 |
| 截图校验失败 | 原图发生变化 | 人工复核画面及隐私，再由维护者更新构建清单 |
| 监护人不能会签 | 缺少文书查看或会签授权 | 学生在 A3 同时开启两项并确认预览 |
| 发布失败 | Pages 来源未配置或环境分支受限 | 复核第 4 节和 github-pages 环境的分支规则 |

## 7. 行为边界

权限演示按角色移除无权节点，仅用于解释交互。真实业务仍需服务端鉴权和审计。刷新会重置授权和确认记录，员工选择仅在当前标签页保留，浏览器禁用存储时仅在当前页面生效。不产生付款、推送、审批或数据库事务。构建仅复制指定公开文件，拒绝覆盖无关非空目录。禁止把仓库根目录当作 Pages 产物。

## 8. 验收清单

- [ ] 三页能在子路径访问，图片可放大，弹窗关闭后焦点恢复。
- [ ] 架构图节点、筛选、链路上一步与下一步正常。
- [ ] A3 取消不生效，确认后立即影响监护人可见内容及会签。
- [ ] 五角色切换无残留，员工选择保持，窄屏无横向滚动。
- [ ] 发布包没有内部文档、构建脚本或环境文件。

## 9. 改动后如何回归

调整站点、架构源、图片或工作流后，重跑第 2 节和第 8 节。构建成功退出码为 0，检查失败时为非零。可选自动回归需要 Node.js、Playwright 和已安装的 Chromium。保持本地服务运行，在仓库根目录执行。若当前环境可直接加载 playwright 包，省略第一行。否则替换占位路径。

```powershell
$env:PLAYWRIGHT_PATH = '<Playwright 模块绝对路径>'
node --check site/app.js
node --check site/demo/demo.js
node site/smoke.cjs http://localhost:8080/
```

使用子路径时把最后一个参数换成完整的站点目录网址，保留末尾斜线。
