import { el, button, field, mask, stamp, ledger, load } from './ui.js'
import {
  ensureGuideStyle, GUIDE_PROMPTS, guideFailureMessage, isOnboardingIntent,
  ONBOARDING_CHAT_PATH, validateOnboardingResult
} from '/api/junjie/ui/integration/onboarding-guide.js?v=20261221-closure-v2'
import { ensureAssistantStyle } from '/api/junjie/ui/integration/assistant-center.js'
import { routeAssistantIntent } from '/api/junjie/ui/integration/assistant-router.js?v=20261221-closure-v2'
import { answerDemoOrg, isOrgDemoMode } from '/api/junjie/ui/integration/org-demo-data.js'
import { orgCenter } from '/api/junjie/ui/integration/org-center.js?v=20261223-full-demo-v6'
import { isFullDemo } from './demo-api.mjs?v=20261223-full-demo-v6'
export { manage } from './manage.js'

const todoLabels = {
  leave_approval: '请假审批', complaint_follow: '投诉跟进', confirmation: '信息确认',
  report_remind: '日报提交', custom: '其他事项', reception: '人工接待'
}
const priorities = { low: '低', medium: '中', normal: '普通', high: '高', urgent: '紧急' }
const leadStages = { new: '新线索', contacting: '跟进中', qualified: '有意向', signed: '已签约', lost: '已流失' }
const empty = text => el('p', 'empty', text)
const label = (names, key, fallback = '—') => Object.hasOwn(names, key) ? names[key] : fallback
const shanghaiDate = (now = new Date()) => new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit'
}).format(now)
function dailyEntry(text) {
  const link = el('a', 'jump jj-daily-entry', text)
  link.href = '#daily/' + shanghaiDate()
  link.dataset.action = 'daily.open'
  return link
}

// 只接受完整登记路径，不拼接任意查询参数，也不携带工作台凭据。
function target(path, ctx) {
  if (typeof path !== 'string') return
  const h5 = /^\/wechat_app\/h5\/\?view=(leave|feedback|scores)&id=[1-9]\d{0,19}$/.exec(path)
  const tab = /^\/workbench\/#manage\/(leave|feedback|scores|enroll)$/.exec(path)
  if (h5 || tab) {
    if (!ctx.allowsTab((h5 || tab)[1])) return
  } else if (!(path === '/workbench/#assistant' && ctx.can('assistant.chat'))) return
  const link = el('a', 'jump', h5 ? '查看详情' : '前往办理')
  link.href = path
  return link
}

function todoList(items, ctx) {
  if (!items.length) return empty('目前没有待处理的事项。')
  const rows = items.map(item => {
    if (item.todo_type === 'psych_alert') {
      return ['专属事项', '请在专属渠道查看', '—', '—', '—']
    }
    return [
      label(todoLabels, item.todo_type, '其他事项'),
      el('div', '', el('strong', '', mask(item.title)), target(item.target_url, ctx),
        item.todo_type === 'report_remind' ? dailyEntry('填写日报') : null),
      el('span', item.overdue ? 'danger' : '', stamp(item.due_time)),
      label(priorities, item.priority),
      item.overdue ? el('strong', 'danger', '已逾期') : item.status === 'in_progress' ? '处理中' : '待处理'
    ]
  })
  return ledger(['类别', '事项', '截止时间', '优先级', '状态'], rows)
}

export function today(root, ctx) {
  const counts = el('div')
  const todos = el('div')
  const messages = el('div')
  const notice = el('p', 'notice')
  notice.role = 'status'
  root.append(el('div', 'spread', counts, el('div', 'row', dailyEntry('填写今日日报'), button('刷新', refresh))), notice,
    el('section', 'stack', el('h2', '', '待办事项'), todos),
    el('section', 'stack', el('h2', '', '站内消息'), messages))

  function message(item) {
    const actions = el('div', 'row', target(item.target_url, ctx))
    if (!item.read_time) {
      const read = button('标为已读', async () => {
        read.disabled = true
        try {
          await ctx.api('/api/wenhao/messages/' + encodeURIComponent(item.id) + '/read', { method: 'POST' })
          refresh()
        } catch (error) {
          if (!ctx.signal.aborted) notice.replaceChildren(el('span', 'danger', error.message))
          read.disabled = false
        }
      }, 'message.read')
      actions.append(read)
    }
    return el('li', 'spread',
      el('div', 'message',
        el('div', 'row', el('strong', '', mask(item.title)),
          el('small', item.read_time ? 'muted' : 'danger', item.read_time ? '已读' : '未读'),
          el('small', 'muted', stamp(item.sent))),
        el('p', '', mask(item.content))), actions)
  }

  function refresh() {
    notice.replaceChildren()
    load(counts, async () => {
      const { open, overdue, unread } = await ctx.api('/api/wenhao/todos/summary')
      return el('div', 'counts', ...[['待办', open], ['逾期', overdue], ['未读', unread]].map(
        ([name, value]) => el('span', '', name, el('strong', name === '逾期' && value ? 'danger' : '', value))))
    }, ctx.signal)
    load(todos, async () => todoList(await ctx.api('/api/wenhao/todos?closed=false&offset=0'), ctx), ctx.signal)
    load(messages, async () => {
      const items = await ctx.api('/api/wenhao/messages?offset=0')
      return items.length ? el('ul', 'inbox', ...items.map(message)) : empty('暂无站内消息。')
    }, ctx.signal)
  }
  refresh()
}

function legacyAssistant(root, ctx) {
  const { chat } = ctx
  ensureGuideStyle()
  const history = el('div', 'transcript')
  history.role = 'log'
  history.setAttribute('aria-label', '对话记录')
  const notice = el('p', 'notice')
  notice.role = 'status'
  const input = Object.assign(el('textarea'), {
    rows: 3, required: true, maxLength: 4000, placeholder: '输入问题，按 Ctrl + Enter 发送'
  })
  const send = Object.assign(el('button', 'primary', '发送'), { type: 'submit' })
  const clear = button('清空会话', async () => {
    if (chat.pending) {
      clear.disabled = send.disabled = true
      try {
        await ctx.api('/api/junqin/dify/chat', { body: { query: '取消', pending_action: chat.pending } })
      } catch (error) {
        if (error.status !== 409) {
          notice.textContent = '取消失败，请稍后重试。'
          return
        }
      } finally { clear.disabled = send.disabled = false }
      chat.pending = null
    }
    chat.turns.length = 0
    chat.conversation = null
    input.value = ''
    notice.textContent = '已清空本页会话。'
    render()
    input.focus()
  })
  const form = el('form', 'stack')
  const prompts = el('div', 'row prompts')
  const modeHint = el('span', 'muted')
  const modeBar = el('div', 'guide-switch')
  modeBar.setAttribute('role', 'group')
  modeBar.setAttribute('aria-label', '企业助手提问模式')
  const modeButtons = new Map()
  for (const [value, title] of [['general', '企业通用助手'], ['guide', '新人入职指引']]) {
    const control = button(title, () => {
      if (send.disabled) return
      chat.guideMode = value === 'guide'
      paintPrompts()
      notice.replaceChildren()
    }, 'assistant.mode', 'guide-mode')
    control.dataset.mode = value
    control.setAttribute('aria-pressed', 'false')
    modeButtons.set(value, control)
    modeBar.append(control)
  }
  modeBar.append(modeHint)
  const questions = [
    ['feedback.view', '待处理工单'], ['feedback.view', '查看工单'],
    ['leave.view', ['team_leader', 'admin'].includes(ctx.role) && ctx.can('leave.approve')
      ? '待审请假' : '查看请假记录'],
    ['score.view', '查询学生成绩']
  ]
  function paintPrompts() {
    const guide = chat.guideMode === true
    for (const [value, control] of modeButtons) control.setAttribute('aria-pressed', String((value === 'guide') === guide))
    modeHint.textContent = guide ? '仅查询公司新人指南：不提交日报、不办理入职手续、不创建工单。' : '通用业务助手；输入明确的新人入职问题会自动转交入职指引。'
    prompts.replaceChildren()
    if (guide) {
      for (const question of GUIDE_PROMPTS) prompts.append(button(question, () => ask(question, true)))
      return
    }
    for (const [permission, question] of questions) {
      if (ctx.can(permission)) prompts.append(button(question, () => {
        input.value = question
        form.requestSubmit()
      }))
    }
  }
  form.append(el('div', 'spread chat-tools', prompts, clear), modeBar, history, field('向企业助手提问', input),
    el('div', 'spread', notice, send))
  root.append(form)

  function render() {
    history.replaceChildren()
    for (const turn of chat.turns) {
      const { query, answer, source } = turn
      const guide = source === 'onboarding_guide'
      const badge = guide ? 'source guide' : source === 'dify' ? 'source' : 'source local'
      const badgeText = guide ? '新人入职指引' : source === 'dify' ? 'Dify' : '本地规则'
      const reply = el('div', 'reply', el('span', badge, badgeText), el('p', '', answer))
      if (guide) {
        const citations = Array.isArray(turn.citations) ? turn.citations : []
        const box = el('div', 'guide-citations', el('strong', '', '引用来源'))
        box.append(citations.length ? el('ul', '', ...citations.map(item => el('li', '', mask(item))))
          : el('p', '', '本次回答未提供引用来源。'))
        reply.append(box)
        if (turn.need_human_handoff === true) {
          const handoff = el('div', 'guide-handoff')
          handoff.setAttribute('role', 'note')
          handoff.append(el('strong', '', '建议转人工'),
            el('p', '', mask(turn.handoff_summary) || '未提供转人工摘要，请联系人工确认。'))
          reply.append(handoff)
        }
      }
      history.append(el('p', 'question', query), reply)
    }
    if (chat.pending?.stage === 'awaiting_confirm') {
      const controls = el('div', 'row')
      for (const text of ['确认执行', '取消']) {
        controls.append(button(text, () => {
          if (send.disabled) return
          input.value = text
          form.requestSubmit()
        }, '', text === '确认执行' ? 'primary' : ''))
      }
      history.lastElementChild.append(controls)
    }
    if (!chat.turns.length) history.append(empty(chat.guideMode === true
      ? '选择新人入职指引问题，或在下方输入问题。'
      : '选择常用问题，或在下方输入你的问题。'))
    history.scrollTop = history.scrollHeight
  }
  paintPrompts()
  render()
  input.onkeydown = event => {
    if (event.key === 'Enter' && (event.ctrlKey || event.metaKey) && !event.isComposing) {
      event.preventDefault()
      form.requestSubmit()
    }
  }
  async function ask(rawQuery, guideRequested) {
    if (send.disabled) return
    const query = String(rawQuery ?? '').trim()
    if (!query) {
      notice.textContent = '请先输入问题。'
      return input.focus()
    }
    const guide = guideRequested || isOnboardingIntent(query)
    if (guide && chat.guideMode !== true) {
      chat.guideMode = true
      paintPrompts()
    }
    for (const control of form.elements) control.disabled = true
    notice.textContent = guide ? '正在查阅已发布的新人入职指引…' : '正在等待回复…'
    try {
      if (guide) {
        const raw = await ctx.api(ONBOARDING_CHAT_PATH, { body: { query } })
        if (ctx.signal.aborted) return
        const result = validateOnboardingResult(raw)
        chat.turns.push({
          query: mask(query), answer: mask(result.answer), source: 'onboarding_guide',
          citations: result.citations.map(mask), need_human_handoff: result.need_human_handoff,
          handoff_summary: mask(result.handoff_summary)
        })
        input.value = ''
        notice.replaceChildren()
        render()
        return
      }
      const result = await ctx.api('/api/junqin/dify/chat', { body: { query, conversation_id: chat.conversation, pending_action: chat.pending } })
      if (ctx.signal.aborted) return
      if (!result?.answer) throw new Error('未收到回复，请先核实办理结果。')
      chat.turns.push({ query: mask(query), answer: mask(result.answer), source: result.source })
      chat.pending = result.pending_action
      chat.conversation = result.conversation_id
      input.value = ''
      notice.replaceChildren()
      render()
    } catch (error) {
      if (error.status === 409) {
        chat.pending = null
        render()
      }
      if (!ctx.signal.aborted) notice.replaceChildren(el('span', 'danger', guide ? guideFailureMessage(error) : error.message))
    } finally {
      for (const control of form.elements) control.disabled = false
      if (!ctx.signal.aborted) input.focus()
    }
  }
  form.onsubmit = event => {
    event.preventDefault()
    return ask(input.value, chat.guideMode === true)
  }
}

function pageCount(items, total) {
  return el('p', 'muted', items.length < total ? '显示前 ' + items.length + ' 条，共 ' + total + ' 条' : '共 ' + total + ' 条')
}

export function leads(root, ctx) {
  return load(root, async () => {
    const { total, items } = await ctx.api('/api/zenan/leads')
    if (!items.length) return empty('目前没有可查看的客户。')
    const rows = items.map(({ id, customer_name, contact_info, education_level, intended_country,
      intended_major, source_channel, status, follow_stage }) => [
      '#' + id, mask(customer_name), mask(contact_info) || '—',
      mask(education_level), mask(intended_country), mask(intended_major), mask(source_channel),
      label(leadStages, follow_stage || status, mask(follow_stage || status))
    ])
    return el('div', 'stack', el('div', 'spread', el('h2', '', '意向客户'), pageCount(items, total)),
      ledger(['编号', '姓名', '联系方式', '学历', '意向国家', '意向专业', '来源', '跟进状态'], rows))
  }, ctx.signal)
}

function department({ org_name, manager_name, member_count, children }, depth = 0) {
  const info = el('div', 'spread', el('strong', '', mask(org_name)),
    el('span', 'muted', manager_name ? '负责人 ' + mask(manager_name) : '暂无负责人', '　', member_count ?? '—', ' 人'))
  if (!children?.length) return el('div', 'leaf', info)
  const node = el('details', '', el('summary', '', info),
    el('div', 'branches', ...children.map(child => department(child, depth + 1))))
  node.open = depth === 0
  return node
}

function legacyOrg(root, ctx) {
  const tree = el('div')
  const reports = el('div')
  root.append(el('section', 'stack', el('h2', '', '部门架构'), tree),
    el('section', 'stack', el('h2', '', '当前正式报告'), reports))
  load(tree, async () => {
    const nodes = await ctx.api('/api/junjie/org/tree')
    return nodes.length ? el('div', 'tree', ...nodes.map(node => department(node))) : empty('暂无部门记录。')
  }, ctx.signal)
  load(reports, async () => {
    const { items, total } = await ctx.api('/api/junjie/report/reports?is_formal=1&is_current=1')
    if (!items.length) return empty('暂无当前正式报告。')
    const rows = items.map(item => [
      mask(item.report_title), mask(item.department_scope || '全公司'),
      stamp(item.period_start) + ' 至 ' + stamp(item.period_end), item.version_no
    ])
    return el('div', 'stack', pageCount(items, total), ledger(['报告名称', '部门', '统计周期', '版本'], rows))
  }, ctx.signal)
}

// 组织页：可视化俊杰真实目录；显式演示只替换本模块数据，原正式报告列表继续保留。
export function org(root, ctx) {
  const directory = el('div')
  const reports = el('section', 'stack org-reports')
  root.append(directory, reports)
  orgCenter(directory, ctx)
  load(reports, async () => {
    const { items, total } = await ctx.api('/api/junjie/report/reports?is_formal=1&is_current=1')
    if (!items.length) return empty('暂无当前正式报告。')
    const rows = items.map(item => [
      mask(item.report_title), mask(item.department_scope || '全公司'),
      stamp(item.period_start) + ' 至 ' + stamp(item.period_end), item.version_no
    ])
    return el('div', 'stack', el('h2', '', '当前正式报告'), pageCount(items, total), ledger(['报告名称', '部门', '统计周期', '版本'], rows))
  }, ctx.signal)
}

// 统一企业助手：每一轮根据后端支持的确定性意图选路；来源只记录实际结果，不粘住上一轮模式。
export function assistant(root, ctx) {
  const { chat } = ctx
  ensureGuideStyle()
  ensureAssistantStyle()
  const history = el('div', 'transcript')
  history.role = 'log'
  history.setAttribute('aria-label', '对话记录')
  const notice = el('p', 'notice')
  notice.role = 'status'
  const input = Object.assign(el('textarea'), {
    rows: 3, required: true, maxLength: 4000, placeholder: '输入问题，例如：你好，今天有点累；或问问新人入职、部门负责人。按 Ctrl + Enter 发送'
  })
  const send = Object.assign(el('button', 'primary', '发送'), { type: 'submit' })
  const form = el('form', 'stack')
  const prompts = el('div', 'row prompts')
  const clear = button('清空会话', async () => {
    if (chat.pending) {
      clear.disabled = send.disabled = true
      try {
        await ctx.api('/api/junqin/dify/chat', { body: { query: '取消', pending_action: chat.pending } })
      } catch (error) {
        if (error.status !== 409) {
          notice.textContent = '取消失败，请稍后重试。'
          return
        }
      } finally { clear.disabled = send.disabled = false }
      chat.pending = null
    }
    let resetFailed = false
    try {
      await ctx.api('/api/junqin/dify/chat/reset', { body: { conversation_id: chat.conversation || null } })
    } catch { resetFailed = true }
    chat.turns.length = 0
    chat.conversation = null
    input.value = ''
    notice.textContent = resetFailed ? '已清空本页显示；未能确认服务端清理，接下来会使用新会话。' : '已清空本页会话和服务端短期上下文。'
    render()
    input.focus()
  })
  const quick = ['你好，今天有点累', ...GUIDE_PROMPTS.slice(0, 2), '教务与学生服务部的负责人是谁？']
  for (const [permission, question] of [
    ['feedback.view', '待处理工单'], ['feedback.view', '查看工单'],
    ['leave.view', ['team_leader', 'admin'].includes(ctx.role) && ctx.can('leave.approve') ? '待审请假' : '查看请假记录'],
    ['score.view', '查询学生成绩']
  ]) if (ctx.can(permission)) quick.push(question)
  for (const question of quick) prompts.append(button(question, () => {
    if (send.disabled) return
    input.value = question
    form.requestSubmit()
  }))
  const routeHelp = el('p', 'assistant-route-help', isFullDemo()
    ? '全量演示：模拟识别问题，组织、制度、自然对话与办理均返回浏览器内置结果；不查真实组织库、不检索真实文件、不调用真实模型，也不会创建真实交接单或发送通知。对话与回执仅保存在本页内存，刷新或退出演示即清空。请勿输入密码、密钥、验证码或真实他人隐私。'
    : '一个输入框自动识别并标注来源：组织架构 → 真实组织目录；新人入职、公司假期制度等知识问答 → 《公司新人指南》；寒暄、通用说明和请假办理等 → 企业助手（办理仍走原权限与确认流程）。AI 暂不可用时会明确标注本地说明。短期上下文仅保存在本机服务内存，最多最近 3 轮、30 分钟过期，发送前脱敏，不长期保存；完成其他办理或清空会话会开启新上下文。请勿输入密码、密钥、验证码或他人隐私。')
  form.append(el('div', 'spread chat-tools', prompts, clear), routeHelp, history, field('向企业助手提问', input), el('div', 'spread', notice, send))
  const handoffArea = el('section', 'stack assistant-handoffs')
  root.append(form, handoffArea)
  let handoffs = []
  let handoffsBusy = false
  let handoffNotice = ''
  const HANDOFFS_PATH = '/api/junjie/assistant/onboarding/handoffs'
  const handoffStatus = { pending: '待处理', processing: '处理中', resolved: '已解决' }
  const handoffNotification = { sent: '站内通知已确认送达', pending: '站内通知待确认', failed: '站内通知未确认送达' }
  const handoffKey = () => globalThis.crypto?.randomUUID?.() || ('jh-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 16))
  async function refreshHandoffs() {
    handoffsBusy = true
    paintHandoffs()
    try {
      const result = await ctx.api(HANDOFFS_PATH, { signal: ctx.signal })
      if (ctx.signal.aborted) return
      handoffs = Array.isArray(result?.items) ? result.items : []
      handoffNotice = ''
    } catch (error) {
      if (!ctx.signal.aborted) handoffNotice = error?.message || '交接单列表暂不可用，请稍后刷新。'
    } finally {
      handoffsBusy = false
      if (!ctx.signal.aborted) paintHandoffs()
    }
  }
  function replaceHandoff(updated) {
    const index = handoffs.findIndex(item => item.id === updated.id)
    if (index >= 0) handoffs[index] = updated
    else handoffs.unshift(updated)
    for (const turn of chat.turns) if (turn.handoff_ticket?.id === updated.id) turn.handoff_ticket = updated
    render()
    paintHandoffs()
  }
  async function handoffAction(item, action, payload) {
    if (handoffsBusy) return
    handoffsBusy = true; paintHandoffs()
    try {
      const result = await ctx.api(HANDOFFS_PATH + '/' + item.id + (action === 'retry' ? '/notification/retry' : ''), { method: action === 'retry' ? 'POST' : 'PATCH', body: payload, signal: ctx.signal })
      if (ctx.signal.aborted) return
      if (result?.handoff) replaceHandoff(result.handoff)
      handoffNotice = result?.notice || '交接单已刷新。'
    } catch (error) {
      if (!ctx.signal.aborted) handoffNotice = error?.message || '交接单操作未获确认，请刷新后重试。'
    } finally {
      handoffsBusy = false
      if (!ctx.signal.aborted) paintHandoffs()
    }
  }
  function paintHandoffs() {
    handoffArea.replaceChildren(el('h2', '', '我的转人工'), el('p', 'muted', '仅显示本人发出或分配给本人的交接单；管理员可看全部。请求人可只读跟踪，处理人可更新进展。'))
    if (handoffNotice) handoffArea.append(el('p', 'notice', handoffNotice))
    if (handoffsBusy && !handoffs.length) { handoffArea.append(el('p', 'muted', '正在读取交接单…')); return }
    if (!handoffs.length) { handoffArea.append(el('p', 'empty', '目前没有相关交接单。')); return }
    for (const item of handoffs) {
      const card = el('div', 'handoff-card')
      const summary = el('p', '', item.handoff_summary || '交接摘要仅对请求人、处理人与管理员可见。')
      card.append(el('p', '', el('strong', '', `交接单 #${item.id}`), ` · ${handoffStatus[item.status] || item.status} · ${handoffNotification[item.notification_status] || '站内通知待确认'}`),
        el('p', 'muted', `${item.department || '未记录部门'} → ${item.assignee_position || '未记录岗位'} · 请求人 ${item.requester_display_name || '—'} · 处理人 ${item.assignee_display_name || '—'}`), summary)
      if (item.notification_status !== 'sent') card.append(el('p', 'muted', `通知尝试 ${item.notification_attempts || 0} 次${item.notification_log_id ? ` · 受理编号 ${item.notification_log_id}` : ''}；未确认送达前不算已通知。`))
      if (item.notification_error && item.notification_status !== 'sent') card.append(el('p', 'muted', `未确认原因：${item.notification_error}`))
      const controls = el('div', 'row')
      if (item.can_handle && item.status === 'pending') {
        const claim = button(handoffsBusy ? '处理中…' : '标记处理中', () => handoffAction(item, 'update', { status: 'processing', version: item.version }), 'handoff-claim')
        claim.disabled = handoffsBusy; controls.append(claim)
      }
      if (item.can_handle && item.status !== 'resolved') {
        const resolve = button(handoffsBusy ? '处理中…' : '标记已解决', () => handoffAction(item, 'update', { status: 'resolved', version: item.version }), 'handoff-resolve', 'primary')
        resolve.disabled = handoffsBusy; controls.append(resolve)
      }
      if (item.can_retry_notification) {
        const retry = button(handoffsBusy ? '处理中…' : '重试站内通知', () => handoffAction(item, 'retry'), 'handoff-retry')
        retry.disabled = handoffsBusy; controls.append(retry)
      }
      if (controls.childElementCount) card.append(controls)
      handoffArea.append(card)
    }
  }

  const SOURCE_LABELS = {
    onboarding_guide: ['新人入职与公司制度指引 · 知识问答', 'source guide'], org_directory: ['真实组织目录 · 数据库查询', 'source org'],
    org_demo: ['演示组织 · 非真实数据', 'source demo'], dify_assistant: ['企业对话助手 · AI 自然回复', 'source general-dify'],
    local_fallback: ['AI 暂不可用 · 本地说明', 'source local'], dify: ['业务办理 · Dify 对话', 'source general-dify'],
    local: ['通用助手 · 本地规则', 'source local']
  }
  function paintPrompts() {
    for (const control of prompts.children) control.disabled = !!send.disabled
  }
  function render() {
    history.replaceChildren()
    history.append(el('div', 'auto-route-note', isFullDemo()
      ? '全量演示 · 每轮使用本地模拟结果；来源徽标仅用于展示产品交互，不代表真实知识库、组织或模型调用。'
      : '统一提问 · 逐轮自动选路。当前没有手动切换模式；每轮只调用一个来源，结果徽标会说明实际处理者。'))
    for (const turn of chat.turns) {
      let [badgeText, badgeClass] = SOURCE_LABELS[turn.source] || ['企业助手 · 其他来源', 'source local']
      if (isFullDemo()) {
        if (turn.source === 'onboarding_guide') badgeText = '模拟新人指引 · 非真实制度文件'
        else if (turn.source === 'dify_assistant' || turn.source === 'dify' || turn.source === 'local_fallback') badgeText = '模拟企业助手 · 未调用真实模型'
      }
      const reply = el('div', `reply reply-${turn.source || 'general'}`, el('span', badgeClass, badgeText), el('p', '', turn.answer))
      if (turn.source === 'onboarding_guide') {
        const citations = Array.isArray(turn.citations) ? turn.citations : []
        const box = el('div', 'guide-citations', el('strong', '', '引用来源'))
        box.append(citations.length ? el('ul', '', ...citations.map(item => el('li', '', mask(item))))
          : el('p', '', '本次回答未提供引用来源。'))
        if (isFullDemo()) box.append(el('p', 'muted', '以上条文、标题与引用均为浏览器内置演示资料，不代表公司真实制度。'))
        reply.append(box)
        if (turn.need_human_handoff === true) {
          const handoff = el('div', 'guide-handoff'); handoff.setAttribute('role', 'note')
          handoff.append(el('strong', '', '建议转人工'), el('p', '', mask(turn.handoff_summary) || '未提供转人工摘要，请联系人工确认。'))
          if (turn.handoff_ticket) {
            const t = turn.handoff_ticket
            const sent = t.notification_status === 'sent'
            handoff.append(el('p', 'handoff-ticket', isFullDemo() ? `模拟交接单 #${t.id} · ${handoffStatus[t.status] || t.status || '待处理'}；仅在本页演示，未发送真实站内通知。` : `人工交接单 #${t.id} · ${handoffStatus[t.status] || t.status || '待处理'}；${sent ? '站内通知已确认送达。' : '站内通知尚未确认送达，可在下方列表重试。'}`))
          } else if (turn.handoff_offer?.available === true) {
            const confirm = Object.assign(el('button', '', '确认转人工'), { type: 'button' })
            confirm.dataset.action = 'onboarding-confirm-handoff'
            confirm.disabled = !!turn.handoffBusy
            confirm.addEventListener('click', () => {
              if (turn.handoffBusy) return
              if (turn.handoffDraft == null) turn.handoffDraft = turn.handoff_summary_raw || ''
              turn.handoffEditing = true
              render()
              const area = history.querySelector('[data-handoff-edit]'); if (area) area.focus()
            })
            handoff.append(confirm, el('p', 'muted', isFullDemo() ? '仅点击并确认后才会在当前页面模拟创建交接记录；不通知真实人员。' : '仅点击并确认后才会创建交接记录；AI 不会自动转人工或通知他人。'))
            if (turn.handoffEditing) {
              const area = Object.assign(el('textarea', 'handoff-edit'), { rows: 4, maxLength: 2000, value: turn.handoffDraft || '', disabled: !!turn.handoffBusy })
              area.dataset.handoffEdit = '1'
              area.setAttribute('aria-label', '可修改的交接说明')
              area.addEventListener('input', () => { turn.handoffDraft = area.value })
              const create = button(turn.handoffBusy ? '正在确认…' : '确认创建并通知', async () => {
                if (turn.handoffBusy) return
                const summary = String(turn.handoffDraft || '').trim()
                if (!summary || summary.length > 2000) { notice.textContent = '交接说明不能为空且不超过 2000 字，尚未创建交接单。'; return }
                turn.handoffKey ||= handoffKey()
                turn.handoffBusy = true
                notice.textContent = '正在创建人工交接单并发送站内通知…'
                render()
                try {
                  const result = await ctx.api(HANDOFFS_PATH, { method: 'POST', signal: ctx.signal, body: { summary, idempotency_key: turn.handoffKey } })
                  if (ctx.signal.aborted) return
                  const ticket = result?.handoff || result
                  turn.handoff_summary_raw = summary
                  turn.handoff_summary = mask(summary)
                  turn.handoff_ticket = ticket
                  turn.handoffEditing = false
                  turn.handoffBusy = false
                  notice.textContent = isFullDemo()
                    ? '【演示】人工交接单已模拟创建，仅在本页可见，未发送真实站内通知。'
                    : (ticket.notification_status === 'sent' ? '人工交接单已创建，站内通知已确认送达。' : '人工交接单已创建，但站内通知尚未确认送达；可在下方列表重试。')
                  await refreshHandoffs()
                  render()
                } catch (error) {
                  turn.handoffBusy = false
                  if (!ctx.signal.aborted) { notice.textContent = error?.message || '人工交接单未能确认创建，请稍后重试。'; render() }
                }
              }, 'onboarding-create-handoff', 'primary')
              create.disabled = !!turn.handoffBusy
              const cancel = button('取消', () => { turn.handoffEditing = false; render() }, 'onboarding-cancel-handoff')
              cancel.disabled = !!turn.handoffBusy
              handoff.append(el('p', 'muted', '接收范围：你所在启用部门的负责人；若该负责人是本人或不可用，按管理员配置兜底，再由服务端选择其他可用的内部处理人。'), field('可修改的交接说明（1–2000 字）', area), el('div', 'row', create, cancel))
            }
          }
          reply.append(handoff)
        }
      }
      if (turn.source === 'org_directory' || turn.source === 'org_demo') {
        const citations = Array.isArray(turn.citations) ? turn.citations : []
        const box = el('div', 'org-citations', el('strong', '', '组织依据'))
        if (citations.length) for (const c of citations) {
          const kind = c.type === 'department' ? '部门' : c.type === 'employee' ? '人员' : '目录'
          box.append(el('span', '', `${kind}：${mask(c.name)}`))
        } else box.append(el('span', '', '本次回答未返回条目引用。'))
        if (turn.source === 'org_demo') box.append(el('p', 'demo-disclaimer', '本条回答来自内置模拟组织，不代表真实公司架构。'))
        reply.append(box)
        const suggestions = Array.isArray(turn.suggestions) ? turn.suggestions : []
        if (suggestions.length) {
          const more = el('div', 'org-suggestions')
          for (const suggestion of suggestions) {
            const action = Object.assign(el('button', '', suggestion), { type: 'button' })
            action.disabled = !!send.disabled
            action.addEventListener('click', () => { if (!send.disabled) ask(suggestion) })
            more.append(action)
          }
          reply.append(more)
        }
      }
      history.append(el('p', 'question', turn.query), reply)
    }
    if (chat.pending?.stage === 'awaiting_confirm') {
      const controls = el('div', 'row')
      for (const text of ['确认执行', '取消']) {
        controls.append(button(text, () => {
          if (send.disabled) return
          input.value = text
          form.requestSubmit()
        }, '', text === '确认执行' ? 'primary' : ''))
      }
      history.append(el('div', 'pending-box', el('p', 'muted', '有待确认的通用助手操作；请先确认或取消，再查询其他内容。'), controls))
    }
    if (!chat.turns.length) history.append(empty('直接输入问题即可：新人入职、公司假期制度、部门负责人和组织成员会自动匹配对应来源，其他问题交给通用企业助手。'))
    history.scrollTop = history.scrollHeight
    paintPrompts()
  }
  paintPrompts()
  render()
  input.onkeydown = event => {
    if (event.key === 'Enter' && (event.ctrlKey || event.metaKey) && !event.isComposing) {
      event.preventDefault()
      form.requestSubmit()
    }
  }
  async function ask(rawQuery) {
    if (send.disabled) return
    const query = String(rawQuery ?? '').trim()
    if (!query) { notice.textContent = '请先输入问题。'; return input.focus() }
    const route = routeAssistantIntent(query, { pending: chat.pending })
    if (route.target === 'blocked') {
      notice.textContent = '当前有待确认的通用助手操作。请先回复“确认执行”或“取消”，再处理其他问题。'
      input.focus(); return
    }
    const target = route.target
    for (const control of form.elements) control.disabled = true
    paintPrompts()
    notice.textContent = target === 'onboarding' ? (isFullDemo() ? '正在读取模拟新人指引（非真实资料）…' : '正在查阅已发布的新人入职指引…') : target === 'org' ? (isOrgDemoMode() ? '正在查询演示组织（非真实数据）…' : '正在查询真实组织目录…') : (isFullDemo() ? '正在生成模拟助手回复（未调用真实模型）…' : '正在等待通用助手回复…')
    try {
      if (target === 'onboarding') {
        const raw = await ctx.api(ONBOARDING_CHAT_PATH, { body: { query }, signal: ctx.signal })
        if (ctx.signal.aborted) return
        const result = validateOnboardingResult(raw)
        chat.turns.push({ query: mask(query), answer: mask(result.answer), source: 'onboarding_guide', citations: result.citations.map(mask), need_human_handoff: result.need_human_handoff, handoff_summary: mask(result.handoff_summary), handoff_summary_raw: result.handoff_summary, handoffDraft: null, handoffEditing: false, handoffBusy: false, handoffKey: null, handoff_offer: result.handoff_offer || null })
      } else if (target === 'org') {
        const demo = isOrgDemoMode()
        const raw = demo ? answerDemoOrg(query) : await ctx.api('/api/junjie/org/assistant-query', { body: { query }, signal: ctx.signal })
        if (ctx.signal.aborted) return
        if (!raw || raw.data_mode !== (demo ? 'demo' : 'database') || typeof raw.answer_text !== 'string' || !raw.answer_text.trim()) throw new Error('组织问答返回格式异常，未展示未经验证的结果。')
        chat.turns.push({ query: mask(query), answer: mask(raw.answer_text), source: demo ? 'org_demo' : 'org_directory', citations: Array.isArray(raw.citations) ? raw.citations : [], suggestions: Array.isArray(raw.suggestions) ? raw.suggestions.filter(s => typeof s === 'string').slice(0, 4) : [] })
      } else {
        const result = await ctx.api('/api/junqin/dify/chat', { body: { query, conversation_id: chat.conversation, pending_action: chat.pending }, signal: ctx.signal })
        if (ctx.signal.aborted) return
        if (!result?.answer) throw new Error('未收到回复，请先核实办理结果。')
        const source = ['dify_assistant', 'local_fallback', 'dify'].includes(result.source) ? result.source : 'local'
        chat.turns.push({ query: mask(query), answer: mask(result.answer), source })
        chat.pending = result.pending_action || null
        chat.conversation = result.conversation_id || null
      }
      input.value = ''
      notice.replaceChildren()
      render()
    } catch (error) {
      if (target === 'general' && error.status === 409) { chat.pending = null; render() }
      if (!ctx.signal.aborted) notice.replaceChildren(el('span', 'danger', target === 'onboarding' ? guideFailureMessage(error) : target === 'org' ? error.message || '组织目录暂时不可用，未改用其他来源冒充。' : error.message))
    } finally {
      for (const control of form.elements) control.disabled = false
      paintPrompts()
      if (!ctx.signal.aborted) input.focus()
    }
  }
  form.onsubmit = event => { event.preventDefault(); return ask(input.value) }
  paintHandoffs()
  refreshHandoffs()
}

const behaviors = { normal: '正常', timeout: '模拟超时', error: '模拟失败' }
const modes = { LOCAL_MOCK: '本地模拟', WECHAT_SANDBOX: '微信测试号', REMOTE_HTTP: '远程接口' }
const states = {
  healthy: '正常', unhealthy: '异常', pending: '待执行', retrying: '重试中', success: '成功',
  failed: '失败', unreconciled: '待对账', matched: '一致', mismatch: '不一致'
}
const integrationPath = '/api/junqin/integration/'
const connectorNames = {
  crm: '客户管理', academic: '教务系统', oa: '办公审批', wechat_mp: '微信公众号', sms_email: '短信与邮件'
}

function state(key) {
  const warning = ['unhealthy', 'failed', 'mismatch'].includes(key)
  return el('span', warning ? 'danger' : '', label(states, key, '尚未检查'))
}

export function integration(root, ctx) {
  if (ctx.role !== 'admin' || !ctx.can('integration.manage')) return
  const channels = el('div')
  const logs = el('div')
  const notice = el('p', 'notice')
  notice.role = 'status'
  const reconcile = button('对账补偿', () => confirmAction('对账补偿',
    '将核对所有通道的回执，并将符合条件的失败任务重新入队。请先恢复故障通道。', async () => {
      const { matched, mismatch, requeued } = await ctx.api(integrationPath + 'reconcile', { method: 'POST' })
      return '一致 ' + matched + ' 条，不一致 ' + mismatch + ' 条，其中重新入队 ' + requeued + ' 条。'
    }), 'integration.manage', 'primary')
  root.append(el('div', 'spread', el('h2', '', '通道状态'), el('div', 'row', button('刷新', refresh), reconcile)),
    notice, channels, el('section', 'stack', el('h2', '', '同步流水'), logs))

  function confirmAction(title, description, write) {
    const dialog = el('dialog')
    dialog.setAttribute('aria-label', title)
    const cancel = button('取消', () => dialog.close())
    const commit = button('确认' + title, async () => {
      if (commit.disabled) return
      commit.disabled = cancel.disabled = true
      commit.textContent = '正在提交…'
      dialog.oncancel = event => event.preventDefault()
      try {
        notice.textContent = await write()
      } catch (error) {
        notice.replaceChildren(el('span', 'danger', error.message))
      } finally {
        dialog.close()
        if (!ctx.signal.aborted) refresh()
      }
    }, 'integration.manage', 'primary')
    dialog.append(el('div', 'stack', el('h2', '', title), el('p', '', description), el('div', 'row', cancel, commit)))
    dialog.onclose = () => dialog.remove()
    root.append(dialog)
    dialog.showModal()
  }

  function connector(row) {
    const code = row.connector_code
    const name = mask(row.connector_name || code)
    const select = el('select')
    select.setAttribute('aria-label', name + ' 故障模拟')
    for (const [value, title] of Object.entries(behaviors)) select.add(new Option(title, value))
    select.value = row.sim_behavior
    select.onchange = () => {
      const sim_behavior = select.value
      select.value = row.sim_behavior
      if (sim_behavior === row.sim_behavior) return
      confirmAction('切换模式', name + '将切换为「' + behaviors[sim_behavior] + '」。此设置会影响后续任务，仅限隔离环境演示。', async () => {
        await ctx.api(integrationPath + 'connectors/' + encodeURIComponent(code), { method: 'PATCH', body: { sim_behavior } })
        return name + '已切换为「' + behaviors[sim_behavior] + '」。'
      })
    }
    const probe = button('手动探测', () => confirmAction('探测', '向' + name + '提交一次探测任务。', async () => {
      const key = 'web-' + crypto.getRandomValues(new Uint32Array(4)).join('-')
      const job = await ctx.api(integrationPath + 'sync', { body: { connector_code: code, idempotency_key: key } })
      return '探测任务 #' + job.id + ' 已提交，请刷新流水查看执行结果。'
    }), 'integration.manage')
    return [
      el('div', '', el('strong', '', name), el('p', 'muted', label(modes, row.mode))),
      row.enabled === 0 || row.enabled === false ? '已停用' : state(row.last_health_status),
      stamp(row.last_health_check_at), row.pending_count, row.failed_count, select, probe
    ]
  }

  function refresh() {
    load(channels, async () => {
      const { connectors } = await ctx.api(integrationPath + 'health')
      return connectors.length
        ? ledger(['通道', '健康状态', '上次检查', '待执行', '失败', '故障模拟', '操作'], connectors.map(connector))
        : empty('暂无已配置的通道。')
    }, ctx.signal)
    load(logs, async () => {
      const items = await ctx.api(integrationPath + 'logs')
      if (!items.length) return empty('暂无同步流水。')
      return ledger(['流水号', '通道', '更新时间', '执行状态', '重试次数', '对账结果'],
        items.map(item => ['#' + item.id, label(connectorNames, item.connector_code, mask(item.connector_code)), stamp(item.update_time || item.create_time),
          state(item.status), item.retry_count, state(item.reconcile_status)]))
    }, ctx.signal)
  }
  refresh()
}
