import { qimeiHub } from './qimei-hub.js?v=20261223-full-demo-v6'
import { api, blobApi } from './api.js?v=20261223-full-demo-v6'
import { start } from './auth.js'
import { resetSession, sessionSignal } from './storage.js'
import { button, el } from './ui.js'
import { today, assistant, manage, leads, org, integration } from './modules.js?v=20261223-full-demo-v6'
import { DEMO_PROFILE, isFullDemo } from './demo-api.mjs?v=20261223-full-demo-v6'
import { zenan } from './zenan.js'

const icons = {
  lifecycle: 'M4 3h16v18H4zM8 3v18M11 8h6m-6 4h6',
  today: 'M3 5h18v16H3zM7 3v4m10-4v4M3 10h18M7 14h3m4 0h3M7 17h3',
  daily: 'M5 3h14v18H5zM8 3v3m8-3v3M8 10h8M8 14h8M8 18h5',
  assistant: 'M4 4h16q2 0 2 2v10q0 2-2 2H9l-6 4v-4q-1 0-1-2V6q0-2 2-2ZM7 9h10M7 13h6',
  manage: 'M2 9l10-5 10 5-10 5zM6 11v6q6 4 12 0v-6M22 9v7',
  leads: 'M3 5h18v15H3zM14 10h4m-4 4h3M6 16q3-5 6 0M11 10a2 2 0 1 1-4 0 2 2 0 0 1 4 0',
  org: 'M9 3h6v5H9zM12 8v4M5 16v-4h14v4M2 16h6v5H2zM16 16h6v5h-6z',
  reports: 'M5 3h14v18H5zM8 8h8M8 12h8M8 16h5',
  integration: 'M4 8h16l-5-5M20 16H4l5 5',
  zenan: 'M4 5h16v14H4zM4 9h16M8 13h3m2 0h3M8 16h8'
}

// 俊杰报告与看板的挂载点：页面、样式和请求逻辑由俊杰目录提供，按需加载，
// 不改变其他菜单的渲染与数据流；俊杰服务不可用也不会影响工作台其余功能。
async function junjieReports(root, ctx) {
  root.replaceChildren(el('p', 'muted', '正在加载俊杰报告与看板…'))
  try {
    const { reportCenter } = await import('/api/junjie/ui/integration/report-center.js?v=20261223-full-demo-v6')
    if (ctx.signal.aborted) return
    root.replaceChildren()
    reportCenter(root, ctx)
  } catch (error) {
    if (ctx.signal.aborted) return
    const retry = el('button', '', '重新加载')
    retry.type = 'button'
    retry.addEventListener('click', () => location.reload())
    root.replaceChildren(el('p', 'notice', '俊杰报告入口暂不可用，请确认俊杰服务已启动后刷新重试。'), retry)
  }
}

// 俊杰员工日报：真实读写只由俊杰后端校验，工作台只提供菜单、今日入口与会话转发。
async function junjieDaily(root, ctx) {
  root.replaceChildren(el('p', 'muted', '正在加载员工日报…'))
  try {
    const { dailyReports } = await import('/api/junjie/ui/integration/daily-report.js?v=20261223-full-demo-v6')
    if (ctx.signal.aborted) return
    root.replaceChildren()
    dailyReports(root, ctx)
  } catch (error) {
    if (ctx.signal.aborted) return
    const retry = el('button', '', '重新加载')
    retry.type = 'button'
    retry.addEventListener('click', () => location.reload())
    root.replaceChildren(el('p', 'notice', '员工日报入口暂不可用，请确认俊杰服务已启动后刷新重试。'), retry)
  }
}

// M0-04 审计日志：仅管理员菜单可见，真实权限仍由俊杰后端每次校验。
async function junjieAudit(root, ctx) {
  root.replaceChildren(el('p', 'muted', '正在加载审计日志…'))
  try {
    const { auditConsole } = await import('/api/junjie/ui/integration/audit-console.js?v=20261222-audit-ledger-v6')
    if (ctx.signal.aborted) return
    root.replaceChildren()
    auditConsole(root, ctx)
  } catch (error) {
    if (ctx.signal.aborted) return
    root.replaceChildren(el('p', 'notice', '审计日志入口暂不可用，请确认俊杰服务已启动后重试。'))
  }
}

function navLink(key, label, active, action) {
  const link = el('a', '', label)
  link.href = '#' + key
  if (action) link.dataset.action = action
  if (active) link.setAttribute('aria-current', 'page')
  if (icons[key]) {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg')
    svg.setAttribute('viewBox', '0 0 24 24')
    svg.setAttribute('aria-hidden', 'true')
    const path = document.createElementNS(svg.namespaceURI, 'path')
    path.setAttribute('d', icons[key])
    svg.append(path)
    link.prepend(svg)
  }
  return link
}

function enter(profile) {
  const session = sessionSignal()
  const demo = isFullDemo()
  const can = action => profile.capabilities.includes(action)
  const has = code => profile.visible_modules.includes(code)
  const pages = [
    ['today', '今日待办与消息', today],
    ['admin', 'manager', 'team_leader', 'employee'].includes(profile.role_code) && ['daily', '员工日报', junjieDaily],
    can('assistant.chat') && ['assistant', '企业助手', assistant, 'assistant.chat'],
    has('manage') && ['manage', '学生综管', manage],
    has('manage') && ['employee','team_leader','manager','admin'].includes(profile.role_code) &&
      ['lifecycle','留学档案',qimeiHub],
    has('M1') && ['leads', '客户研判', leads],
    ['employee', 'team_leader', 'manager', 'admin'].includes(profile.role_code) &&
      ['zenan', '紫南客户运营', zenan],
    // 组织目录与报告均按俊杰后端复核内部员工身份；普通员工基础模块未含 M5，也可只读查看。
    ['admin', 'manager', 'team_leader', 'employee'].includes(profile.role_code) && ['org', '组织与报告', org],
    // 已登录的内部员工都可进入报告模块；能看哪些报告、看板与操作由俊杰后端按角色逐次校验。
    // 普通员工的基础模块清单未含 M5，因此这里不再以 M5 作为员工只读入口的前端前置条件。
    ['admin', 'manager', 'team_leader', 'employee'].includes(profile.role_code) && ['reports', '智能报告与看板', junjieReports],
    profile.role_code === 'admin' && ['audit', '审计日志', junjieAudit],
    can('integration.manage') && ['integration', '集成与对账', integration, 'integration.manage']
  ].filter(Boolean)
  const tabs = [
    can('leave.view') && ['leave', can('leave.approve') ? '请假审批' : '请假记录', 'leave.view'],
    can('feedback.view') && ['feedback', '工单跟进', 'feedback.view'],
    can('score.view') && ['scores', '成绩管理', 'score.view'],
    ['enroll', '签约与发码']
  ].filter(Boolean)
  const chat = { turns: [], conversation: null }
  const main = document.querySelector('main')
  const banner = demo ? el('div', 'demo-ribbon', el('strong', '', '全量演示模式'), el('span', '', '当前页面的全部数据、AI 回复与办理回执均为浏览器内的模拟结果，不会查询业务数据库、调用真实模型或提交业务操作。'), button('退出演示', () => {
    import('./auth.js').then(({ leaveFullDemo }) => leaveFullDemo())
  })) : null
  let current

  function route() {
    current?.abort()
    current = new AbortController()
    const signal = AbortSignal.any([session, current.signal])
    const [key, requested, ...extra] = location.hash.slice(1).split('/')
    const match = pages.find(([id]) => id === key)
    const valid = match && !extra.length && (requested === undefined ||
      (key === 'manage' && tabs.some(([id]) => id === requested)) ||
      (key === 'daily' && /^\d{4}-\d{2}-\d{2}$/.test(requested)))
    const [page, label, render] = valid ? match : pages[0]
    if (!valid) history.replaceState(null, '', '#' + page)
    const tab = page === 'manage' ? requested || tabs[0][0] : null
    const nav = el('nav', 'menu')
    nav.setAttribute('aria-label', '工作台')
    for (const [id, title, , action] of pages) nav.append(navLink(id, title, id === page, action))
    const heading = el('h1', '', label)
    heading.tabIndex = -1
    const date = new Date().toLocaleDateString('zh-CN', { dateStyle: 'full', timeZone: 'Asia/Shanghai' })
    const panel = el('section', 'panel', el('div', 'spread heading', heading, el('span', 'muted', date)))
    if (tab) {
      const bar = el('nav', 'tabs')
      bar.setAttribute('aria-label', '学生综管')
      for (const [id, title, action] of tabs) bar.append(navLink('manage/' + id, title, id === tab, action))
      panel.append(bar)
    }
    const root = el('div', 'stack')
    panel.append(root)
    // One visible, persistent notice makes the simulated scope unambiguous on every page.
    if (banner) { if (banner.parentNode) banner.remove(); main.replaceChildren(banner, el('div', 'desk', nav, panel)) }
    else main.replaceChildren(el('div', 'desk', nav, panel))
    document.title = label + ' · 镁学工作台'
    heading.focus({ preventScroll: true })
    window.scrollTo(0, 0)
    async function request(path, options) {
      try {
        return await api(path, { ...options, signal })
      } catch (error) {
        if (!signal.aborted && error.status === 401) {
          resetSession()
          document.querySelector('#account').replaceChildren()
          main.replaceChildren('登录已失效，请重新登录。')
          location.reload()
        }
        throw error
      }
    }
    render(root, { api: request, blobApi, can, tab, signal, chat, role: profile.role_code, userId: profile.user_id,
      allowsTab: id => has('manage') && tabs.some(([name]) => name === id),
      requested: page === 'daily' ? requested : undefined })
  }

  window.addEventListener('hashchange', route, { signal: session })
  route()
}

window.addEventListener('pageshow', event => {
  if (event.persisted) location.reload()
})
start(enter)
