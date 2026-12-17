import { esc, icon, action, date, roles, tabs, form, field, input, empty, badge } from './ui.js'
import { titles } from './business.js'

const demos = { student: '张明宇', team_leader: '林班主任', manager: '张经理', admin: '系统管理员' }
const services = {
  leave: '请假中心', feedback: '售后投诉', manage: '学生业务综管',
  integration: '系统集成', chat: 'Dify 助手',
}
const future = {
  M1: ['客户研判', '杨泽楠'], M2: ['客服 Agent','吕庆、文浩'],
  M3: ['企业其他助手','泽楠、俊杰、文浩'], M4: ['学生其他助手','齐镁'], M5: ['智能报告','俊杰'],
}
const logo = '<img src="/junqin_web/assets/logo.svg" alt="" width="36" height="36">'
const brand = '<div class="brand"><img src="/junqin_web/assets/sail.svg" alt="" width="40" height="40">远帆留学</div>'

export function home(role) {
  return role === 'student' ? 'leave' : 'manage'
}
export function noticeTarget(note) {
  const view = { student_admin_service: 'leave', student_feedback_ticket: 'feedback', student_score: 'scores' }[note.related_type]
  return view && note.related_id ? { view, id: note.related_id } : null
}
function noticeList(notes, todos = false) {
  if (!notes.length) return empty(todos ? '暂无待办。' : '暂无通知。审批进度和处理结果将在这里更新。','bell')
  return notes.map(n => {
    const target = noticeTarget(n)
    const state = { pending:'待处理', in_progress:'进行中', done:'已完成', cancelled:'已取消' }
    const text = `<strong>${esc(n.title)}</strong> ${todos ? badge(n.status,state[n.status]) : ''}
      <p>${esc(todos ? n.description : n.content)}</p>
      ${target ? `<div>查看详情 ${icon('arrow',15)}</div>` : ''}`
    const card = target ? action(todos ? 'todo' : 'note', text, 'notice-card', `data-id="${Number(n.id)}"`)
      : `<div class="notice-card">${text}</div>`
    return `<article><time>${date(n.create_time)}</time>${card}</article>`
  }).join('')
}

export function mailbox(s, current = 'notes') {
  const todos = current === 'todos'
  const nav = s.role === 'student' ? '' : tabs({ notes:'站内通知', todos:'我的待办' },current,'mailbox')
  return nav + `<section class="notices">${noticeList(todos ? s.todos : s.notes,todos)}</section>`
}

function identity({ user, compact }) {
  const avatar = !compact && user.role_code === 'student' && user.real_name === '张明宇'
    ? '<img class="avatar" src="/junqin_web/assets/profile.svg" width="38" height="38" alt="">'
    : `<span class="avatar">${esc(user.real_name.slice(0,1))}</span>`
  return `<span class="identity">${avatar}
    <span><strong>${esc(user.real_name)}</strong><small>${roles[user.role_code]}</small></span></span>`
}
const demoButtons = role => tabs(demos, role, 'role')
export function account(s) {
  return `<div class="account">${s.user ? identity(s) : ''}
    <h3>切换演示身份</h3>${demoButtons(s.role)}
    ${action('login',icon('user')+' 登录账号','outline')}
    ${s.mode === 'WECHAT_SANDBOX' ? action('oauth','绑定微信账号','soft') : ''}
    ${s.compact ? `<p class="hint">公众号通道 · ${s.mode === 'WECHAT_SANDBOX' ? '微信测试号' : '本地模拟'}</p>` : ''}</div>`
}

export function signin(type = 'sms') {
  const sms = field('手机号',input('phone','type="tel" inputmode="numeric" autocomplete="tel" required maxlength="11" pattern="1[0-9]{10}" placeholder="请输入 11 位手机号"'))
    + `<div class="field"><span><label for="sms-code">短信验证码</label></span>
      <div class="code">${input('code','id="sms-code" inputmode="numeric" autocomplete="one-time-code" maxlength="6" pattern="[0-9]{6}" required')}
      ${action('send','获取验证码','soft')}</div></div>`
  const password = field('账号',input('username','autocomplete="username" required maxlength="64"'))
    + field('密码',input('password','type="password" autocomplete="current-password" required'))
  return ['登录',tabs({ sms: '手机号登录', password: '账号密码' },type,'login')
    + form('login',type === 'sms' ? sms : password,'登录')]
}
export function welcome(s) {
  return `<section class="welcome panel">${brand}<h2>登录留学服务工作台</h2>${account(s)}</section>`
}

const moduleIcons = { M1:'users', M2:'headset', M3:'building', M4:'book', M5:'report' }
const navLink = (page, route, label, glyph, tag = '') =>
  `<a href="#${route}" ${page === route ? 'aria-current="page"' : ''}>
    ${icon(glyph,20)}<span>${label}</span>${tag ? `<small>${tag}</small>` : ''}
  </a>`

export function webLayout(s, html) {
  const student = s.role === 'student'
  const nav = { ...services, scores: '我的成绩' }
  const order = student ? ['leave','feedback','scores','chat']
    : s.role === 'admin' ? ['manage','integration','chat'] : ['manage','chat']
  const label = nav[s.page] || future[s.page]?.[0] || '首页'
  const more = Object.hasOwn(future, s.page) || !s.hideMore
  return `<a class="skip" href="#content">跳到主要内容</a>
    <aside id="sidebar">${brand}
      <nav aria-label="工作台导航">
        <p class="section-label">工作台</p>
        ${order.map(k => navLink(s.page,k,nav[k],k)).join('')}
        <details class="other-services" ${more ? 'open' : ''}>
          <summary class="section-label">更多模块 ${icon('down',15)}</summary>
          ${Object.entries(future).map(([k,[name]]) => navLink(s.page,k,name,moduleIcons[k],k)).join('')}
        </details>
      </nav>
      <a class="mp-entry" href="/wechat_app/" target="_blank" rel="noopener">
        <span>${icon('wechat',21)}</span>公众号模拟器 ${icon('external',16)}
      </a>
    </aside>
    <button class="veil" aria-label="关闭导航" data-action="menu" tabindex="-1"></button>
    <section id="workspace">
      <header class="bar">
        ${action('menu',icon('sidebar',20),'quiet hamburger','aria-controls="sidebar" aria-label="切换导航"')}
        <div class="crumb">服务工作台 ${icon('arrow',14)}<strong>${label}</strong></div>
        <div class="role-switch"><span>${icon('swap',16)}演示身份</span>${demoButtons(s.role)}</div>
        ${action('login',icon('login',17)+'登录','quiet login')}
        ${action('notifications',icon('bell',21) + (s.notes.length ? '<i></i>' : ''), 'quiet bell','aria-label="站内通知"')}
        ${action('account',identity(s)+icon('down',14),'profile','aria-label="切换身份"')}
      </header>
      <main tabindex="-1" id="content">${html}</main>
    </section>`
}

export function reserved(page) {
  const [name,team] = future[page] || ['未开放的服务','项目组']
  return `<section class="panel placeholder">${icon('integration',40)}<h1>${name}</h1>
    <p>${esc(page)} 模块由${team}负责。接入后将从这里跳转至独立工作台。</p>
    <strong>预留入口</strong></section>`
}

export function mpLayout(s, html) {
  const owner = s.role === 'student'
  const home = s.page === 'inbox'
  const head = home ? '留学服务智能助手' : s.page === 'chat' ? '智能助手' : titles[s.kind] || '留学服务'
  const now = new Date().toTimeString().slice(0,5)
  const menu = owner ? { leave: '请假中心', feedback: '售后投诉', scores: '我的成绩' }
    : s.role === 'employee' ? { feedback: '工单跟进' } : { leave: '请假审批', feedback: '投诉跟进', scores: '成绩管理' }
  const items = Object.entries(menu).map(([k,v]) => `<a href="#${k}">${v}</a>`).join('')
  return `<div class="phone-status"><b>${now}</b>${icon('signal',16)}<i></i></div>
    <header class="mp-head">
      ${action(home ? 'account' : 'inbox',icon(home ? 'user' : 'back',21),'quiet',`aria-label="${home ? '账号' : '返回公众号'}"`)}
      <div><strong>${head}</strong>
        ${home ? `<small>${s.mode === 'WECHAT_SANDBOX' ? '测试号模式' : '本地模拟'} · ${esc(s.user.real_name)}</small>` : ''}</div>
      ${action('account',icon('more',21),'quiet','aria-label="账号与身份"')}
    </header>
    <main class="mp-body ${home || s.page === 'chat' ? 'stream' : ''}">${html}</main>
    <nav class="mp-nav">
      <div>${action('popup',(owner ? '学生服务' : '教师办公')+icon('down',13),'','data-value="business"')}
        <div hidden id="business">${items}
          ${action('customer','微信客服（文浩）','','data-value="wenhao"')}
          ${action('customer','智能客服（吕庆）','','data-value="lvqing"')}</div></div>
      <div><a href="#chat">${icon('chat',16)} 智能助手</a></div>
      <div>${action('popup','通知与账号'+icon('down',13),'','data-value="personal"')}
        <div hidden id="personal">${action('inbox','通知消息','')}
          ${owner ? '' : action('mailbox','我的待办','','data-value="todos"')}
          ${action('account','切换身份','') + action('login','登录','')}</div></div>
    </nav>`
}

export function inbox(s) {
  return `<div class="intro">${logo}<p>${esc(s.user.real_name)}，你好！请从下方菜单进入${s.role === 'student' ? '学生服务' : '教师办公'}，或向智能助手提问。</p></div>
    <section class="notices">${noticeList([...s.notes].reverse())}</section>`
}

export { chat, integrations, logTable } from './operations.js'
