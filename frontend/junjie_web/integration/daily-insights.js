// 个人台账与管理日报只读视图。所有权限/统计由俊杰后端裁定，此处只展示和筛选已授权数据。
export const DAILY_INSIGHTS_STYLE_VERSION = 'jj-daily-insights.v1'
const BASE = '/api/junjie/daily-reports'
const STATUS = { submitted: '已提交', draft: '有草稿 · 未提交', missing: '未填写' }
const TIMING = { on_time: '按时', late: '迟交', pending: '尚未截止', overdue: '逾期未交', not_applicable: '—' }
const MAX_DAYS = 31

function h(tag, className = '', ...children) {
  const node = document.createElement(tag)
  if (className) node.className = className
  for (const child of children) if (child != null && child !== false) node.append(child)
  return node
}
function button(text, onclick, action = '', className = '') {
  const node = h('button', className, text)
  node.type = 'button'
  if (action) node.dataset.action = action
  node.addEventListener('click', onclick)
  return node
}
function todayShanghai(now = new Date()) {
  const p = Object.fromEntries(new Intl.DateTimeFormat('en-US', { timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit' }).formatToParts(now).map(x => [x.type, x.value]))
  return `${p.year}-${p.month}-${p.day}`
}
function iso(value) { return /^\d{4}-\d{2}-\d{2}$/.test(String(value || '')) }
function daysBetween(start, end) { return Math.round((Date.parse(end + 'T00:00:00Z') - Date.parse(start + 'T00:00:00Z')) / 86400000) + 1 }
function maskText(value) { return String(value ?? '').replace(/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g, '[邮箱已隐藏]').replace(/(?<!\d)(?:\+?86[- ]?)?1[3-9]\d{9}(?!\d)/g, '[电话已隐藏]') }
function when(value) { return String(value || '').replace('T', ' ').slice(0, 16) }
function stateError(error, fallback) { return error?.message || fallback }
function empty(text) { return h('p', 'jdi-empty', text) }
function chip(text, kind = '') { return h('span', `jdi-chip ${kind}`, text) }
function stat(label, value, note = '', kind = '') {
  return h('div', `jdi-stat ${kind}`, h('span', '', label), h('strong', '', String(value ?? '—')), note ? h('small', '', note) : null)
}
function sectionTitle(kicker, title, text = '') {
  return h('div', 'jdi-heading', h('div', '', h('p', 'jdi-kicker', kicker), h('h3', '', title)), text ? h('p', 'jdi-heading-note', text) : null)
}
async function get(ctx, path, signal) {
  const data = await ctx.api(path, { signal })
  return data
}
function errorBlock(error, retry) {
  return h('div', 'jdi-error', h('p', '', stateError(error, '读取失败，请稍后重试。')), retry ? button('重新加载', retry, 'daily-insights-retry') : null)
}
function loader(text) { return h('p', 'jdi-loading', text) }
function abortBridge(ctx, controller) {
  const abort = () => controller.abort()
  if (ctx.signal?.aborted) abort()
  ctx.signal?.addEventListener?.('abort', abort, { once: true })
  return () => ctx.signal?.removeEventListener?.('abort', abort)
}

export function ensureDailyInsightsStyle(documentRef = globalThis.document) {
  if (!documentRef?.head || documentRef.querySelector('link[data-jj-daily-insights-style]')) return
  const link = documentRef.createElement('link')
  link.rel = 'stylesheet'
  link.href = `/api/junjie/ui/integration/daily-insights.css?v=${encodeURIComponent(DAILY_INSIGHTS_STYLE_VERSION)}`
  link.dataset.jjDailyInsightsStyle = DAILY_INSIGHTS_STYLE_VERSION
  documentRef.head.append(link)
}

// ---------- 个人台账 ----------
export function mountMyLedger(panel, ctx, { today, onOpenOriginal }) {
  const controller = new AbortController()
  const detach = abortBridge(ctx, controller)
  const monthStart = today.slice(0, 8) + '01'
  let state = { start: monthStart, end: today, data: null, error: null, loading: true, seq: 0 }
  const stats = h('div', 'jdi-stats')
  const message = h('p', 'jdi-toast')
  message.setAttribute('role', 'status')
  const start = h('input')
  start.type = 'date'; start.max = today; start.value = monthStart; start.dataset.action = 'ledger-start'
  const end = h('input')
  end.type = 'date'; end.max = today; end.value = today; end.dataset.action = 'ledger-end'
  const body = h('div')
  const query = button('查询台账', () => load(), 'ledger-query', 'primary')
  function inputChanged() {
    state.start = start.value; state.end = end.value
    // 未点查询不请求，避免输入中间状态造成无意义查询。
    message.textContent = '日期已改变，点击“查询台账”更新。'
  }
  start.addEventListener('change', inputChanged); end.addEventListener('change', inputChanged)
  panel.append(
    sectionTitle('员工自助 · 确定性统计', '个人台账', '只统计当前账号自己的日期范围，不调用 AI，不显示他人数据。'),
    h('div', 'jdi-toolbar', h('label', '', '开始日期', start), h('label', '', '结束日期', end), query,
      h('span', 'jdi-hint', '最多 31 天 · 截止今天 · Asia/Shanghai')),
    h('p', 'jdi-rule', '完整度只数你真实填写的 3 个区块：今日完成的工作、问题与风险、明日计划（明日计划即你口语说的“下周计划”）。草稿不计为已提交。'),
    message, stats, body
  )
  async function load() {
    const { start: a, end: b } = state
    if (!iso(a) || !iso(b)) { message.textContent = '请选择完整的开始和结束日期。'; return }
    if (a > b) { message.textContent = '开始日期不能晚于结束日期。'; return }
    if (b > today) { message.textContent = '结束日期不能晚于今天。'; return }
    if (daysBetween(a, b) > MAX_DAYS) { message.textContent = '一次最多查询 31 天，请缩小日期范围。'; return }
    const seq = ++state.seq
    state.loading = true; state.error = null; message.textContent = '正在读取个人台账…'
    body.replaceChildren(loader('正在汇总你本人的逐日记录…'))
    stats.replaceChildren()
    try {
      const data = await get(ctx, `${BASE}/me/ledger?start_date=${a}&end_date=${b}`, controller.signal)
      if (controller.signal.aborted || seq !== state.seq) return
      if (!data || !data.summary || !Array.isArray(data.items)) throw new Error('个人台账返回格式异常。')
      state.data = data; state.loading = false; state.error = null; message.textContent = ''
      paint()
    } catch (error) {
      if (controller.signal.aborted || seq !== state.seq) return
      state.loading = false; state.error = error
      message.textContent = ''
      body.replaceChildren(errorBlock(error, () => load()))
    }
  }
  function lineBlock(title, value, emptyText = '未填写') {
    const lines = Array.isArray(value) ? value.filter(Boolean) : String(value || '').split(/\r?\n/).filter(Boolean)
    return h('div', 'jdi-block', h('h4', '', title), lines.length ? h('ul', '', ...lines.map(v => h('li', '', v))) : h('p', 'jdi-muted', emptyText))
  }
  function paint() {
    const s = state.data.summary
    stats.replaceChildren(stat('查询天数', s.total_days), stat('已提交', s.submitted, `按时 ${s.on_time} · 迟交 ${s.late}`, 'good'), stat('草稿', s.draft, '草稿仍不算已提交'), stat('逾期未交', s.overdue, '今天尚未截止的不算逾期', 'warn'), stat('今日', s.today_pending ? '尚未提交' : '已提交', '以 Asia/Shanghai 为准'))
    const rows = state.data.items.map(item => {
      const isSubmitted = item.status === 'submitted'
      const summary = h('summary', '',
        h('span', 'jdi-date', item.date + (item.date === today ? ' · 今天' : '')),
        chip(STATUS[item.status] || item.status, `is-${item.status}`),
        chip(TIMING[item.timing] || item.timing, item.timing === 'late' || item.timing === 'overdue' ? 'is-warn' : ''),
        h('span', 'jdi-complete', `已填 ${item.completeness?.filled ?? 0}/${item.completeness?.total ?? 3} 项`),
        item.submitted_at ? h('span', 'jdi-time', `提交 ${when(item.submitted_at)}`) : null)
      const detail = h('div', 'jdi-record-detail')
      if (item.report_id) {
        detail.append(
          lineBlock('今日完成的工作', item.completed_today),
          (item.key_progress?.length && item.key_progress.join('\n') !== item.completed_today) ? lineBlock('重点进展（历史字段）', item.key_progress) : null,
          lineBlock('问题与风险（含需要协调的事项）', item.risks),
          lineBlock('明日计划', item.tomorrow_plan),
          h('div', 'jdi-record-actions',
            button(isSubmitted ? '查看我的原文（只读）' : '回到我的日报继续编辑', () => onOpenOriginal(item.date), 'ledger-open-original', 'primary'))
        )
      } else {
        detail.append(h('p', 'jdi-muted', '该日期没有填写记录；不生成或补写任何内容。'))
        detail.append(button('去填写这一天', () => onOpenOriginal(item.date), 'ledger-open-empty'))
      }
      return h('details', 'jdi-day', summary, detail)
    })
    body.replaceChildren(rows.length ? h('div', 'jdi-days', ...rows) : empty('所选范围没有日期记录。'))
  }
  panel._cleanup = () => { controller.abort(); detach() }
  load()
}

// ---------- 管理只读视图 ----------
export function mountManagement(panel, ctx, { today, scope, onOpenOriginal }) {
  const controller = new AbortController()
  const detach = abortBridge(ctx, controller)
  let disposed = false
  let timer = null
  let aiResult = null
  let aiError = null
  let aiRunning = false
  let aiController = null
  let detail = null
  let detailError = null
  let ledger = null
  let ledgerError = null
  let loading = true
  let requestSeq = 0
  let selectedDate = today
  let selectedDepartment = ''
  let selectedStatus = ''
  let search = ''
  let selectedTarget = firstTarget()
  let aiStarted = 0
  let observations = []
  let historyError = ''
  let historyLoading = false
  let historySeq = 0

  const headerHost = h('div', 'jdi-manage-head')
  const stats = h('div', 'jdi-stats')
  const listHost = h('section', 'jdi-panel', )
  const detailHost = h('section', 'jdi-panel jdi-detail', )
  detailHost.hidden = true
  const aiHost = h('section', 'jdi-panel jdi-ai')
  const toast = h('p', 'jdi-toast')
  toast.setAttribute('role', 'status')
  panel.append(headerHost, toast, stats, listHost, detailHost, aiHost)

  function firstTarget() {
    if (scope.is_admin) return `company:`
    if (scope.departments?.length) return `department:${scope.departments[0].id}`
    if (scope.members?.length) return `employee:${scope.members[0].employee_id}`
    return ''
  }
  function targetOptions() {
    const options = []
    if (scope.is_admin) options.push({ value: 'company:', label: '全公司' })
    for (const d of scope.departments || []) options.push({ value: `department:${d.id}`, label: `部门 · ${d.name}` })
    for (const m of scope.members || []) options.push({ value: `employee:${m.employee_id}`, label: `员工 · ${m.real_name}（${m.department}）` })
    return options
  }
  function selectedTargetInfo() {
    return targetOptions().find(x => x.value === selectedTarget) || null
  }
  function clearAi() {
    aiController?.abort(); aiController = null; aiRunning = false
    if (timer) { clearInterval(timer); timer = null }
    aiResult = null; aiError = null
  }
  function clearDetail() { detail = null; detailError = null; detailHost.hidden = true; detailHost.replaceChildren() }

  function paintHeader() {
    const dateInput = h('input'); dateInput.type = 'date'; dateInput.max = today; dateInput.value = selectedDate; dateInput.dataset.action = 'manage-date'
    dateInput.addEventListener('change', () => { if (aiRunning) return; selectedDate = dateInput.value; clearDetail(); clearAi(); loadLedger(); loadObservations() })
    const dept = h('select'); dept.dataset.action = 'manage-department'
    dept.append(new Option('我负责的全部范围', ''))
    for (const d of scope.departments || []) dept.append(new Option(`${d.name}（${d.member_count} 人）`, String(d.id)))
    dept.value = selectedDepartment
    dept.addEventListener('change', () => { if (aiRunning) return; selectedDepartment = dept.value; clearDetail(); clearAi(); loadLedger() })
    const status = h('select'); status.dataset.action = 'manage-status'
    for (const [v, t] of [['', '全部提交状态'], ['submitted', '已提交'], ['draft', '有草稿未提交'], ['missing', '未填写']]) status.append(new Option(t, v))
    status.value = selectedStatus
    status.addEventListener('change', () => { if (aiRunning) return; selectedStatus = status.value; clearDetail(); clearAi(); loadLedger() })
    headerHost.replaceChildren(
      sectionTitle(scope.is_admin ? '管理日报 · 管理员全公司只读' : '管理日报 · 部门负责人只读', '组员台账与已提交日报', '范围只由启用部门的 manager_id 决定，不继承下级部门；草稿正文不可见，页面不提供修改、撤回、补交或导出。'),
      h('div', 'jdi-toolbar', h('label', '', '日报日期', dateInput), h('label', '', '部门范围', dept), h('label', '', '提交状态', status),
        h('span', 'jdi-hint', `${today} · Asia/Shanghai · 24:00 截止；次日提交为迟交`))
    )
  }
  async function loadLedger() {
    const seq = ++requestSeq
    loading = true; ledgerError = null
    listHost.replaceChildren(loader('正在读取只读台账与确定性统计…'))
    stats.replaceChildren()
    try {
      const q = new URLSearchParams({ report_date: selectedDate })
      if (selectedDepartment) q.set('department_id', selectedDepartment)
      if (selectedStatus) q.set('status', selectedStatus)
      const data = await get(ctx, `${BASE}/manage/ledger?${q}`, controller.signal)
      if (disposed || controller.signal.aborted || seq !== requestSeq) return
      if (!data || !data.summary || !Array.isArray(data.members)) throw new Error('管理台账返回格式异常。')
      ledger = data; loading = false; paintLedger()
    } catch (error) {
      if (disposed || controller.signal.aborted || seq !== requestSeq) return
      loading = false; ledgerError = error; listHost.replaceChildren(errorBlock(error, () => loadLedger()))
    }
  }
  function paintLedger() {
    if (!ledger) return
    const s = ledger.summary
    stats.replaceChildren(
      stat('应交', s.due, '授权名册 ∩ 所选范围'), stat('已提交', s.submitted, `提交率 ${s.submission_rate}%`, 'good'),
      stat('未提交', s.unsubmitted, `草稿 ${s.draft} · 未填写 ${s.missing}`, 'warn'), stat('按时提交', s.on_time, '归属日当天 24:00 前'),
      stat('迟交', s.late, '次日或之后才提交', s.late ? 'warn' : ''), stat(selectedDate === today ? '尚未截止' : '逾期未交', selectedDate === today ? s.unsubmitted : s.overdue, selectedDate === today ? '今天未到截止时间' : '过去日期仍未提交', selectedDate === today ? '' : (s.overdue ? 'warn' : '')))
    const term = search.trim().toLowerCase()
    const visible = ledger.members.filter(m => !term || `${m.real_name} ${m.department_name} ${m.position_name || ''}`.toLowerCase().includes(term))
    const searchInput = h('input'); searchInput.type = 'search'; searchInput.maxLength = 40; searchInput.placeholder = '按姓名 / 部门 / 岗位筛选'; searchInput.value = search; searchInput.dataset.action = 'manage-search'
    searchInput.addEventListener('input', () => { const pos = searchInput.selectionStart; search = searchInput.value; paintLedger(); const next = listHost.querySelector('[data-action="manage-search"]'); if (next) { next.focus(); try { next.setSelectionRange(pos, pos) } catch {} } })
    const title = sectionTitle('确定性人员台账', `人员列表 · ${visible.length} 人`, `当前后端范围 ${ledger.scope_member_count} 人；草稿只显示状态，不显示片段。`)
    const rows = visible.length ? h('div', 'jdi-people', ...visible.map(m => {
      const canOpen = m.status === 'submitted'
      const open = button(canOpen ? '查看已提交日报' : '未提交，无正文', () => { if (canOpen) openDetail(m) }, 'manage-open-detail', canOpen ? 'primary' : '')
      open.disabled = !canOpen
      return h('article', `jdi-person is-${m.status}`, h('div', 'jdi-person-main',
          h('strong', '', m.real_name), h('span', 'jdi-muted', `${m.department_name}${m.position_name ? ' · ' + m.position_name : ''}`)),
        h('div', 'jdi-person-meta', chip(STATUS[m.status] || m.status, `is-${m.status}`),
          m.status === 'submitted' ? chip(TIMING[m.timing] || m.timing, m.timing === 'late' ? 'is-warn' : '') : chip(m.timing === 'overdue' ? '逾期未交' : '尚未截止', m.timing === 'overdue' ? 'is-warn' : ''),
          h('span', 'jdi-time', m.submitted_at ? `提交于 ${when(m.submitted_at)}` : m.status === 'draft' ? '已保存草稿，正文仅本人可读' : '尚无记录')),
        h('div', 'jdi-person-action', open))
    })) : empty(loading ? '正在读取…' : '当前筛选没有符合条件的员工。')
    listHost.replaceChildren(h('div', 'jdi-list-tools', title, h('label', 'jdi-search', '本地筛选', searchInput)), rows)
  }
  async function openDetail(member) {
    detail = null; detailError = null; detailHost.hidden = false
    detailHost.replaceChildren(loader(`正在读取 ${member.real_name} 的已提交日报…`))
    try {
      const data = await get(ctx, `${BASE}/manage/reports/${member.employee_id}/${encodeURIComponent(selectedDate)}`, controller.signal)
      if (disposed || controller.signal.aborted) return
      detail = data; paintDetail(); detailHost.scrollIntoView?.({ behavior: 'smooth', block: 'nearest' })
    } catch (error) {
      if (disposed || controller.signal.aborted) return
      detailError = error; detailHost.replaceChildren(errorBlock(error, () => openDetail(member)))
    }
  }
  function detailBlock(title, value, emptyText = '未填写') {
    const lines = Array.isArray(value) ? value.filter(Boolean) : String(value || '').split(/\r?\n/).filter(Boolean)
    return h('div', 'jdi-block', h('h4', '', title), lines.length ? h('ul', '', ...lines.map(x => h('li', '', x))) : h('p', 'jdi-muted', emptyText))
  }
  function paintDetail() {
    const d = detail
    const parts = [
      h('div', 'jdi-detail-top', h('div', '', h('p', 'jdi-kicker', '只读原文 · 不含修订令牌或编辑入口'), h('h3', '', `${d.real_name} · ${d.report_date} 日报`),
        h('p', 'jdi-muted', `${d.department_name}${d.position_name ? ' · ' + d.position_name : ''} · ${TIMING[d.timing] || d.timing}提交 ${when(d.submitted_at)}`)),
        button('收起详情', () => clearDetail(), 'manage-close-detail')),
      detailBlock('今日完成的工作', d.completed_today),
    ]
    // 新版日报的 completed_today 就是 key_progress 同源渲染；只有历史数据确有独立进展时才单列，避免同一段重复展示。
    const normalize = value => (Array.isArray(value) ? value : String(value || '').split(/[\n；;]+/)).map(x => String(x).trim()).filter(Boolean).join('|')
    if (normalize(d.key_progress) && normalize(d.key_progress) !== normalize(d.completed_today)) parts.push(detailBlock('重点进展 / 成果（历史独立字段）', d.key_progress))
    parts.push(
      detailBlock('困难与风险（含协调需要）', d.risks), detailBlock('明日计划（口语中的下周计划）', d.tomorrow_plan),
      h('p', 'jdi-rule', '管理视图只读：不能修改、撤回、删除、补交或导出该日报；员工本人仍从“我的日报”维护自己的记录。')
    )
    detailHost.replaceChildren(...parts)
  }
  function paintAi() {
    const options = targetOptions()
    const select = h('select'); select.dataset.action = 'ai-target'; select.disabled = aiRunning
    for (const o of options) select.append(new Option(o.label, o.value))
    select.value = selectedTarget
    select.addEventListener('change', () => { if (aiRunning) return; selectedTarget = select.value; aiResult = null; aiError = null; paintAi() })
    const run = button(aiRunning ? '正在生成…' : '生成管理摘要', generate, 'ai-summary-run', 'primary'); run.disabled = aiRunning || !options.length
    const info = selectedTargetInfo()
    const parts = [
      sectionTitle('按需调用 · M3-05', 'AI 管理摘要', '只把你明确选择的一个自然日、一个对象范围内的已提交日报交给已配置的 Dify 工作流。仅生成管理观察，不自动运行、不写库、不归档。'),
      h('div', 'jdi-toolbar', h('label', '', 'AI 对象范围', select), run, h('span', 'jdi-hint', '点击后再次确认；生成结果只在本次页面内存中，切换日期/范围/页签或刷新即清除。')),
      h('p', 'jdi-rule', 'AI 只归纳员工明确写出的困难/风险/支持需求与计划；不做情绪评分、心理推断或绩效评级。数字台账始终以上面的确定性统计为准。')
    ]
    if (aiRunning) parts.push(h('p', 'jdi-ai-running', `正在调用已发布的工作流并校验 · 已等待 ${Math.max(0, Math.floor((Date.now() - aiStarted) / 1000))} 秒`))
    if (aiError) parts.push(h('div', 'jdi-error', h('strong', '', '本次没有展示 AI 结论'), h('p', '', aiError), h('p', 'jdi-muted', '可能是服务未配置、权限/范围变化、上游失败或输出未通过校验。台账与员工原文不受影响；不会自动重试，可稍后手动重新生成。')))
    if (aiResult) {
      const r = aiResult.summary_report || {}; const run = aiResult.ai_run || {}
      const list = (title, items) => h('div', 'jdi-block', h('h4', '', title), items?.length ? h('ul', '', ...items.map(x => h('li', '', x))) : h('p', 'jdi-muted', '本次摘要未列出该项。'))
      parts.push(h('div', 'jdi-ai-result',
        h('div', 'jdi-ai-badge', 'AI 管理观察 · 非正式归档 · 可能有遗漏，以台账和原文为准'),
        h('p', 'jdi-ai-summary', r.summary || ''), list('亮点', r.highlights), list('困难与风险', r.risks), list('协调事项', r.coordination), list('后续建议', r.follow_ups),
        h('dl', 'jdi-run-meta', h('dt', '', '范围'), h('dd', '', `${aiResult.scope?.name || info?.label || ''} · ${aiResult.date_range || selectedDate}`),
          h('dt', '', '工作流运行'), h('dd', '', `${run.provider || 'dify'} · ${run.workflow_run_id || '上游未返回运行编号'}`),
          h('dt', '', '模型'), h('dd', '', `${run.model || '未返回'}（${run.model_note || '请求声明值'}）`),
          h('dt', '', '耗时 / Token'), h('dd', '', `${run.elapsed_time != null ? run.elapsed_time + ' 秒' : '未返回'} / ${run.total_tokens != null ? run.total_tokens : '未返回'}`),
          h('dt', '', '校验 / 持久化'), h('dd', '', `已通过结构与数字依据校验 / ${run.persisted === false ? '未落库，仅当前页面内存' : '未确认'}`)),
        h('p', 'jdi-muted', aiResult.notice || '')))
      if (aiResult.ai_run?.persisted === true && aiResult.persisted_id) {
        parts.push(h('p', 'jdi-muted', `已作为非正式管理观察保存，编号 #${aiResult.persisted_id}；仅创建者及管理员可回看，不构成心理评估、绩效或正式归档。`))
      } else {
        const save = button(aiRunning ? '正在确认并保存…' : '确认保存本次观察', saveAi, 'ai-observation-save'); save.disabled = aiRunning
        parts.push(h('div', 'jdi-toolbar', save, h('span', 'jdi-hint', '需再次确认。保存会重新调用工作流并通过独立审计，未获批准则不会写入历史。')))
      }
    }
    const historyTitle = h('h4', '', '已保存的管理观察 · 非正式参考')
    const historyParts = [historyTitle]
    if (historyError) historyParts.push(h('p', 'jdi-error', historyError))
    else if (historyLoading && !observations.length) historyParts.push(h('p', 'jdi-muted', '正在读取历史保存项…'))
    else if (!observations.length) historyParts.push(h('p', 'jdi-muted', '这一天暂无已保存的管理观察。仅展示本账号（管理员为全部）曾保存的项目。'))
    else for (const item of observations) {
      const r = item.summary_report || {}
      historyParts.push(h('details', 'jdi-day', h('summary', '', `#${item.id} · ${item.scope?.name || ''} · ${item.report_date} · ${item.lifecycle_status === 'invalidated' ? '已失效' : '仅非正式参考'}`),
        h('p', '', r.summary || ''), h('p', 'jdi-muted', `审计记录 #${item.audit_log_id} · 主模型 ${item.primary_model} · 审计模型 ${item.audit_model} · 保存于 ${item.create_time}`),
        item.lifecycle_status === 'invalidated' && h('p', 'jdi-muted', `失效原因：${item.invalidation_reason || '未记录'}；原快照与审计仍保留。`)))
    }
    historyParts.push(h('p', 'jdi-rule', '历史保存项只作管理参考，不会自动生成正式报告、心理判断或绩效结论，也不会自动执行任何写入。'))
    parts.push(h('div', 'jdi-history', ...historyParts))
    aiHost.replaceChildren(...parts)
  }
  async function loadObservations() {
    const seq = ++historySeq
    historyLoading = true; historyError = ''
    try {
      const data = await ctx.api(`${BASE}/manage/ai-observations?report_date=${encodeURIComponent(selectedDate)}&limit=20`, { signal: controller.signal })
      if (disposed || seq !== historySeq) return
      if (!Array.isArray(data?.items)) throw new Error('历史返回格式异常')
      observations = data.items
    } catch (error) {
      if (disposed || seq !== historySeq || controller.signal.aborted) return
      historyError = stateError(error, '管理观察历史暂时无法读取。')
    } finally {
      if (!disposed && seq === historySeq) { historyLoading = false; paintAi() }
    }
  }
  async function saveAi() {
    if (aiRunning || !aiResult || !selectedTarget) return
    const info = selectedTargetInfo()
    const [kind, rawId] = selectedTarget.split(':')
    const targetId = kind === 'company' ? null : Number(rawId)
    const sent = await ctx.confirm?.({
      title: '确认保存这条管理观察？',
      body: `将为 ${selectedDate}、${info?.label || ''} 重新生成并请求独立审计；只有明确通过才保存到非正式观察历史。这不是正式归档，也不会修改日报或绩效。取消不会发起请求。`,
      confirmText: '确认保存', dangerous: false
    }) ?? window.confirm(`将为 ${selectedDate}、${info?.label || ''} 重新生成并请求独立审计；只有明确通过才保存为非正式观察。确认保存？`)
    if (!sent || disposed) return
    aiResult = null; aiError = null; aiRunning = true; aiStarted = Date.now(); paintAi()
    timer = setInterval(() => { if (aiRunning && !disposed) paintAi() }, 1000)
    aiController = new AbortController()
    try {
      const data = await ctx.api(`${BASE}/manage/ai-observations`, {
        method: 'POST', signal: aiController.signal,
        body: { report_date: selectedDate, target_type: kind, target_id: targetId }
      })
      if (disposed || aiController?.signal.aborted) return
      if (!data?.summary_report || !data?.ai_run || data.ai_run.persisted !== true || !data.persisted_id) throw new Error('未收到已通过审计并保存的确认。')
      aiResult = data; aiError = null
      await loadObservations()
    } catch (error) {
      if (disposed || aiController?.signal.aborted) return
      aiError = stateError(error, '本次没有保存管理观察，台账与原文不受影响；可稍后手动重新生成。')
    } finally {
      if (!disposed) { aiRunning = false; if (timer) clearInterval(timer); timer = null; paintAi() }
    }
  }
  async function generate() {
    if (aiRunning || !selectedTarget) return
    const info = selectedTargetInfo()
    clearDetail()
    const [kind, rawId] = selectedTarget.split(':')
    const targetId = kind === 'company' ? null : Number(rawId)
    const sent = await ctx.confirm?.({
      title: '确认生成 M3-05 管理摘要？',
      body: `将把 ${selectedDate}、${info?.label || ''} 范围内的已提交日报内容和未提交人数发送到已配置的 Dify M3-05 工作流。仅返回页面内只读管理观察，不保存、不归档；取消不会发起请求。`,
      confirmText: '确认生成', dangerous: false
    }) ?? window.confirm(`将把 ${selectedDate}、${info?.label || ''} 范围内的已提交日报内容和未提交人数发送到已配置的 Dify M3-05 工作流。仅返回页面内只读管理观察，不保存、不归档。确认生成？`)
    if (!sent || disposed) return
    aiResult = null; aiError = null; aiRunning = true; aiStarted = Date.now(); paintAi()
    timer = setInterval(() => { if (aiRunning && !disposed) paintAi() }, 1000)
    aiController = new AbortController()
    try {
      const data = await ctx.api(`${BASE}/manage/ai-summary`, {
        method: 'POST', body: { report_date: selectedDate, target_type: kind, target_id: targetId }, signal: aiController.signal
      })
      if (disposed || aiController?.signal.aborted) return
      if (!data?.summary_report || !data?.ai_run) throw new Error('服务端未返回通过校验的管理摘要。')
      aiResult = data; aiError = null
    } catch (error) {
      if (disposed || aiController?.signal.aborted) return
      aiError = stateError(error, '生成失败，请稍后手动重试。')
    } finally {
      if (!disposed) { aiRunning = false; if (timer) clearInterval(timer); timer = null; paintAi() }
    }
  }

  paintHeader(); paintAi(); loadLedger(); loadObservations()
  panel._cleanup = () => { disposed = true; controller.abort(); aiController?.abort(); if (timer) { clearInterval(timer); timer = null }; detach() }
}
