// 紫南客户运营 · 企业工作台增强页（M1 / M3 全量功能）
// 只在 /api/zenan/ 范围内读写；所有写入走 M3-12 写操作网关（preview → confirm → audit → execute）。
// 语音输入直接使用浏览器 SpeechRecognition 转文字，把文本写进「文本信息源」，不再上传音频文件。

import { createVoice } from '../portal/voice.js'

const FIELDS = [
  ['customer_name', '客户姓名'], ['contact_info', '联系方式'], ['gender', '性别'], ['age', '年龄'],
  ['education_level', '最高学历'], ['intended_country', '意向国家/地区'], ['intended_major', '意向专业'],
  ['budget_min', '预算下限(万)'], ['budget_max', '预算上限(万)'], ['study_timeline', '入学时间'],
  ['english_level', '英语水平'], ['source_channel', '来源渠道'], ['target_degree', '目标学位'],
  ['work_experience', '工作经历'], ['family_background', '家庭背景'], ['remark', '备注'],
]

const PROFILE_LABELS = {
  name: '姓名', phone: '手机号', email: '邮箱', gender: '性别', age: '年龄',
  education: '学历', school: '学校', major: '专业', gpa: 'GPA', ielts: '雅思', toefl: '托福',
  german_level: '德语水平', language_scores: '语言成绩', intended_country: '意向国家/地区',
  intended_major: '意向专业', intended_degree: '目标学位', budget: '预算', timeline: '入学时间',
  source_channel: '来源渠道', location: '所在地', core_demand: '核心需求', profile_summary: '画像摘要',
}

const STATUS_LABEL = {
  new: '新线索', contacting: '跟进中', qualified: '有意向', signed: '已签约', lost: '已流失',
  pending: '排队中', running: '执行中', succeeded: '已完成', partially_failed: '部分失败',
  failed: '失败', cancelled: '已取消', approved: '已通过', rejected: '已驳回',
  executed: '已执行', pending_confirm: '待确认', exceeded: '超过核对窗口',
  matched: '符合', not_matched: '不符合', needs_info: '待补充', unknown: '未知', review: '需复核',
  error: '异常', skipped: '已跳过', missing: '缺失', exact: '完全重复', phone_only: '手机号相同', name_only: '仅姓名相同',
}

const draft = {
  error: '', open: {},
  view: 'star',
  roster: { total: 0, counts: null, items: [] },
  keyword: '', levelFilter: '', claimFilter: '',
  subject: null, student: null, studentTab: 'overview',
  chat: { log: [], input: '', busy: false, suggestions: [] },
  pool: { total: 0, counts: null, levels: [], items: [] },
  poolFilter: { level: '', keyword: '', claim: '' }, poolDetail: null,
  l: { total: 0, items: [], limit: 12, offset: 0 },
  query: '', status: '',
  leadId: null, lead: null, rec: null, recOpen: true,
  src: { total: 0, items: [], limit: 20, offset: 0 },
  jobs: { total: 0, items: [], limit: 20, offset: 0 }, jobId: null, jobDetail: null, jobView: null,
  review: { items: [], total: 0, limit: 20, offset: 0, detail: null, config: null },
  reports: { items: [], total: 0, limit: 20, offset: 0, detail: null },
  rules: { items: [], total: 0 }, dims: null,
  ops: { items: [], total: 0, limit: 20, offset: 0 }, opFilter: { status: '', action_id: '', operation_kind: '' },
  stats: null, bad: null, reportsLoaded: false,
  dedupe: null, dedupeHint: null,
  policy: null, retention: [], auths: [], accessLogs: [], authLoaded: false, accessLoaded: false,
  confirm: null, confirmBusy: false,
  text: '', lastExtract: null, uploadMsg: '', uploadResult: null,
  voice: { state: 'idle', informed: false },
  openedOnce: false,
}

let ctx, root, sessionKey = ''
let voice = null, voiceSignal = null

const VOICE_LABEL = {
  idle: '待机', requesting: '请求麦克风权限…', listening: '正在聆听…', recognizing: '正在识别…',
  done: '识别完成，可编辑后提交', no_speech: '未检测到声音，请再试一次', denied: '麦克风权限被拒绝',
  unsupported: '此浏览器不支持语音输入', insecure: '当前连接不安全，需 HTTPS 或 localhost',
}
const VOICE_DISCLOSURE = '浏览器可能将语音交给外部服务处理。本站不后台监听、不保存音频。'

function voiceSupported() {
  return !!(window.isSecureContext && (window.SpeechRecognition || window.webkitSpeechRecognition))
}

function ensureVoice() {
  const signal = ctx?.signal
  if (voice && voiceSignal === signal) return voice
  voice?.destroy()
  voiceSignal = signal
  draft.voice.state = 'idle'
  voice = createVoice({
    language: 'zh', signal,
    onChange: (next, text) => {
      draft.voice.state = next
      if (text !== undefined) draft.text = text
      render()
    },
  })
  draft.voice.state = voice.state
  return voice
}

function say(text, bad = false) {
  draft.notice = { text: text || '', bad }
  const node = root?.querySelector('[data-z-notice]')
  if (!node) return
  node.textContent = text || ''
  node.className = text ? (bad ? 'notice danger' : 'notice') : 'notice'
}

function label(map, key) {
  if (key === null || key === undefined || key === '') return '—'
  return map[key] || String(key)
}

function safeMessage(error) {
  if (error?.status === 4003) return '审计驳回：' + String(error?.payload?.message || '需要补充业务依据').slice(0, 160)
  if (error?.status === 403) return '当前身份无权访问该功能（4030）。'
  const raw = String(error?.message || '')
  if (!raw || /[<>{}]|token|secret|stack|sql|api[_ -]?key/i.test(raw)) return '操作未完成，请核对身份与输入。'
  return raw.slice(0, 200)
}

function make(tag, className, text) {
  const node = document.createElement(tag)
  if (className) node.className = className
  if (text !== undefined) node.textContent = text
  return node
}
function btn(text, handler, className = '') {
  const node = make('button', className, text)
  node.type = 'button'
  node.addEventListener('click', async () => {
    if (node.disabled) return
    node.disabled = true
    try { await handler() } catch (error) { say(safeMessage(error), true); render() } finally { node.disabled = false }
  })
  return node
}
function row(...children) {
  const node = make('div', 'row')
  for (const child of children) if (child) node.append(child)
  return node
}
function fieldRow(labelText, node) {
  const wrap = make('label', 'field')
  wrap.append(make('span', '', labelText), node)
  return wrap
}
function input(name, placeholder = '', value = '', type = 'text') {
  const node = make('input')
  node.type = type
  node.name = name
  node.placeholder = placeholder
  node.value = value ?? ''
  node.dataset.keep = name
  return node
}
function area(name, placeholder = '', rows = 4, value = '') {
  const node = make('textarea')
  node.name = name
  node.rows = rows
  node.placeholder = placeholder
  node.value = value ?? ''
  node.dataset.keep = name
  return node
}
function select(name, options, value = '') {
  const node = make('select')
  node.name = name
  for (const [optValue, title] of options) node.add(new Option(title, optValue))
  node.value = value
  return node
}
function table(headers, rows) {
  const el = make('table', 'ledger')
  const thead = make('thead')
  const tr = make('tr')
  for (const h of headers) { const th = make('th', '', h); th.scope = 'col'; tr.append(th) }
  thead.append(tr)
  const tbody = make('tbody')
  for (const values of rows) {
    if (!values) continue
    const r = make('tr')
    values.forEach((v, i) => {
      const td = make('td')
      td.dataset.label = headers[i] || ''
      if (v instanceof Node) td.append(v)
      else td.textContent = v === null || v === undefined || v === '' ? '—' : String(v)
      r.append(td)
    })
    tbody.append(r)
  }
  return el.append(thead, tbody), el
}
function kv(pairs) {
  const counts = make('div', 'counts')
  for (const [name, value] of pairs) {
    const span = make('span', '', name)
    span.append(make('strong', '', value === null || value === undefined || value === '' ? '—' : String(value)))
    counts.append(span)
  }
  return counts
}
function identity(fields = {}) {
  return { operator_id: ctx.userId, operator_role: ctx.role, ...fields }
}
function queryString(fields) {
  const p = new URLSearchParams()
  for (const [key, value] of Object.entries(fields)) {
    if (value !== undefined && value !== null && value !== '') p.set(key, String(value))
  }
  return p.toString()
}

async function refreshLeads() {
  const qs = queryString(identity({
    limit: draft.l.limit, offset: draft.l.offset, keyword: draft.query.trim(), status: draft.status,
  }))
  draft.l = (await ctx.api('/api/zenan/leads?' + qs)) || { total: 0, items: [], limit: 12, offset: 0 }
  if (draft.leadId && !draft.l.items.some(item => item.id === draft.leadId)) draft.leadId = null
}
async function refreshLead(id) {
  draft.leadId = id
  const qs = queryString(identity())
  const [lead, rec] = await Promise.all([
    ctx.api(`/api/zenan/leads/${id}?` + qs),
    ctx.api(`/api/zenan/leads/${id}/recommendation?` + qs).catch(() => null),
  ])
  draft.lead = lead
  draft.rec = rec
}
async function refreshExtras() {
  const qs = queryString(identity({ limit: 20, offset: 0 }))
  const [src, jobs, rules, dims, ops] = await Promise.all([
    ctx.api('/api/zenan/sources?' + qs).catch(() => null),
    ctx.api('/api/zenan/batch/jobs?' + qs).catch(() => null),
    ctx.api('/api/zenan/profile/rules').catch(() => null),
    ctx.api('/api/zenan/profile/dimensions').catch(() => null),
    ctx.api('/api/zenan/write-ops?' + queryString(identity({ limit: 20, offset: 0, ...draft.opFilter }))).catch(() => null),
  ])
  if (src) draft.src = src
  if (jobs) draft.jobs = jobs
  if (rules) draft.rules = rules
  if (dims) draft.dims = dims
  if (ops) draft.ops = ops
}
async function refreshReviews() {
  const qs = queryString(identity({ limit: draft.review.limit, offset: draft.review.offset }))
  const [items, config] = await Promise.all([
    ctx.api('/api/zenan/profile/reviews?' + qs).catch(() => null),
    ctx.api('/api/zenan/profile/reviews/config').catch(() => null),
  ])
  if (items) draft.review = { ...draft.review, ...items }
  if (config) draft.review.config = config
}
async function refreshReports() {
  const qs = queryString({ limit: draft.reports.limit, offset: draft.reports.offset })
  const data = await ctx.api('/api/zenan/reports?' + qs).catch(() => null)
  if (data) draft.reports = { ...draft.reports, ...data }
  draft.reportsLoaded = true
}
async function refreshOps() {
  const qs = queryString(identity({ limit: draft.ops.limit, offset: draft.ops.offset, ...draft.opFilter }))
  draft.ops = (await ctx.api('/api/zenan/write-ops?' + qs)) || { items: [], total: 0, limit: 20, offset: 0 }
}
async function refreshStats() {
  const q = queryString(identity())
  const [stats, bad, pol, ret] = await Promise.all([
    ctx.api('/api/zenan/stats/overview?' + q).catch(() => null),
    ctx.api('/api/zenan/stats/badcases?limit=5&weeks=8').catch(() => null),
    ctx.api('/api/zenan/compliance/policy').catch(() => null),
    ctx.api('/api/zenan/compliance/retention').catch(() => null),
  ])
  if (stats) draft.stats = stats
  if (bad) draft.bad = bad
  if (pol) draft.policy = pol
  if (ret) draft.retention = Array.isArray(ret) ? ret : []
}
async function refreshComplianceData() {
  const [auths, logs] = await Promise.all([
    ctx.api('/api/zenan/compliance/authorizations').catch(() => null),
    ctx.api('/api/zenan/compliance/access-logs').catch(() => null),
  ])
  if (Array.isArray(auths)) { draft.auths = auths; draft.authLoaded = true }
  if (Array.isArray(logs)) { draft.accessLogs = logs; draft.accessLoaded = true }
}
async function refreshJobDetail() {
  if (!draft.jobId) return
  draft.jobDetail = await ctx.api(`/api/zenan/batch/jobs/${draft.jobId}?include_items=true`)
}

async function refreshPool() {
  const qs = queryString(identity({ limit: 200, offset: 0 }))
  draft.pool = (await ctx.api('/api/zenan/pool?' + qs)) || { total: 0, counts: null, levels: [], items: [] }
}
async function refreshPoolDetail(id) {
  draft.poolDetail = await ctx.api(`/api/zenan/pool/${id}?` + queryString(identity()))
}
async function refreshAll() {
  await Promise.allSettled([
    refreshPool(), refreshLeads(), refreshExtras(), refreshReviews(),
    refreshReports(), refreshOps(), refreshStats(), refreshComplianceData(),
  ])
  draft.roster = (await ctx.api('/api/zenan/students?' + queryString(identity({
    keyword: draft.keyword.trim(), level: draft.levelFilter, claim: draft.claimFilter, limit: 200,
  }))).catch(() => null)) || { total: 0, counts: {}, items: [] }
  if (!draft.subject && draft.roster.items?.length) {
    const first = draft.roster.items[0]
    await selectStudent(first).catch(() => {})
  }
}

async function refreshRoster() {
  const qs = queryString(identity({
    keyword: draft.keyword.trim(), level: draft.levelFilter, claim: draft.claimFilter, limit: 200,
  }))
  draft.roster = (await ctx.api('/api/zenan/students?' + qs).catch(() => null)) || { total: 0, counts: {}, items: [] }
}

async function refreshStudent() {
  const subject = draft.subject
  if (!subject) return
  const data = await ctx.api(
    `/api/zenan/students/${subject.subject_type}/${subject.subject_id}?` + queryString(identity()),
  )
  if (
    draft.subject &&
    draft.subject.subject_type === subject.subject_type &&
    Number(draft.subject.subject_id) === Number(subject.subject_id)
  ) {
    draft.student = data
  }
}

async function selectStudent(subject) {
  draft.subject = { subject_type: subject.subject_type, subject_id: Number(subject.subject_id) }
  draft.student = null
  draft.studentTab = 'overview'
  draft.studentReports = null
  draft.chat = { log: [], input: '', busy: false, suggestions: [] }
  await refreshStudent().catch(() => { draft.student = null; draft.error = '学生档案加载失败' })
  render()
}

async function refreshAfterWrite() {
  const tasks = [refreshRoster(), refreshLeads(), refreshPool(), refreshOps()]
  if (draft.subject) tasks.push(refreshStudent())
  await Promise.allSettled(tasks)
}

// ---------- 潜在客户池（亮点星图） ----------

function textValue(v) {
  if (v === null || v === undefined || v === '') return '—'
  if (typeof v === 'object') return JSON.stringify(v)
  return String(v)
}

function poolBadge(item) {
  const chip = make('span', 'z-chip', item.level_label || item.threshold_level || '—')
  chip.style.color = item.level_color || ''
  return chip
}

function filteredPoolItems() {
  const f = draft.poolFilter
  const kw = f.keyword.trim().toLowerCase()
  return (draft.pool.items || []).filter(item => {
    if (f.level && item.threshold_level !== f.level) return false
    if (kw) {
      const hay = `${item.customer_name || ''} ${item.contact_info || ''}`.toLowerCase()
      if (!hay.includes(kw)) return false
    }
    if (f.claim === 'available' && item.claim_status !== 'available') return false
    if (f.claim === 'claimed' && item.claim_status !== 'claimed') return false
    if (f.claim === 'mine' && !(item.claimed_by_employee_id != null && Number(item.claimed_by_employee_id) === Number(ctx.userId))) return false
    return true
  })
}

function poolStars(items) {
  const map = make('div', 'z-pool-map')
  if (!items.length) {
    map.append(make('p', 'empty', '没有符合条件的潜在客户。'))
    return map
  }
  const n = items.length
  items.forEach((item, i) => {
    const angle = i * 2.399963229728653
    const radius = Math.sqrt((i + 0.5) / n)
    const score = Number(item.composite_score ?? 50)
    const size = Math.round(18 + Math.max(0, Math.min(100, score)) * 0.24)
    const dot = btn((item.customer_name || '?').trim().slice(0, 1), async () => {
      await refreshPoolDetail(item.potential_id)
      render()
    }, 'z-star')
    dot.style.left = (50 + 43 * radius * Math.cos(angle)).toFixed(2) + '%'
    dot.style.top = (50 + 41 * radius * Math.sin(angle)).toFixed(2) + '%'
    dot.style.width = size + 'px'
    dot.style.height = size + 'px'
    dot.style.background = item.level_color || '#6B7A72'
    dot.dataset.claim = item.claim_status || 'available'
    if (draft.poolDetail?.potential_id === item.potential_id) dot.classList.add('is-active')
    dot.title = `${item.customer_name || '—'} · ${item.level_label || item.threshold_level} · ${item.claim_status === 'available' ? '可认领' : (item.claim_block_reason || '已认领')}`
    dot.setAttribute('aria-label', dot.title)
    map.append(dot)
  })
  return map
}

function poolDetailCard() {
  const wrap = make('section', 'stack')
  wrap.dataset.zPoolDetail = '1'
  const d = draft.poolDetail
  if (!d) {
    wrap.append(make('p', 'empty', '点击左侧星图中的一个亮点，查看学员信息并认领。'))
    return wrap
  }
  wrap.append(row(make('h3', '', d.customer_name || '—'), poolBadge(d)))
  wrap.append(kv([
    ['综合评分', d.composite_score ?? '—'], ['联系方式', d.contact_info || '—'],
    ['来源渠道', d.source_channel || '—'], ['竞品接触', d.has_competitor_flag ? '是' : '否'],
    ['入库时间', d.create_time || '—'],
  ]))
  if (d.claim_status === 'available') {
    wrap.append(make('p', 'muted', d.claim_block_reason || '该学员在池中可认领，认领后将自动生成归属你的线索。'))
    const owner = input('pool_owner_employee_id', '归属顾问员工编号（默认本人）', ctx.role === 'employee' ? String(ctx.userId) : '')
    wrap.append(fieldRow('认领人', owner))
    wrap.append(btn('认领该学员（需确认）', async () => {
      const params = { potential_id: d.potential_id }
      const raw = owner.value.trim()
      if (raw) {
        if (!/^\d+$/.test(raw)) { say('员工编号需为数字。', true); render(); return }
        params.owner_employee_id = Number(raw)
      }
      await openConfirm('potential.claim', params, '从潜在客户池认领学员')
    }, 'primary'))
  } else {
    wrap.append(make('p', d.claim_status === 'claimed' ? 'muted' : 'danger',
      d.claim_block_reason || (d.claim_status === 'claimed' ? '已被认领' : '暂不可认领')))
  }
  if (d.claimed_by_name) wrap.append(make('p', 'muted', `认领人：${d.claimed_by_name}${d.claimed_at ? ' · ' + d.claimed_at : ''}`))
  if (d.lead_id) {
    wrap.append(btn('查看线索 #' + d.lead_id, async () => {
      await refreshLead(d.lead_id)
      draft.recOpen = true
      render()
      root.querySelector('[data-z-anchor="leads"]')?.scrollIntoView({ block: 'start' })
    }, 'soft'))
  }
  if (d.dimensions?.length) {
    wrap.append(make('h4', '', '能力维度'))
    for (const dim of d.dimensions) {
      const raw = Number(dim.score ?? 0)
      const pct = Math.max(0, Math.min(100, raw <= 1 ? raw * 100 : raw))
      const line = make('div', 'z-dim')
      const bar = make('div', 'z-dim-bar')
      const fill = make('i')
      fill.style.width = pct + '%'
      bar.append(fill)
      line.append(make('span', '', dim.label || dim.key), bar, make('span', 'muted', textValue(dim.score)))
      wrap.append(line)
    }
  }
  if (d.fields?.length) {
    wrap.append(make('h4', '', '学员字段（证据账本）'))
    wrap.append(table(['字段', '值', '来源', '人工锁定'], d.fields.map(f => [
      PROFILE_LABELS[f.field_key] || f.field_key, textValue(f.value ?? f.raw_value),
      f.source_type || '—', f.is_manual_lock ? '是' : '否',
    ])))
  }
  if (d.lead) {
    wrap.append(make('h4', '', '已关联线索'))
    wrap.append(kv([
      ['线索', '#' + d.lead.lead_id], ['状态', label(STATUS_LABEL, d.lead.status)],
      ['负责人', d.lead.owner_name || ('#' + d.lead.owner_employee_id)], ['联系方式', d.lead.contact_info],
    ]))
  }
  return wrap
}

function poolSection() {
  const wrap = make('section', 'stack')
  wrap.dataset.zAnchor = 'pool'
  const counts = draft.pool.counts || {}
  const head = row(make('h2', '', '潜在客户池'),
    make('span', 'muted', `共 ${counts.total ?? 0} 位 · 可认领 ${counts.available ?? 0} · 已认领 ${counts.claimed ?? 0} · 我的 ${counts.mine ?? 0}`))
  head.classList.add('spread')
  wrap.append(head)
  wrap.append(make('p', 'muted', '每个亮点是一位潜在学员，颜色代表级别：高意向、可介入、待观察、未触达。点开亮点查看学员信息并认领。'))
  const legend = make('div', 'z-legend')
  for (const lv of draft.pool.levels || []) {
    const active = draft.poolFilter.level === lv.level
    const node = btn(`${lv.label} ${lv.count}`, async () => {
      draft.poolFilter.level = active ? '' : lv.level
      render()
    }, 'z-legend-item')
    node.style.setProperty('--lv', lv.color)
    node.setAttribute('aria-pressed', String(active))
    node.title = lv.description || ''
    legend.append(node)
  }
  wrap.append(legend)
  const kw = input('pool_keyword', '按姓名/联系方式筛选亮点', draft.poolFilter.keyword)
  kw.addEventListener('change', () => { draft.poolFilter.keyword = kw.value; render() })
  const claimSelect = select('pool_claim', [['', '全部认领状态'], ['available', '可认领'], ['claimed', '已认领'], ['mine', '我的认领']], draft.poolFilter.claim)
  claimSelect.addEventListener('change', () => { draft.poolFilter.claim = claimSelect.value; render() })
  wrap.append(row(fieldRow('搜索', kw), fieldRow('认领状态', claimSelect),
    btn('刷新潜在池', async () => { await refreshPool(); render() }, 'primary')))
  const items = filteredPoolItems()
  wrap.append(make('p', 'muted', `当前展示 ${items.length} 个亮点`))
  const grid = make('div', 'z-pool-wrap')
  grid.append(poolStars(items), poolDetailCard())
  wrap.append(grid)
  return wrap
}

// ---------- 线索与推荐 ----------

function leadCard(lead) {
  const card = make('section', 'stack')
  card.append(make('h3', '', `线索 #${lead.lead_id ?? lead.id ?? '—'} · ${lead.customer_name || '—'}`))
  card.append(kv([
    ['联系人', lead.contact_info], ['性别', lead.gender === 'M' ? '男' : lead.gender === 'F' ? '女' : lead.gender],
    ['年龄', lead.age], ['学历', lead.education_level], ['意向国家', lead.intended_country],
    ['意向专业', lead.intended_major], ['来源', lead.source_channel], ['状态', lead.status_label || label(STATUS_LABEL, lead.status)],
    ['负责人', lead.owner_name || (lead.owner_employee_id ? '#' + lead.owner_employee_id : '—')], ['最近联系', lead.last_contact_time], ['创建时间', lead.create_time],
  ]))
  if (lead.background_info) card.append(make('p', '', '背景：' + lead.background_info))
  if (lead.remark) card.append(make('p', 'muted', '备注：' + lead.remark))
  if (lead.lost_reason) card.append(make('p', 'danger', '流失原因：' + lead.lost_reason))
  if (lead.profile) {
    card.append(make('h5', '', '关联客户画像'))
    card.append(kv([
      ['画像', '#' + (lead.profile.id ?? '—')], ['画像阶段', lead.profile.profile_stage],
      ['匹配结果', lead.profile.match_result], ['画像联系人', lead.profile.contact_info],
    ]))
  }
  if (lead.follow_ups?.length) {
    card.append(make('h5', '', `跟进记录（${lead.follow_ups.length}）`))
    card.append(table(['时间', '跟进人', '方式', '内容', '下一步'], lead.follow_ups.slice(0, 10).map(f => [
      f.create_time, f.employee_name || ('#' + f.employee_id), f.follow_type, f.content, f.next_plan,
    ])))
  }
  if (lead.status_history?.length) {
    card.append(make('h5', '', '状态变更历史'))
    card.append(table(['时间', '原状态', '新状态', '操作方', '原因'], lead.status_history.slice(0, 10).map(s => [
      s.create_time || s.created_at, s.from_status || s.before_status, s.to_status || s.after_status,
      s.operator_id, s.reason,
    ])))
  }
  return card
}

function recCard(rec) {
  const wrap = make('section', 'stack')
  const catalog = rec?.recommendation
  if (!catalog) {
    wrap.append(make('p', 'empty', '暂无适配推荐数据。'))
    return wrap
  }
  wrap.append(make('h3', '', '产品适配推荐'))
  wrap.append(make('p', 'muted',
    `画像来源：${rec.profile_source || '—'} · 画像置信度 ${catalog.portrait_confidence ?? '—'} · 匹配 ${catalog.recommendations?.length ?? 0}/${catalog.products_total ?? 0} · 视图 ${catalog.view || '—'}`))
  for (const item of catalog.recommendations || []) {
    const block = make('section', 'stack')
    block.append(make('h4', '', `${item.product_line} · ${label(STATUS_LABEL, item.eligibility) || item.eligibility || ''}`))
    block.append(make('p', 'muted', `国家：${item.country || '—'} · 置信度 ${item.confidence ?? '—'} · 覆盖 ${item.coverage ?? '—'}`))
    if (item.overview) block.append(make('p', '', item.overview))
    if (item.reasons?.length) block.append(make('p', '', '推荐理由：' + item.reasons.join('；')))
    const tracks = item.recommended_tracks || []
    if (tracks.length) {
      block.append(table(['路径', '状态', '学制', '学费', '特点'], tracks.map(t => [
        t.track_name || t.track_id, label(STATUS_LABEL, t.status), t.duration,
        t.tuition, (t.features || []).join('、'),
      ])))
    }
    const detail = item.product_detail
    if (detail) {
      const details = make('details')
      details.append(make('summary', '', '产品详情与流程'))
      if (detail.target_students) details.append(make('p', '', '适合学生：' + detail.target_students))
      if (detail.service_features?.length) details.append(make('p', '', '服务特色：' + detail.service_features.join('、')))
      if (detail.service_process) details.append(make('p', '', '服务流程：' + detail.service_process))
      if (detail.notes) details.append(make('p', 'muted', detail.notes))
      if (detail.tracks?.length) {
        details.append(table(['通道', '学制', '学费', '特色'], detail.tracks.map(t => [
          t.name || t.track_id, t.duration, t.tuition, (t.features || []).join('、'),
        ])))
      }
      block.append(details)
    }
    if (item.next_questions?.length) {
      block.append(make('h5', '', '引导问题'))
      const ul = make('ul')
      for (const q of item.next_questions) ul.append(make('li', '', q))
      block.append(ul)
    }
    wrap.append(block)
  }
  if (catalog.other_products?.length) {
    const otherNames = catalog.other_products.map(p => typeof p === 'string' ? p : (p.product_line || p.product_name || p.name || JSON.stringify(p)))
    wrap.append(make('p', 'muted', '其他可选产品线：' + otherNames.join('、')))
  }
  if (catalog.disclaimer) wrap.append(make('p', 'muted', catalog.disclaimer))
  return wrap
}

function confirmCard() {
  const current = draft.confirm
  if (!current) return null
  const wrap = make('section', 'stack')
  wrap.dataset.zConfirm = '1'
  wrap.append(make('h3', '', '写操作确认卡'))
  wrap.append(kv([
    ['动作', current.actionId], ['请求', current.preview?.request_id],
    ['审计状态', current.preview?.audit_status ? label(STATUS_LABEL, current.preview.audit_status) : '待确认'],
    ['风险等级', current.preview?.risk_level],
  ]))
  if (current.preview?.audit_reason) wrap.append(make('p', 'muted', '审计说明：' + current.preview.audit_reason))
  if (current.preview?.audit_status === 'rejected') {
    wrap.append(make('p', 'danger', '该预览已被审计驳回，不能确认执行。'))
  }
  const rows = []
  if (Array.isArray(current.preview?.changes)) {
    for (const c of current.preview.changes) rows.push([c.field || c.key || '—', c.before ?? '—', c.after ?? '—'])
  } else if (Array.isArray(current.preview?.diff)) {
    for (const d of current.preview.diff) rows.push([d.field || d.key || '—', d.before ?? '—', d.after ?? '—'])
  } else if (current.preview?.plan?.changes) {
    for (const [k, v] of Object.entries(current.preview.plan.changes)) rows.push([k, '—', v])
  } else {
    rows.push(['参数', '—', JSON.stringify(current.params)])
  }
  wrap.append(table(['字段', '变更前', '变更后'], rows))
  if (current.preview?.warnings?.length) wrap.append(make('p', 'danger', '提示：' + current.preview.warnings.join('；')))
  if (current.preview?.request_id) {
    const reasonNode = area('confirm_reason', '补充业务理由（审计待定时可补充后再次确认）', 2, current.reason || '')
    reasonNode.dataset.reason = 'confirm'
    wrap.append(fieldRow('业务理由', reasonNode))
  }
  wrap.append(row(
    btn('确认执行', async () => {
      const reasonInput = wrap.querySelector('[data-reason="confirm"]')
      if (reasonInput) current.reason = reasonInput.value.trim()
      await confirmDecision(true)
    }, 'primary'),
    btn('取消', async () => confirmDecision(false)),
  ))
  return wrap
}

let dialogNode = null

function closeDialog() {
  if (!dialogNode) return
  try { dialogNode.close() } catch { /* 已关闭 */ }
  dialogNode.remove()
  dialogNode = null
}

function openDialog(title, content, closeHandler, options = {}) {
  closeDialog()
  const dlg = make('dialog', 'z-dialog' + (options.wide ? ' is-wide' : ''))
  const stack = make('div', 'stack')
  const head = make('div', 'spread')
  const closeBtn = btn('关闭', async () => {
    if (closeHandler) await closeHandler()
    else { closeDialog(); render() }
  }, 'soft')
  head.append(make('h3', '', title), closeBtn)
  stack.append(head, content)
  dlg.append(stack)
  dlg.addEventListener('cancel', async (event) => {
    event.preventDefault()
    if (closeHandler) await closeHandler()
    else { closeDialog(); render() }
  })
  document.body.append(dlg)
  dlg.showModal()
  dialogNode = dlg
  return dlg
}

function showConfirmModal() {
  if (!draft.confirm) return
  openDialog('二次确认与审计', confirmCard(), async () => { await confirmDecision(false) })
}

async function openConfirm(actionId, params, reason) {
  const conversationId = 'workbench-' + (crypto?.randomUUID?.() || String(Date.now()))
  const turnId = 'turn-' + Date.now()
  let preview = null
  let denied = null
  try {
    preview = await ctx.api('/api/zenan/write-ops/preview', {
      body: {
        action_id: actionId, params, conversation_id: conversationId, turn_id: turnId,
        operator_id: ctx.userId, operator_role: ctx.role, reason: reason || '',
        primary_model: 'qwen-plus',
      },
    })
  } catch (error) {
    // 审计驳回在 propose 阶段返回 HTTP 200 + code 4003，写操作已被拒绝但带回了操作视图
    if (error?.code === 4003 || error?.data?.audit_status === 'rejected') {
      denied = error?.data || null
    } else {
      throw error
    }
  }
  const data = denied || preview
  draft.confirm = {
    actionId, params, reason, conversationId, turnId,
    preview: denied ? { ...denied, audit_status: 'rejected' } : (data || preview),
    denied: Boolean(denied),
  }
  say(denied ? '预览已被审计驳回：' + String(data?.audit_reason || '需要补充业务依据').slice(0, 160) : '已生成写操作预览，请在弹窗中核对变更后确认或取消。', Boolean(denied))
  render()
  showConfirmModal()
}

async function openIntakeReport(subjectType, subjectId) {
  say('录入已确认，正在生成研判报告…')
  render()
  try {
    const report = await ctx.api('/api/zenan/reports/generate', { body: {
      subject_type: subjectType, subject_id: Number(subjectId),
      polish: true, operator_id: Number(ctx.userId),
    } })
    draft.reports.detail = report
    draft.studentReports = null
    draft.studentTab = 'report'
    draft.reportsLoaded = false
    say('录入已确认，研判报告 #' + report.report_id + ' 已生成。')
    await refreshStudentReports().catch(() => {})
    render()
    openDialog('研判报告 #' + report.report_id, reportDetailBlock(), async () => {
      draft.reports.detail = null
      closeDialog()
      render()
    }, { wide: true })
  } catch (error) {
    say('录入已确认，但研判报告生成失败：' + safeMessage(error), true)
    render()
  }
}

async function confirmDecision(approve) {
  const current = draft.confirm
  if (!current) return
  const p = current.preview || {}
  if (!approve) {
    if (p.request_id) {
      await ctx.api('/api/zenan/write-ops/cancel', { body: {
        request_id: p.request_id, conversation_id: current.conversationId,
        operator_id: ctx.userId, operator_role: ctx.role, reason: current.reason || '取消',
      } }).catch(() => {})
    }
    draft.confirm = null
    closeDialog()
    say('已取消本次写操作预览。')
    render()
    return
  }
  draft.confirmBusy = true
  let intakeReport = null
  try {
    const outcome = await ctx.api('/api/zenan/write-ops/confirm', { body: {
      request_id: p.request_id, confirm_token: p.confirm_token,
      confirm_turn_id: 'turn-' + Date.now(), conversation_id: current.conversationId,
      operator_id: ctx.userId, operator_role: ctx.role,
      user_confirmation: current.reason || '确认执行',
    } })
    const data = outcome || {}
    const result = data.result || {}
    draft.confirm = null
    closeDialog()
    if (data.audit_status === 'pending') {
      say('审计结果 pending（待人工复核）：' + String(data.audit_reason || '需补充业务依据或人工确认').slice(0, 160), true)
    } else if (data.audit_status === 'rejected') {
      say('审计驳回：' + String(data.audit_reason || '需调整内容').slice(0, 160), true)
    } else {
      say('已确认执行' + (data.request_id ? `（请求 ${data.request_id}）` : '') + '。')
      if (current.actionId === 'student.intake.confirm' && result.subject_type && result.subject_id) {
        draft.subject = { subject_type: result.subject_type, subject_id: Number(result.subject_id) }
        draft.studentTab = 'report'
        draft.chat = { log: [], input: '', busy: false, suggestions: [] }
        intakeReport = { subjectType: result.subject_type, subjectId: Number(result.subject_id) }
      }
    }
  } catch (error) {
    if (error?.status === 4003 || error?.code === 4003 || error?.status === 403) {
      const data = error?.data || error?.payload?.data || {}
      draft.confirm = { ...current, preview: { ...p, ...data, audit_status: data.audit_status || 'rejected', audit_reason: data.audit_reason || error?.payload?.message || '审计驳回' } }
      say('审计驳回（4003）：' + String(data.audit_reason || error?.payload?.message || '需要补充依据').slice(0, 160), true)
      showConfirmModal()
    } else {
      say(safeMessage(error), true)
      closeDialog()
    }
  } finally {
    draft.confirmBusy = false
    await refreshAfterWrite()
    if (draft.poolDetail?.potential_id) {
      await refreshPoolDetail(draft.poolDetail.potential_id).catch(() => {})
    }
    render()
    if (intakeReport) {
      await openIntakeReport(intakeReport.subjectType, intakeReport.subjectId)
    }
  }
}

function leadsTab() {
  const wrap = make('section', 'stack')
  const controls = row()
  const search = input('query', '姓名/手机号/意向国家', draft.query)
  search.addEventListener('change', () => { draft.query = search.value })
  const status = select('status', [['', '全部状态'], ['new', '新线索'], ['contacting', '跟进中'], ['qualified', '有意向'], ['signed', '已签约'], ['lost', '已流失']], draft.status)
  status.addEventListener('change', () => { draft.status = status.value })
  controls.append(search, status,
    btn('查询', async () => { draft.l.offset = 0; await refreshLeads(); render() }, 'primary'),
    btn('刷新', async () => { await refreshLeads(); if (draft.leadId) await refreshLead(draft.leadId); render() }))
  wrap.append(controls)
  if (!draft.l.items?.length) wrap.append(make('p', 'empty', '当前身份下没有可查看的线索。'))
  else {
    wrap.append(make('p', 'muted', `共 ${draft.l.total ?? 0} 条，当前显示 ${draft.l.items.length} 条`))
    wrap.append(table(['编号', '姓名', '联系方式', '学历', '意向国家', '意向专业', '来源', '状态', '操作'],
      draft.l.items.map(item => [
        '#' + item.id, item.customer_name, item.contact_info, item.education_level,
        item.intended_country, item.intended_major, item.source_channel,
        label(STATUS_LABEL, item.status),
        btn('查看详情与推荐', async () => { await refreshLead(item.id); draft.recOpen = true; render() }, 'soft'),
      ])))
  }
  wrap.append(row(
    btn('上一页', async () => { if (draft.l.offset > 0) { draft.l.offset = Math.max(0, draft.l.offset - draft.l.limit); await refreshLeads(); render() } }),
    btn('下一页', async () => { if (draft.l.offset + draft.l.limit < draft.l.total) { draft.l.offset += draft.l.limit; await refreshLeads(); render() } }),
  ))
  if (draft.leadId && draft.lead) {
    wrap.append(leadCard(draft.lead))
    if (draft.recOpen) wrap.append(recCard(draft.rec))
    wrap.append(btn(draft.recOpen ? '收起适配推荐' : '展开适配推荐', async () => { draft.recOpen = !draft.recOpen; render() }))

    wrap.append(make('h4', '', '线索状态更新（需审计确认）'))
    const statusSelect = select('target_status', [['new', '新线索'], ['contacting', '跟进中'], ['qualified', '有意向'], ['signed', '已签约'], ['lost', '已流失']], draft.lead.status || 'new')
    const lostReason = input('lost_reason', '目标为流失时请填写流失原因')
    const reason = input('update_reason', '目标为已签约/流失时填写业务原因')
    wrap.append(row(fieldRow('目标状态', statusSelect), fieldRow('流失原因', lostReason), fieldRow('业务原因', reason)))
    wrap.append(btn('提交状态更新预览', async () => {
      const params = { lead_id: draft.lead.id, target_status: statusSelect.value }
      if (statusSelect.value === 'lost') {
        if (!lostReason.value.trim()) { say('目标为 lost 时需填写流失原因。', true); render(); return }
        params.lost_reason = lostReason.value.trim()
      }
      if (reason.value.trim()) params.reason = reason.value.trim()
      await openConfirm('crm.lead.update_status', params, reason.value.trim())
    }, 'primary'))

    wrap.append(make('h4', '', '新建线索（需审计确认）'))
    const newName = input('new_customer_name', '客户姓名（必填）')
    const newContact = input('new_contact_info', '联系方式（手机/邮箱/微信，必填）')
    const newSource = input('new_source_channel', '来源渠道（可空）')
    const newOwner = input('new_owner_employee_id', '归属负责人员工编号（可空）', String(ctx.userId))
    wrap.append(row(fieldRow('客户姓名', newName), fieldRow('联系方式', newContact), fieldRow('来源渠道', newSource), fieldRow('负责人', newOwner)))
    wrap.append(btn('生成新建预览', async () => {
      if (!newName.value.trim() || !newContact.value.trim()) { say('客户姓名与联系方式为必填。', true); render(); return }
      const params = { customer_name: newName.value.trim(), contact_info: newContact.value.trim() }
      if (newSource.value.trim()) params.source_channel = newSource.value.trim()
      if (newOwner.value.trim()) params.owner_employee_id = Number(newOwner.value.trim())
      await openConfirm('crm.lead.create', params, '工作台新建客户线索')
    }, 'soft'))

    wrap.append(make('h4', '', '客户查重与归并（M1-07）'))
    const dedupeBtn = btn('对本线索查重', async () => {
      const dq = queryString(identity({ limit: 20 }))
      draft.dedupe = await ctx.api(`/api/zenan/dedupe/leads/${draft.lead.id}?` + dq)
      draft.dedupeHint = null
      render()
    })
    wrap.append(row(dedupeBtn, btn('查合并留痕', async () => {
      draft.dedupe = await ctx.api(`/api/zenan/dedupe/merge-logs?source_id=${draft.lead.id}&limit=20`)
      draft.dedupeHint = 'merge-logs'
      render()
    })))
    if (draft.dedupe && draft.dedupeHint !== 'merge-logs') wrap.append(dedupeResult())
    if (draft.dedupe && draft.dedupeHint === 'merge-logs') wrap.append(mergeLogsBlock(draft.dedupe))

    wrap.append(make('h4', '', '客户报告（M2-08）'))
    wrap.append(row(
      btn('生成客户画像报告', async () => {
        let subject = draft.rec?.subject
        if (!subject) {
          const rec = await ctx.api(`/api/zenan/leads/${draft.lead.id}/recommendation?` + queryString(identity())).catch(() => null)
          subject = rec?.subject
        }
        if (!subject) { say('该线索暂无关联画像，无法生成报告。', true); render(); return }
        const res = await ctx.api('/api/zenan/reports/generate', { body: {
          subject_type: subject.subject_type, subject_id: subject.subject_id, operator_id: Number(ctx.userId),
        } })
        say('报告已生成：' + (res?.report_id ?? '—'))
        await refreshReports()
        if (res?.report_id) draft.reports.detail = await ctx.api(`/api/zenan/reports/${res.report_id}`).catch(() => null)
        draft.open = { ...(draft.open || {}), reports: true }
        render()
        root.querySelector('[data-z-fold="reports"]')?.scrollIntoView({ block: 'start' })
      }, 'primary'),
      btn('查看本客户历史报告', async () => {
        draft.open = { ...(draft.open || {}), reports: true }
        draft.reports.detail = null
        await refreshReports()
        render()
        root.querySelector('[data-z-fold="reports"]')?.scrollIntoView({ block: 'start' })
      }),
    ))
  }
  return wrap
}

function dedupeResult() {
  const data = draft.dedupe || {}
  const wrap = make('section', 'stack')
  const items = data.candidates || data.items || []
  wrap.append(kv([
    ['结论', data.match_level === 'exact' ? '完全重复' : data.match_level === 'suspected' ? '疑似重复（需人工确认）' : '未发现重复'],
    ['候选数', items.length], ['建议动作', data.suggested_action || '—'],
  ]))
  if (items.length) {
    wrap.append(table(['编号', '姓名', '联系方式', '线索状态', '匹配级别', '匹配原因', '操作'], items.map(c => [
      '#' + c.lead_id, c.customer_name, c.contact_info_masked ?? c.contact_info, label(STATUS_LABEL, c.status),
      label(STATUS_LABEL, c.match_level || c.level),
      (c.matched_by || c.match_reasons || c.reasons || []).map(k => ({ name: '姓名', phone: '手机号' }[k] || k)).join('、'),
      c.lead_id === draft.leadId ? '本线索' : btn('合并到该线索', async () => {
        await openConfirm('crm.lead.merge', { source_id: draft.leadId, target_id: c.lead_id, reason: '工作台查重后人工确认合并' }, '客户查重疑似重复，人工确认合并')
      }),
    ])))
  } else {
    wrap.append(make('p', 'empty', '未发现疑似重复线索。'))
  }
  return wrap
}

function mergeLogsBlock(data) {
  const wrap = make('section', 'stack')
  wrap.append(make('h5', '', `合并留痕（共 ${data.total ?? 0}）`))
  if (!data.items?.length) wrap.append(make('p', 'empty', '暂无合并记录。'))
  else wrap.append(table(['编号', '源线索', '目标线索', '操作方', '请求号', '时间'], data.items.map(l => [
    '#' + l.id, l.source_id, l.target_id, l.operator_id, l.request_id, l.create_time,
  ])))
  return wrap
}

// ---------- 信息源与抽取 ----------

function fieldsTable(fields) {
  const entries = Object.entries(fields || {})
  if (!entries.length) return make('p', 'empty', '未抽取到字段。')
  return table(['字段', '标签', '值'], entries.map(([key, value]) => {
    let shown = value
    if (value && typeof value === 'object') {
      shown = value.value ?? value.raw_value
      if (shown === null || shown === undefined || shown === '' || value.status === 'missing') shown = '—'
      else if (typeof shown === 'object') shown = JSON.stringify(shown)
    }
    return [key, PROFILE_LABELS[key] || (FIELDS.find(f => f[0] === key) || [key, ''])[1] || '—', shown === null || shown === undefined || shown === '' ? '—' : String(shown)]
  }))
}

function inputTab() {
  const wrap = make('section', 'stack')
  const textArea = area('text', '粘贴咨询文本、简历要点或口述记录（可用下方浏览器录音转文字），AI 将自动抽取画像字段…', 5, draft.text)
  textArea.addEventListener('input', () => { draft.text = textArea.value })
  wrap.append(fieldRow('文本信息源', textArea))
  wrap.append(voiceControls(textArea))
  wrap.append(row(
    btn('提交文本并抽取', async () => {
      if (!textArea.value.trim()) { say('请输入信息文本。', true); render(); return }
      const result = await ctx.api('/api/zenan/sources/text', { body: {
        content: textArea.value.trim(), source_type: 'text', operator_id: String(ctx.userId), auto_extract: true,
      } })
      draft.text = ''
      draft.lastExtract = result?.parse_result?.extraction || result?.extraction || result
      draft.uploadResult = { kind: 'text', ...result }
      say('提交成功：信息源 #' + (result?.id ?? '—'))
      await refreshExtras()
      render()
    }, 'primary'),
    btn('仅做抽取测试（不落库）', async () => {
      if (!textArea.value.trim()) { say('请输入信息文本。', true); render(); return }
      draft.lastExtract = await ctx.api('/api/zenan/extraction/extract', { body: {
        text: textArea.value.trim(), operator_id: String(ctx.userId),
      } })
      say('抽取完成。')
      render()
    }),
    btn('入线预览（不落库）', async () => {
      if (!textArea.value.trim()) { say('请输入信息文本。', true); render(); return }
      const result = await ctx.api('/api/zenan/leads/intake/preview', { body: {
        text: textArea.value.trim(), operator_id: Number(ctx.userId),
      } })
      draft.intakePreview = result
      say('已生成入线预览（未落库）。')
      render()
    }),
  ))
  if (draft.intakePreview) {
    const p = draft.intakePreview
    const pv = p.preview || {}
    wrap.append(make('h4', '', '入线预览（未落库）'))
    wrap.append(kv([
      ['客户姓名', pv.customer_name || '—'], ['联系方式', pv.contact_info || '—'],
      ['来源渠道', pv.source_channel || '—'], ['负责人', pv.owner?.name || '—'],
      ['抽取置信度', p.intake_confidence ?? '—'], ['是否重复', p.duplicates?.match_level || '未发现'],
    ]))
    wrap.append(fieldsTable(p.extracted_fields || {}))
    if (p.missing_required?.length) wrap.append(make('p', 'danger', '缺少必填：' + p.missing_required.join('；')))
    if (p.duplicate_warnings?.length) wrap.append(make('p', 'danger', p.duplicate_warnings.join('；')))
    if (p.follow_up_questions?.length) wrap.append(make('p', 'muted', '建议追问：' + p.follow_up_questions.join('；')))
    wrap.append(btn('提交线索新建（需审计确认）', async () => {
      const payload = p.write_op || { action_id: 'crm.lead.create', params: p.suggested_params || {} }
      await openConfirm(payload.action_id, payload.params, '按入线预览新建客户线索')
    }, 'primary'))
    wrap.append(btn('清除预览', async () => { draft.intakePreview = null; render() }))
  }
  if (draft.lastExtract) {
    wrap.append(make('h4', '', '最近一次抽取结果'))
    const ex = draft.lastExtract
    wrap.append(kv([
      ['字段数', Object.keys(ex.fields || {}).length], ['冲突', ex.conflicts?.length ?? 0],
      ['关键词字段', Object.keys(ex.keyword_fields || {}).length], ['LLM 字段', Object.keys(ex.llm_fields || {}).length],
      ['脱敏', ex.masked ? '是' : '否'],
    ]))
    wrap.append(fieldsTable(ex.fields || {}))
    if (ex.conflicts?.length) wrap.append(make('p', 'muted', '冲突字段：' + (ex.conflicts || []).map(c => (c.field || c) + '').join('、')))
    if (ex.warnings?.length) wrap.append(make('p', 'muted', '提示：' + ex.warnings.join('；')))
  }
  if (draft.uploadResult?.kind === 'excel' && draft.uploadResult.items?.length) {
    wrap.append(make('h4', '', `Excel 入库结果（${draft.uploadResult.items.length} 行）`))
    wrap.append(table(['行号', '信息源', '解析状态', '姓名', '手机号', '抽取字段数'], draft.uploadResult.items.map(it => {
      const f = it.fields || {}
      const pick = (k) => {
        const v = f[k]
        if (!v) return '—'
        const s = typeof v === 'object' ? (v.value ?? v.raw_value) : v
        return s === null || s === undefined || s === '' ? '—' : String(s)
      }
      return [it.row_number ?? '—', it.source_id ? '#' + it.source_id : '—', label(STATUS_LABEL, it.parse_status), pick('name'), pick('phone'), Object.keys(f).length || '—']
    })))
  }

  wrap.append(make('h4', '', '模板下载'))
  wrap.append(row(
    btn('下载 CSV 模板', async () => { await download('/api/zenan/sources/templates/profile.csv', 'profile模板.csv') }),
    btn('下载 XLSX 模板', async () => { await download('/api/zenan/sources/templates/profile.xlsx', 'profile模板.xlsx') }),
  ))

  const fileInput = make('input')
  fileInput.type = 'file'
  fileInput.accept = '.pdf,.docx,.txt,.md,.xlsx,.csv,.json'
  const fileLabel = make('span', 'muted', draft.uploadMsg || '未选择文件')
  fileInput.addEventListener('change', () => {
    draft.uploadMsg = fileInput.files?.[0]?.name || ''
    fileLabel.textContent = draft.uploadMsg || '未选择文件'
  })
  const isAudio = () => /\.(mp3|mp4|mpeg|mpga|m4a|wav|webm)$/i.test(fileInput.files?.[0]?.name || '')
  const isExcel = () => /\.(xlsx?|csv)$/i.test(fileInput.files?.[0]?.name || '')
  wrap.append(make('h4', '', '文件 / Excel 信息源'))
  wrap.append(row(fileInput, fileLabel))
  wrap.append(row(
    btn('上传文件并抽取', async () => {
      const file = fileInput.files?.[0]
      if (!file) { say('请先选择文件。', true); render(); return }
      if (isAudio()) {
        say('不再上传音频文件：请使用上方「浏览器录音转文字」，识别后的文字会填入文本信息源。', true); render(); return
      }
      const form = new FormData()
      if (isExcel()) {
        form.append('file', file)
        form.append('run_async', 'false')
        form.append('operator_id', String(ctx.userId))
        const result = await ctx.api('/api/zenan/sources/file', { body: form })
        draft.uploadResult = { kind: 'excel', ...result }
        say(`Excel 已入库：共 ${result?.items?.length ?? result?.total ?? 0} 行。`)
      } else {
        form.append('file', file)
        form.append('auto_extract', 'true')
        form.append('operator_id', String(ctx.userId))
        const result = await ctx.api('/api/zenan/sources/file', { body: form })
        draft.uploadResult = { kind: 'file', ...result }
        draft.lastExtract = result?.parse_result?.extraction || result?.extraction || null
        say(`文件已入库并抽取（信息源 #${result?.id ?? '—'}）。`)
      }
      await refreshExtras()
      render()
    }, 'primary'),
  ))

  wrap.append(make('h4', '', '最近信息源'))
  if (!draft.src.items?.length) wrap.append(make('p', 'empty', '暂无信息源记录。'))
  else {
    wrap.append(table(['编号', '类型', '文件名/内容', '解析状态', '抽取字段数', '操作方', '创建时间', '操作'],
      draft.src.items.slice(0, 20).map(item => [
        '#' + item.id, item.source_type, item.file_name || String(item.raw_content || '').slice(0, 30) || '—',
        label(STATUS_LABEL, item.parse_status),
        Object.keys(item.parse_result?.extraction?.fields || item.parse_result?.fields || {}).length || '—',
        item.operator_id, item.create_time,
        btn('查看', async () => {
          draft.srcDetail = await ctx.api(`/api/zenan/sources/${item.id}`)
          render()
        }, 'soft'),
      ])))
  }
  if (draft.srcDetail) {
    wrap.append(make('h5', '', `信息源 #${draft.srcDetail.id} 详情`))
    wrap.append(kv([
      ['类型', draft.srcDetail.source_type], ['文件名', draft.srcDetail.file_name],
      ['解析状态', label(STATUS_LABEL, draft.srcDetail.parse_status)],
      ['解析错误', draft.srcDetail.parse_error], ['操作方', draft.srcDetail.operator_id],
      ['创建时间', draft.srcDetail.create_time],
    ]))
    const fields = draft.srcDetail.parse_result?.extraction?.fields || draft.srcDetail.parse_result?.fields || {}
    if (Object.keys(fields).length) wrap.append(fieldsTable(fields))
    if (draft.srcDetail.raw_content) wrap.append(pre(make('pre', 'muted', String(draft.srcDetail.raw_content).slice(0, 3000))))
    if (draft.srcDetail.parse_result?.extraction?.warnings?.length) {
      wrap.append(make('p', 'muted', '提示：' + draft.srcDetail.parse_result.extraction.warnings.join('；')))
    }
  }
  wrap.append(btn('刷新信息源', async () => { await refreshExtras(); render() }))
  return wrap
}

function voiceControls(textArea) {
  const wrap = make('div', 'stack')
  const v = draft.voice
  const supported = voiceSupported()
  const busy = ['requesting', 'listening', 'recognizing'].includes(v.state)
  const stateText = v.state === 'unsupported' && !window.isSecureContext ? VOICE_LABEL.insecure : (VOICE_LABEL[v.state] || '')
  if (!supported) {
    wrap.append(row(btn('浏览器录音转文字', async () => {
      say(window.isSecureContext ? '此浏览器不支持语音输入，请改用文字输入。' : VOICE_LABEL.insecure, true)
      render()
    })))
    wrap.append(make('p', 'muted', window.isSecureContext ? '此浏览器不支持语音输入，请改用文字输入。' : VOICE_LABEL.insecure))
    return wrap
  }
  if (busy) {
    wrap.append(row(
      btn('停止识别', async () => { voice?.stop(); render() }),
      btn('取消识别', async () => { voice?.cancel(); render() }),
    ))
    wrap.append(make('p', 'muted', stateText))
    return wrap
  }
  if (!v.informed) {
    wrap.append(row(btn('浏览器录音转文字', async () => {
      v.informed = true
      render()
    }, 'primary')))
    return wrap
  }
  wrap.append(make('p', 'muted', VOICE_DISCLOSURE + ' 识别文字会填入上方文本框，不会自动提交。'))
  wrap.append(row(
    btn('开始识别', async () => {
      const current = ensureVoice()
      current.start(textArea.value)
      draft.voice.state = current.state
      render()
    }, 'primary'),
    btn('收起', async () => { v.informed = false; render() }),
  ))
  if (stateText) wrap.append(make('p', v.state === 'done' ? 'muted' : 'danger', stateText))
  return wrap
}

function pre(node) { return node }

async function download(path, fallbackName, options) {
  if (!ctx.blobApi) { say('当前工作台未提供文件下载能力。', true); render(); return }
  const { blob, filename } = await ctx.blobApi(path, options || {})
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename || fallbackName
  document.body.append(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 4000)
  say('已开始下载：' + (filename || fallbackName))
}

// ---------- 批量任务 ----------

function batchTab() {
  const wrap = make('section', 'stack')
  const file = make('input')
  file.type = 'file'
  file.accept = '.xlsx,.csv'
  const owner = input('owner_employee_id', '负责人员工编号（可空）')
  const link = select('link_lead', [['false', '仅抽取入库（不建线索）'], ['true', '抽取后批量转为线索']], 'false')
  wrap.append(row(fieldRow('Excel/CSV 文件', file), fieldRow('归属负责人', owner), fieldRow('导入模式', link)))
  wrap.append(row(btn('上传并创建任务', async () => {
    if (!file.files?.[0]) { say('请选择 Excel 或 CSV 文件。', true); render(); return }
    const form = new FormData()
    form.append('file', file.files[0])
    form.append('run_async', 'true')
    form.append('link_lead', link.value)
    form.append('created_by', String(ctx.userId))
    form.append('created_role', ctx.role)
    if (owner.value.trim()) form.append('owner_employee_id', owner.value.trim())
    const job = await ctx.api('/api/zenan/batch/jobs/excel', { body: form })
    draft.jobId = job?.job_id ?? job?.id ?? null
    say('任务已创建：' + (draft.jobId ?? '—'))
    await refreshExtras()
    await refreshJobDetail()
    render()
  }, 'primary')))

  if (draft.jobId) {
    wrap.append(make('h4', '', `当前任务 #${draft.jobId}`))
    if (draft.jobDetail) {
      const jd = draft.jobDetail
      wrap.append(kv([
        ['类型', jd.job_type], ['状态', label(STATUS_LABEL, jd.status)], ['进度', (jd.progress_percent ?? 0) + '%'],
        ['总数', jd.total], ['已处理', jd.processed], ['成功', jd.succeeded], ['失败', jd.failed],
      ]))
      if (jd.params) wrap.append(make('p', 'muted', '参数：' + JSON.stringify(jd.params)))
      if (jd.error_message) wrap.append(make('p', 'danger', '错误：' + jd.error_message))
      if (jd.items?.length) {
        wrap.append(table(['序号', '状态', '错误', '结果'], jd.items.slice(0, 50).map(item => [
          item.item_index, label(STATUS_LABEL, item.status), item.error_message || '—',
          item.result ? (item.result.lead?.lead_id ? '已建线索 #' + item.result.lead.lead_id : (item.result.source_id ? '信息源 #' + item.result.source_id : JSON.stringify(item.result).slice(0, 60))) : '—',
        ])))
      }
    }
    wrap.append(row(
      btn('刷新任务详情', async () => { await refreshJobDetail(); render() }),
      btn('转为线索', async () => {
        const res = await ctx.api(`/api/zenan/batch/jobs/${draft.jobId}/to-leads`, { body: {
          allow_duplicate: false, owner_employee_id: owner.value.trim() ? Number(owner.value.trim()) : undefined,
          operator_id: Number(ctx.userId), operator_role: ctx.role,
        } })
        say(`转线索完成：新增 ${res?.linked ?? res?.created ?? 0} 条，跳过 ${res?.skipped ?? 0} 条，失败 ${res?.failed ?? 0} 条。`)
        await refreshJobDetail()
        await refreshExtras()
        render()
      }),
      btn('重试失败项', async () => {
        const res = await ctx.api(`/api/zenan/batch/jobs/${draft.jobId}/retry`, { body: {
          operator_id: Number(ctx.userId), operator_role: ctx.role,
        } })
        say('已提交重试：' + JSON.stringify(res).slice(0, 120))
        await refreshJobDetail()
        render()
      }),
      btn('取消任务', async () => {
        await ctx.api(`/api/zenan/batch/jobs/${draft.jobId}/cancel`, { body: {
          operator_id: Number(ctx.userId), operator_role: ctx.role,
        } })
        say('已请求取消任务。')
        await refreshJobDetail()
        render()
      }),
      btn('查看失败清单', async () => {
        draft.failedItems = await ctx.api(`/api/zenan/batch/jobs/${draft.jobId}/failed-items`)
        render()
      }),
      btn('导出失败清单', async () => {
        await download(`/api/zenan/batch/jobs/${draft.jobId}/failures/export`, `batch-${draft.jobId}-failures.xlsx`)
      }),
    ))
  }
  if (draft.failedItems) {
    wrap.append(make('h5', '', `失败清单（${draft.failedItems.total ?? draft.failedItems.items?.length ?? 0}）`))
    if (draft.failedItems.items?.length) {
      wrap.append(table(['序号', '错误', '原始摘要'], draft.failedItems.items.slice(0, 50).map(it => [
        it.item_index ?? it.index, it.error_message || it.error, JSON.stringify(it.payload || it.raw || it).slice(0, 120),
      ])))
    } else wrap.append(make('p', 'empty', '没有失败项。'))
  }

  wrap.append(make('h4', '', '最近任务'))
  if (!draft.jobs.items?.length) wrap.append(make('p', 'empty', '暂无批量任务。'))
  else {
    wrap.append(table(['任务号', '类型', '状态', '进度', '成功', '失败', '创建时间', '操作'],
      draft.jobs.items.slice(0, 20).map(job => [
        '#' + (job.job_id ?? job.id), job.job_type, label(STATUS_LABEL, job.status),
        (job.progress_percent ?? 0) + '%', job.succeeded ?? 0, job.failed ?? 0, job.create_time || job.created_at,
        btn('查看', async () => { draft.jobId = job.job_id ?? job.id; await refreshJobDetail(); render() }, 'soft'),
      ])))
  }
  wrap.append(btn('刷新任务列表', async () => { await refreshExtras(); render() }))
  return wrap
}

// ---------- 人工复核 ----------

function reviewDetailBlock() {
  const wrap = make('section', 'stack')
  const detail = draft.review.detail
  wrap.append(make('h4', '', `复核记录 #${detail.id}`))
  wrap.append(kv([
    ['主体', detail.subject_type + ':' + detail.subject_id], ['产品线', detail.product_line],
    ['规则', detail.rule_id ? '#' + detail.rule_id : '—'], ['复核状态', detail.review_status],
    ['复核结论', label(STATUS_LABEL, detail.review_decision)], ['是否误判', detail.is_misjudgment ? '是' : '否'],
    ['复核人', detail.reviewer_id ? '#' + detail.reviewer_id : '—'], ['复核时间', detail.reviewed_at],
    ['复核备注', detail.review_note],
  ]))
  if (detail.auto_result_json) wrap.append(make('h5', '', '自动研判结果'))
  wrap.append(pre(make('pre', 'muted', JSON.stringify(detail.auto_result_json || {}, null, 2))))
  if (detail.override_result_json) wrap.append(make('h5', '', '人工覆盖结果'))
  if (detail.override_result_json) wrap.append(pre(make('pre', 'muted', JSON.stringify(detail.override_result_json, null, 2))))

  wrap.append(make('h5', '', '提交复核结论（写操作预览后确认）'))
  const decision = select('review_decision', [['approved', '通过（自动结果正确）'], ['overridden', '改判'], ['rejected', '样本无效']], detail.review_decision || 'approved')
  const misjudged = select('is_misjudgment', [['false', '未误判'], ['true', '系统误判']], detail.is_misjudgment ? 'true' : 'false')
  const overrideEligibility = select('override_eligibility', [['eligible', '符合'], ['not_matched', '不符合'], ['needs_info', '待补充信息']], 'eligible')
  const overrideLine = select('override_product_line', [['singapore_international', 'singapore_international'], ['germany_elite', 'germany_elite']], detail.product_line || 'singapore_international')
  const note = area('review_note', '复核说明（必填，误判时填写纠正理由）', 2, detail.review_note || '')
  wrap.append(row(fieldRow('复核结论', decision), fieldRow('是否误判', misjudged), fieldRow('复核备注', note)))
  wrap.append(row(fieldRow('改判结论', overrideEligibility), fieldRow('改判产品线', overrideLine)))
  wrap.append(row(
    btn('提交复核（需确认）', async () => {
      if (!note.value.trim()) { say('请填写复核说明。', true); render(); return }
      const params = {
        review_id: detail.id, review_decision: decision.value, review_note: note.value.trim(),
        is_misjudgment: misjudged.value === 'true',
      }
      if (decision.value === 'overridden') {
        params.override_result_json = {
          product_line: overrideLine.value, override_eligibility: overrideEligibility.value,
          auto_eligibility: detail.auto_result_json?.eligibility || null,
          reason: note.value.trim(),
        }
      }
      await openConfirm('profile.review.decide', params, '复核结论：' + note.value.trim())
    }, 'primary'),
  ))
  wrap.append(row(
    btn('生成规则修正草案', async () => {
      const res = await ctx.api(`/api/zenan/profile/reviews/${detail.id}/rule-edit/draft`, { body: {
        operator_id: Number(ctx.userId), operator_role: ctx.role,
        instruction: '根据人工复核结论修正规则，修正理由：' + (detail.review_note || '人工复核'),
      } })
      draft.review.draft = res
      say('已生成规则修正草案：' + (res?.summary || res?.error_message || '见下方'))
      render()
    }),
    btn('返回复核列表', async () => { draft.review.detail = null; draft.review.draft = null; render() }),
  ))
  if (draft.review.draft) {
    const d = draft.review.draft
    wrap.append(make('h6', '', '规则修正草案'))
    wrap.append(kv([['规则', d.rule_id ? '#' + d.rule_id : '—'], ['产品线', d.product_line], ['校验', d.validation?.valid ? '通过' : '未通过'], ['模型', d.model]]))
    if (d.summary) wrap.append(make('p', '', d.summary))
    if (d.error_message) wrap.append(make('p', 'danger', d.error_message))
    if (d.validation?.errors?.length) wrap.append(make('p', 'danger', '校验错误：' + d.validation.errors.join('；')))
    if (d.proposed_rule_content) wrap.append(pre(make('pre', 'muted', JSON.stringify(d.proposed_rule_content, null, 2))))
    if (d.write_ops_preview_payload) {
      wrap.append(btn('预览规则更新（写操作）', async () => {
        const payload = d.write_ops_preview_payload
        await openConfirm(payload.action_id, payload.params, '复核后按修正草案更新规则')
      }, 'primary'))
    }
  }
  return wrap
}

function reviewTab() {
  const wrap = make('section', 'stack')
  const cfg = draft.review.config
  if (cfg) {
    wrap.append(make('h4', '', '抽样配置'))
    wrap.append(kv([
      ['启用', cfg.enabled ? '是' : '否'], ['抽样率', cfg.sample_rate],
      ['抽样模式', cfg.sample_mode], ['产品线', cfg.product_line || '全部'],
      ['置信度阈值', cfg.confidence_threshold], ['更新人', cfg.updated_by], ['更新时间', cfg.update_time],
    ]))
  }
  if (draft.review.detail) {
    wrap.append(reviewDetailBlock())
    return wrap
  }
  if (draft.review.draft && !draft.review.detail) { /* noop */ }
  const total = draft.review.total ?? 0
  wrap.append(make('p', 'muted', `共 ${total} 条复核记录`))
  if (!draft.review.items?.length) wrap.append(make('p', 'empty', '暂无复核记录。'))
  else {
    wrap.append(table(['编号', '主体', '产品线', '规则', '复核状态', '自动结论', '复核结论', '是否误判', '操作'],
      draft.review.items.map(r => [
        '#' + r.id, r.subject_type + ':' + r.subject_id, r.product_line, r.rule_id ? '#' + r.rule_id : '—',
        r.review_status, r.auto_summary || '—',
        label(STATUS_LABEL, r.review_decision), r.is_misjudgment ? '是' : '否',
        btn('查看复核', async () => {
          draft.review.detail = await ctx.api(`/api/zenan/profile/reviews/${r.id}`)
          render()
        }, 'soft'),
      ])))
    wrap.append(row(
      btn('上一页', async () => { if (draft.review.offset > 0) { draft.review.offset = Math.max(0, draft.review.offset - draft.review.limit); await refreshReviews(); render() } }),
      btn('下一页', async () => { if (draft.review.offset + draft.review.limit < total) { draft.review.offset += draft.review.limit; await refreshReviews(); render() } }),
    ))
  }
  wrap.append(btn('刷新复核列表', async () => { await refreshReviews(); render() }))
  return wrap
}

// ---------- 报告与导出 ----------

function richText(value) {
  const box = make('div', 'z-rich')
  for (const rawLine of String(value || '').split(/\r?\n/)) {
    const line = rawLine.trim()
    if (!line) continue
    if (/^[-*·•]\s+/.test(line)) {
      let ul = box.lastElementChild
      if (!ul || ul.tagName !== 'UL') { ul = make('ul'); box.append(ul) }
      ul.append(make('li', '', line.replace(/^[-*·•]\s+/, '')))
    } else if (/^\d+[.、)）]\s*/.test(line)) {
      let ol = box.lastElementChild
      if (!ol || ol.tagName !== 'OL') { ol = make('ol'); box.append(ol) }
      ol.append(make('li', '', line.replace(/^\d+[.、)）]\s*/, '')))
    } else {
      box.append(make('p', '', line))
    }
  }
  return box
}

function reportValueText(value) {
  if (value === null || value === undefined || value === '') return '—'
  if (typeof value === 'object') return JSON.stringify(value, null, 0)
  return String(value)
}

function reportDetailBlock() {
  const detail = draft.reports.detail || {}
  const report = detail.report || {}
  const res = report.result || {}
  const narrative = report.narrative || {}
  const subject = report.subject || {}
  const product = report.product || {}
  const tracks = res.matched_tracks || []
  const reasons = res.reasons || []
  const missing = res.missing_info || []
  const questions = res.next_questions || report.next_questions || []
  const evidence = Array.isArray(report.evidence) ? report.evidence : []
  const verdictLabel = res.eligibility_label || res.eligibility || '—'
  const verdictClass = res.eligibility === 'matched' ? 'is-good'
    : (res.eligibility === 'not_matched' ? 'is-bad' : 'is-warn')
  const wrap = make('article', 'z-report')

  const head = make('header', 'z-report-head')
  const titleBox = make('div', 'stack z-report-titlebox')
  titleBox.append(make('p', 'z-report-eyebrow', `研判报告 #${detail.report_id ?? '—'}${report.report_version ? ' · ' + report.report_version : ''}`))
  titleBox.append(make('h3', 'z-report-title', subject.customer_name || '未命名客户'))
  const metaBits = [
    subject.subject_type_label || (detail.subject_type === 'formal' ? '正式学员' : '潜在学员'),
    product.short_name || product.country || detail.product_line,
    subject.contact_info,
  ].filter(Boolean)
  if (metaBits.length) titleBox.append(make('p', 'muted', metaBits.join(' · ')))
  const metaLine = [
    detail.generated_at || report.generated_at || detail.create_time,
    detail.generated_by ? '生成人 ' + detail.generated_by : '',
    detail.llm_mode ? '生成方式 ' + detail.llm_mode : '',
  ].filter(Boolean)
  if (metaLine.length) titleBox.append(make('p', 'z-report-meta', metaLine.join(' · ')))
  const verdict = make('span', 'z-report-verdict ' + verdictClass, verdictLabel)
  head.append(titleBox, verdict)
  wrap.append(head)

  const score = Number(res.match_score)
  const hasScore = res.match_score !== null && res.match_score !== undefined && Number.isFinite(score)
  const metrics = make('div', 'z-report-metrics')
  const scoreCard = make('div', 'z-report-metric')
  scoreCard.append(make('small', '', '匹配度'))
  scoreCard.append(make('strong', '', hasScore ? `${Math.round(score)} 分` : '—'))
  if (hasScore) {
    const bar = make('div', 'z-scorebar')
    const fill = make('i')
    fill.style.width = Math.max(0, Math.min(100, score)) + '%'
    bar.append(fill)
    scoreCard.append(bar)
  }
  if (res.match_label) scoreCard.append(make('span', 'muted', res.match_label))
  metrics.append(scoreCard)
  const rule = res.rule || {}
  const ruleCard = make('div', 'z-report-metric')
  ruleCard.append(make('small', '', '适配规则'))
  ruleCard.append(make('strong', '', rule.rule_name || '—'))
  ruleCard.append(make('span', 'muted', rule.rule_version ? String(rule.rule_version) : (rule.rule_id ? '规则 #' + rule.rule_id : '—')))
  metrics.append(ruleCard)
  const countCard = (name, value, note) => {
    const card = make('div', 'z-report-metric')
    card.append(make('small', '', name))
    card.append(make('strong', '', String(value)))
    if (note) card.append(make('span', 'muted', note))
    return card
  }
  metrics.append(countCard('命中通道', tracks.length, tracks.length ? '已通过硬条件' : '暂无命中'))
  metrics.append(countCard('支撑证据', evidence.length, evidence.length ? '来自画像证据库' : '暂无证据'))
  wrap.append(metrics)

  if (narrative.summary) {
    const sum = make('section', 'z-report-summary')
    sum.append(make('h4', '', '结论摘要'))
    sum.append(make('p', '', narrative.summary))
    wrap.append(sum)
  }

  const grid = make('div', 'z-report-grid')
  const leftCol = make('div', 'stack')
  if ((narrative.sections || []).length) {
    const sectionCard = make('section', 'z-report-card')
    sectionCard.append(make('h4', '', '详细解读'))
    for (const section of narrative.sections) {
      const block = make('div', 'z-rich-block')
      if (section.title) block.append(make('strong', '', section.title))
      block.append(richText(section.content))
      sectionCard.append(block)
    }
    leftCol.append(sectionCard)
  }
  if (tracks.length) {
    const trackCard = make('section', 'z-report-card')
    trackCard.append(make('h4', '', `命中培养通道（${tracks.length}）`))
    const list = make('div', 'z-track-grid')
    for (const track of tracks) {
      const card = make('div', 'z-track-card')
      const th = make('div', 'z-track-head')
      th.append(make('strong', '', track.track_name || track.track_id || '未命名通道'))
      if (track.duration) th.append(make('span', 'z-chip', String(track.duration)))
      card.append(th)
      if ((track.sub_projects || []).length) {
        const tags = make('div', 'z-tags')
        for (const sub of track.sub_projects) {
          const label = typeof sub === 'string' ? sub : `${sub.name || ''}${sub.duration ? '（' + sub.duration + '）' : ''}`
          tags.append(make('span', 'z-tag', label))
        }
        card.append(tags)
      }
      if ((track.reasons || []).length) {
        const ul = make('ul')
        for (const reason of track.reasons) ul.append(make('li', '', reason))
        card.append(ul)
      }
      list.append(card)
    }
    trackCard.append(list)
    leftCol.append(trackCard)
  }
  if (reasons.length && !narrative.summary) {
    const rc = make('section', 'z-report-card')
    rc.append(make('h4', '', '推荐依据'))
    const ul = make('ul', 'z-report-list')
    for (const reason of reasons) ul.append(make('li', '', reason))
    rc.append(ul)
    leftCol.append(rc)
  }
  const rightCol = make('div', 'stack')
  if (missing.length) {
    const mc = make('section', 'z-report-card')
    mc.append(make('h4', '', `待补信息（${missing.length}）`))
    const tags = make('div', 'z-tags')
    for (const item of missing) tags.append(make('span', 'z-tag is-warn', item))
    mc.append(tags)
    rightCol.append(mc)
  }
  if (questions.length) {
    const qc = make('section', 'z-report-card')
    qc.append(make('h4', '', '下一步建议'))
    const ol = make('ol', 'z-report-list')
    for (const q of questions) ol.append(make('li', '', q))
    qc.append(ol)
    rightCol.append(qc)
  }
  if (product.overview) {
    const pc = make('section', 'z-report-card')
    pc.append(make('h4', '', '产品概览'))
    pc.append(make('strong', '', [product.short_name, product.country].filter(Boolean).join(' · ') || detail.product_line || ''))
    pc.append(richText(product.overview))
    rightCol.append(pc)
  }
  if (leftCol.childElementCount || rightCol.childElementCount) {
    grid.append(leftCol, rightCol)
    wrap.append(grid)
  }
  if (evidence.length) {
    const evDetails = make('details', 'z-report-evidence')
    evDetails.append(make('summary', '', `支撑证据（${evidence.length} 条）`))
    const evList = make('div', 'z-evidence-list')
    for (const ev of evidence) {
      const item = make('div', 'z-evidence-item')
      const value = reportValueText(ev.value)
      item.append(make('strong', '', `${ev.field_label || ev.field || '字段'}：${value.length > 120 ? value.slice(0, 120) + '…' : value}`))
      const src = [ev.source_type, ev.source_ref ? '#' + ev.source_ref : '', ev.observed_at ? String(ev.observed_at).replace('T', ' ') : ''].filter(Boolean).join(' · ')
      if (src) item.append(make('small', '', src))
      if (ev.raw_text) item.append(make('small', '', '原文：' + String(ev.raw_text).slice(0, 150)))
      evList.append(item)
    }
    evDetails.append(evList)
    wrap.append(evDetails)
  }
  if (report.disclaimer) wrap.append(make('p', 'z-report-disclaimer', report.disclaimer))
  const raw = make('details')
  raw.append(make('summary', '', '查看原始 JSON 数据'))
  raw.append(make('pre', 'muted', JSON.stringify(report, null, 2)))
  wrap.append(raw)
  wrap.append(row(
    btn('导出本报告 Excel', async () => {
      await download('/api/zenan/reports/export', `report-${detail.report_id}.xlsx`, {
        body: {
          subject_type: detail.subject_type, subject_ids: [detail.subject_id],
          product_line: detail.product_line || undefined, polish: false,
          operator_id: Number(ctx.userId),
        },
      })
    }, 'primary'),
    btn('返回报告列表', async () => { draft.reports.detail = null; render() }),
  ))
  return wrap
}

function reportsTab() {
  const wrap = make('section', 'stack')
  if (draft.reports.detail) return wrap.append(reportDetailBlock()), wrap
  wrap.append(make('p', 'muted', `共 ${draft.reports.total ?? 0} 份报告`))
  if (!draft.reports.items?.length) wrap.append(make('p', 'empty', '暂无报告。可到「线索与推荐」中为某个客户生成报告。'))
  else {
    wrap.append(table(['编号', '主体', '产品线', '生成方式', '生成人', '生成时间', '操作'],
      draft.reports.items.map(r => [
        '#' + r.report_id, r.subject_type + ':' + r.subject_id, r.product_line, r.llm_mode,
        r.generated_by, r.create_time,
        row(
          btn('详情', async () => { draft.reports.detail = await ctx.api(`/api/zenan/reports/${r.report_id}`); render() }, 'soft'),
          btn('导出', async () => {
            await download('/api/zenan/reports/export', `report-${r.report_id}.xlsx`, {
              body: {
                subject_type: r.subject_type, subject_ids: [r.subject_id],
                product_line: r.product_line || undefined, polish: false,
                operator_id: Number(ctx.userId),
              },
            })
          }),
        ),
      ])))
    wrap.append(row(
      btn('上一页', async () => { if (draft.reports.offset > 0) { draft.reports.offset = Math.max(0, draft.reports.offset - draft.reports.limit); await refreshReports(); render() } }),
      btn('下一页', async () => { if (draft.reports.offset + draft.reports.limit < (draft.reports.total ?? 0)) { draft.reports.offset += draft.reports.limit; await refreshReports(); render() } }),
    ))
  }
  wrap.append(btn('刷新报告列表', async () => { await refreshReports(); render() }))
  return wrap
}

// ---------- 画像规则 ----------

function rulesTab() {
  const wrap = make('section', 'stack')
  const dims = draft.dims
  if (dims) {
    wrap.append(make('h3', '', `画像维度（${dims.dimensions?.length ?? 0} 维）`))
    wrap.append(table(['维度', '问题', '推导方式', '易变'], (dims.dimensions || []).map(d => [
      d.name, d.question, d.derivation, d.volatile ? '是' : '否',
    ])))
  }
  wrap.append(make('h3', '', `画像规则库（共 ${draft.rules.total ?? 0} 条）`))
  if (!draft.rules.items?.length) wrap.append(make('p', 'empty', '暂无规则数据。'))
  else {
    wrap.append(table(['编号', '产品线', '规则名', '优先级', '状态', '更新时间', '操作'],
      draft.rules.items.map(rule => [
        '#' + rule.id, rule.product_line, rule.rule_name, rule.priority ?? '—',
        rule.status ? '启用' : '停用', rule.updated_at || rule.created_at,
        btn('查看规则', async () => {
          draft.ruleDetail = await ctx.api(`/api/zenan/profile/rules/${rule.id}`)
          render()
        }, 'soft'),
      ])))
  }
  if (draft.ruleDetail) {
    const r = draft.ruleDetail
    wrap.append(make('h4', '', `规则 #${r.id} · ${r.rule_name}`))
    wrap.append(kv([['产品线', r.product_line], ['优先级', r.priority], ['状态', r.status ? '启用' : '停用'], ['更新时间', r.updated_at]]))
    if (r.rule_content) wrap.append(pre(make('pre', 'muted', JSON.stringify(r.rule_content, null, 2))))
  }
  wrap.append(btn('刷新规则', async () => { await refreshExtras(); render() }))
  return wrap
}

// ---------- 写操作 ----------

function opsTab() {
  const wrap = make('section', 'stack')
  wrap.append(make('p', 'muted', '所有写入均遵循 preview → confirm → audit → execute；LLM 不直接写库。可在「线索与推荐」页发起状态更新、新建线索、合并等预览。'))
  const status = select('op_status', [['', '全部状态'], ['pending_confirm', '待确认'], ['approved', '已通过'], ['rejected', '已驳回'], ['executed', '已执行'], ['cancelled', '已取消'], ['failed', '失败']], draft.opFilter.status)
  status.addEventListener('change', () => { draft.opFilter.status = status.value })
  const action = input('op_action', '动作ID（如 crm.lead.update_status）', draft.opFilter.action_id)
  action.addEventListener('change', () => { draft.opFilter.action_id = action.value.trim() })
  wrap.append(row(fieldRow('状态筛选', status), fieldRow('动作筛选', action), btn('查询操作记录', async () => {
    draft.opFilter.action_id = action.value.trim(); draft.ops.offset = 0; await refreshOps(); render()
  }, 'primary')))
  if (!draft.ops.items?.length) wrap.append(make('p', 'empty', '暂无写操作记录。'))
  else {
    wrap.append(make('h4', '', `写操作记录（共 ${draft.ops.total ?? 0}）`))
    wrap.append(table(['请求号', '动作', '类型', '操作方', '状态', '目标', '时间', '操作'], draft.ops.items.map(op => [
      op.request_id, op.action_id, op.operation_kind, op.operator_id, label(STATUS_LABEL, op.status),
      op.target_table ? `${op.target_table}:${op.target_id ?? '—'}` : '—', op.create_time,
      btn('查看', async () => {
        draft.opDetail = await ctx.api(`/api/zenan/write-ops/${op.request_id}?` + queryString(identity()))
        render()
      }, 'soft'),
    ])))
    wrap.append(row(
      btn('上一页', async () => { if (draft.ops.offset > 0) { draft.ops.offset = Math.max(0, draft.ops.offset - draft.ops.limit); await refreshOps(); render() } }),
      btn('下一页', async () => { if (draft.ops.offset + draft.ops.limit < (draft.ops.total ?? 0)) { draft.ops.offset += draft.ops.limit; await refreshOps(); render() } }),
    ))
  }
  if (draft.opDetail) {
    const d = draft.opDetail
    wrap.append(make('h4', '', `写操作详情 ${d.request_id}`))
    wrap.append(kv([
      ['动作', d.action_id], ['状态', label(STATUS_LABEL, d.status)], ['审计状态', d.audit_status],
      ['审计说明', d.audit_reason], ['发起人', d.operator_id], ['发起角色', d.operator_role],
      ['目标', d.target_table + ':' + d.target_id], ['时间', d.create_time], ['更新', d.update_time],
    ]))
    if (d.before) wrap.append(make('h5', '', '变更前'))
    if (d.before) wrap.append(pre(make('pre', 'muted', JSON.stringify(d.before, null, 2))))
    if (d.after) wrap.append(make('h5', '', '变更后（计划）'))
    if (d.after) wrap.append(pre(make('pre', 'muted', JSON.stringify(d.after, null, 2))))
    if (d.events?.length) {
      wrap.append(make('h5', '', '事件流水'))
      wrap.append(table(['时间', '事件', '操作方', '说明'], d.events.map(e => [
        e.create_time, e.event_type || e.event, e.operator_id, e.message || e.detail || e.reason || '—',
      ])))
    }
  }
  wrap.append(btn('刷新操作记录', async () => { await refreshOps(); render() }))
  return wrap
}

// ---------- 统计与合规 ----------

function statsTab() {
  const wrap = make('section', 'stack')
  const s = draft.stats
  if (s) {
    wrap.append(make('h3', '', '处理统计'))
    wrap.append(kv([
      ['信息源', s.processing?.sources ?? 0], ['评估次数', s.processing?.evaluations ?? 0],
      ['主体数', s.processing?.subjects ?? 0], ['报告数', s.processing?.reports ?? 0],
      ['复核数', s.processing?.reviews ?? 0], ['启用规则', s.processing?.rules_enabled ?? 0],
    ]))
    if (s.match) {
      wrap.append(make('h4', '', '产品匹配'))
      wrap.append(kv([
        ['匹配率', (s.match.match_rate ?? 0) + '%'], ['匹配', `${s.match.matched ?? 0}/${s.match.total_products ?? 0}`],
        ['未匹配', s.match.not_matched ?? 0], ['需补充', s.match.needs_info ?? 0],
      ]))
    }
    if (s.field_missing) {
      wrap.append(make('h4', '', '字段缺失率'))
      wrap.append(make('p', 'muted', `缺失率 ${(s.field_missing.missing_rate ?? 0)}%（${s.field_missing.missing_slots ?? 0}/${s.field_missing.slots ?? 0}）`))
      if (s.field_missing.by_field?.length) {
        wrap.append(table(['字段', '缺失数', '缺失率'], s.field_missing.by_field.map(f => [
          f.field || f.name, f.missing ?? f.count, (f.rate ?? f.missing_rate ?? 0) + '%',
        ])))
      }
    }
    if (s.period) wrap.append(make('p', 'muted', `统计区间：${JSON.stringify(s.period)}`))
  } else {
    wrap.append(make('p', 'empty', '暂无统计数据。'))
  }
  wrap.append(row(
    btn('刷新统计', async () => { await refreshStats(); render() }, 'primary'),
    btn('刷新报告', async () => { await refreshReports(); render() }),
  ))
  if (draft.reports?.items?.length) {
    wrap.append(make('h4', '', `最近报告（共 ${draft.reports.total ?? 0}）`))
    wrap.append(table(['编号', '主体', '产品线', '生成时间'], draft.reports.items.slice(0, 10).map(r => [
      '#' + r.report_id, r.subject_type + ':' + r.subject_id, r.product_line || '—', r.create_time,
    ])))
  }
  if (draft.bad) {
    wrap.append(make('h4', '', `badcase 周统计（近 ${draft.bad.weeks ?? 0} 周，共 ${draft.bad.total ?? 0}）`))
    if (!draft.bad.weekly?.length) wrap.append(make('p', 'empty', '暂无 badcase。'))
    else {
      wrap.append(table(['周', '区间', '数量'], draft.bad.weekly.map(w => [
        w.week, `${w.week_start} ~ ${w.week_end}`, w.count,
      ])))
    }
  }
  const pol = draft.policy
  if (pol) {
    wrap.append(make('h3', '', '合规与脱敏（M1-08）'))
    wrap.append(make('p', 'muted', `脱敏说明：${pol.masking || '—'}`))
    wrap.append(table(['角色', '可执行动作'], Object.entries(pol.roles || {}).map(([role, actions]) => [
      role, (actions || []).join('、') || '—',
    ])))
    if (draft.retention?.length) {
      wrap.append(make('h4', '', '数据保留策略'))
      wrap.append(table(['数据类型', '保留天数', '启用', '更新时间'], draft.retention.map(r => [
        r.data_type, r.retention_days, r.enabled ? '是' : '否', r.update_time,
      ])))
    }
  }
  wrap.append(make('h4', '', '授权与访问日志'))
  wrap.append(row(
    btn('刷新授权与日志', async () => { await refreshComplianceData(); render() }),
    btn('刷新全部（统计/合规）', async () => { await refreshStats(); await refreshReports(); await refreshComplianceData(); render() }),
  ))
  if (draft.authLoaded) {
    if (!draft.auths.length) wrap.append(make('p', 'empty', '暂无授权记录。'))
    else wrap.append(table(['编号', '客户', '授权人', '授权类型', '范围', '状态', '到期时间'], draft.auths.slice(0, 20).map(a => [
      '#' + a.id, a.customer_profile_id ?? a.subject_id, a.authorized_by ?? a.owner_id, a.scope_type || a.auth_type,
      a.scope, a.status || (a.revoked_at ? '已撤销' : '有效'), a.expires_at,
    ])))
  }
  if (draft.accessLoaded) {
    if (!draft.accessLogs.length) wrap.append(make('p', 'empty', '暂无访问日志。'))
    else wrap.append(table(['时间', '操作方', '动作', '对象', '结果'], draft.accessLogs.slice(0, 20).map(log => [
      log.create_time, log.operator_id, log.action || log.action_type,
      (log.target_type || '') + ':' + (log.target_id ?? '—'), log.result || log.status,
    ])))
  }
  return wrap
}

// ---------- 学生中心（单页：左侧名单/星图 + 右侧学生档案） ----------

const LEVEL_COLORS = { high_intent: '#A23D2C', intervene: '#B8791B', watch: '#2F6F8F', unreached: '#6B7A72' }
const LEVEL_NAMES = [['high_intent', '高意向'], ['intervene', '可介入'], ['watch', '待观察'], ['unreached', '未触达']]

function sameSubject(a, b) {
  return Boolean(a && b && a.subject_type === b.subject_type && Number(a.subject_id) === Number(b.subject_id))
}

function metric(name, value) {
  const cell = make('div')
  cell.append(make('small', '', name), make('strong', '', String(value ?? '—')))
  return cell
}

function levelBadge(base) {
  const chip = make('span', 'z-chip')
  chip.style.borderLeft = '4px solid ' + (base.level_color || LEVEL_COLORS[base.level] || '#9a9a9a')
  const text = base.subject_type === 'formal'
    ? `正式学员${base.composite_score != null ? ' · 综合 ' + base.composite_score : ''}`
    : `${base.level_label || '潜在学员'}${base.composite_score != null ? ' · 综合 ' + base.composite_score : ''}`
  chip.textContent = text
  return chip
}

function rosterPanel() {
  const wrap = make('div', 'stack')
  const head = make('div', 'spread')
  head.append(make('h2', '', '学员名单'), btn('刷新', async () => { await refreshRoster(); render() }, 'soft'))
  wrap.append(head)
  const views = make('div', 'row')
  for (const [id, text] of [['star', '星图'], ['list', '名单']]) {
    const b = btn(text, async () => { draft.view = id; render() })
    if (draft.view === id) b.classList.add('primary')
    views.append(b)
  }
  wrap.append(views)
  const kw = input('roster_kw', '姓名 / 联系方式 / 来源', draft.keyword)
  kw.addEventListener('input', () => { draft.keyword = kw.value })
  kw.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') { event.preventDefault(); (async () => { await refreshRoster(); render() })() }
  })
  wrap.append(row(kw, btn('搜索', async () => { draft.keyword = kw.value; await refreshRoster(); render() }, 'primary')))
  const counts = draft.roster.counts || {}
  const levelCounts = counts.by_level || {}
  const legend = make('div', 'z-legend')
  for (const [value, name] of [['', '全部'], ...LEVEL_NAMES]) {
    const chip = btn(`${name} ${value ? (levelCounts[value] ?? 0) : (counts.total ?? draft.roster.total ?? 0)}`, async () => {
      draft.levelFilter = draft.levelFilter === value ? '' : value
      await refreshRoster(); render()
    }, 'z-chip')
    chip.classList.add('z-legend-item')
    chip.style.borderLeft = '4px solid ' + (value ? LEVEL_COLORS[value] : '#9a9a9a')
    if (draft.levelFilter === value) chip.classList.add('is-on')
    chip.dataset.level = value || 'all'
    legend.append(chip)
  }
  wrap.append(legend)
  const claimSel = select('roster_claim', [['', '全部认领状态'], ['available', '可认领'], ['claimed', '已认领'], ['mine', '我的认领']], draft.claimFilter || '')
  claimSel.addEventListener('change', async () => { draft.claimFilter = claimSel.value; await refreshRoster(); render() })
  wrap.append(claimSel)
  wrap.append(make('p', 'muted', `共 ${draft.roster.total ?? 0} 位学员 · 点击${draft.view === 'star' ? '亮点' : '名单'}查看档案`))
  if (!draft.roster.items?.length) {
    wrap.append(make('p', 'empty', '暂无符合条件的学员。'))
    return wrap
  }
  wrap.append(draft.view === 'star' ? starField() : rosterList())
  return wrap
}

function starField() {
  const wrap = make('div', 'z-pool-map')
  const items = draft.roster.items || []
  const golden = 2.399963229728653
  items.forEach((item, index) => {
    const spread = Math.sqrt((index + 0.5) / Math.max(1, items.length))
    const ring = 0.16 + spread * 0.34
    const angle = index * golden
    const left = 50 + Math.cos(angle) * ring * 82
    const top = 50 + Math.sin(angle) * ring * 82
    const score = Number(item.composite_score) || 60
    const size = 2.4 + Math.min(2.6, Math.max(0, score - 40) / 24)
    const b = make('button', 'z-star')
    b.type = 'button'
    b.dataset.level = item.level || 'unreached'
    b.dataset.subjectType = item.subject_type
    b.dataset.subjectId = String(item.subject_id)
    b.dataset.claim = item.claim_status === 'available' ? '' : (item.claim_status || '')
    b.style.left = left.toFixed(1) + '%'
    b.style.top = top.toFixed(1) + '%'
    b.style.width = size.toFixed(2) + 'rem'
    b.style.height = size.toFixed(2) + 'rem'
    b.style.background = item.level_color || LEVEL_COLORS[item.level] || '#6B7A72'
    b.textContent = String(item.name || '?').slice(0, 1)
    b.title = `${item.name || '学员'} · ${item.level_label || ''}${item.composite_score != null ? ' · 综合 ' + item.composite_score : ''}${item.can_claim ? ' · 可认领' : ''}`
    if (sameSubject(draft.subject, item)) b.classList.add('is-active')
    b.addEventListener('click', () => { selectStudent(item) })
    wrap.append(b)
  })
  if (!items.length) wrap.append(make('p', 'empty', '暂无亮点'))
  return wrap
}

function rosterList() {
  const wrap = make('div', 'z-roster-list')
  for (const item of draft.roster.items || []) {
    const b = make('button', 'z-roster-item')
    b.type = 'button'
    if (sameSubject(draft.subject, item)) b.classList.add('is-active')
    const dot = make('span', 'z-dot')
    dot.style.background = item.level_color || LEVEL_COLORS[item.level] || '#6B7A72'
    const text = make('span', 'stack')
    text.append(make('strong', '', `${item.name || '未命名'} · ${item.subject_type === 'formal' ? '正式' : '潜在'}`))
    const meta = item.claim_status === 'available'
      ? '可认领'
      : (item.claimed_by_name ? '认领人 ' + item.claimed_by_name : (item.level_label || ''))
    text.append(make('small', 'muted', `${item.level_label || ''}${meta ? ' · ' + meta : ''}`))
    b.append(dot, text)
    b.addEventListener('click', () => { selectStudent(item) })
    wrap.append(b)
  }
  return wrap
}

function fieldGrid(fields) {
  const grid = make('div', 'z-field-grid')
  for (const f of fields || []) {
    const cell = make('div', 'z-field-cell')
    const value = f.value === null || f.value === undefined || f.value === ''
      ? (f.missing ? '待补' : '—')
      : (typeof f.value === 'object' ? JSON.stringify(f.value) : String(f.value))
    cell.append(make('small', '', (f.label || f.field_key) + (f.locked ? ' · 已锁定' : '') + (f.needs_review ? ' · 待复核' : '') + (f.source === 'profile' ? ' · 来自档案' : '')))
    cell.append(make('span', '', value))
    grid.append(cell)
  }
  return grid
}

function overviewTab() {
  const data = draft.student || {}
  const base = data.student || {}
  const wrap = make('div', 'stack')
  if (base.warnings?.length) {
    wrap.append(make('p', 'notice', '提示：' + base.warnings.map(w => typeof w === 'string' ? w : (w.message || w.code || JSON.stringify(w))).join('；')))
  }
  const dims = base.dimensions || []
  wrap.append(make('h3', '', `画像维度（${dims.length} 维）`))
  for (const d of dims) {
    const scorePct = Math.round(Math.max(0, Math.min(1, Number(d.score) || 0)) * 100)
    const node = make('div', 'z-dim')
    node.append(make('span', '', `${d.name || d.key}${d.volatile ? ' · 易变' : ''}${d.conflict ? ' · 冲突' : ''}`))
    const bar = make('div', 'z-dim-bar')
    const fill = make('i')
    fill.style.width = scorePct + '%'
    bar.append(fill)
    node.append(bar)
    node.append(make('span', '', d.score == null ? '待评估' : `${scorePct} 分`))
    wrap.append(node)
  }
  const missing = base.missing_fields || []
  wrap.append(make('h3', '', '待补字段'))
  wrap.append(make('p', 'muted', missing.length ? missing.map(k => PROFILE_LABELS[k] || k).join('、') : '暂无缺失字段。'))
  return wrap
}

function fieldsTab() {
  const data = draft.student || {}
  const fields = data.student?.fields || []
  const wrap = make('div', 'stack')
  wrap.append(make('p', 'muted', `共 ${fields.length} 个字段，待补 ${data.student?.missing_fields?.length ?? 0} 个。`))
  wrap.append(fieldGrid(fields))
  wrap.append(make('p', 'muted', '需要修改？点击上方「编辑画像字段」，提交后在弹窗中二次确认。'))
  return wrap
}

function chatTab() {
  const wrap = make('div', 'stack')
  const log = draft.chat.log || []
  const box = make('div', 'z-chat-log')
  if (!log.length) {
    box.append(make('p', 'empty', '直接说需求，例如：“帮这个学生看看新加坡本科怎么申”“还缺哪些信息，下一步怎么跟进”。'))
  }
  for (const msg of log) {
    const bubble = make('div', 'z-chat-msg ' + (msg.role === 'user' ? 'user' : 'assistant'))
    bubble.textContent = msg.content || ''
    if (msg.error) bubble.append(make('p', 'danger', msg.error))
    box.append(bubble)
  }
  wrap.append(box)
  const textArea = area('chat_input', '输入你对这位学员的问题…（Ctrl+Enter 发送）', 3, draft.chat.input || '')
  textArea.addEventListener('input', () => { draft.chat.input = textArea.value })
  textArea.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) { event.preventDefault(); sendChat() }
  })
  wrap.append(textArea)
  wrap.append(row(
    btn(draft.chat.busy ? '辅导员思考中…' : '发送', () => sendChat(), 'primary'),
    btn('清空对话', () => { draft.chat = { log: [], input: '', busy: false, suggestions: [] }; render() }),
  ))
  if (draft.chat.suggestions?.length) {
    const sug = make('div', 'row')
    for (const text of draft.chat.suggestions) {
      sug.append(btn(text, () => { draft.chat.input = text; render() }, 'soft'))
    }
    wrap.append(sug)
  }
  return wrap
}

async function sendChat() {
  const message = (draft.chat.input || '').trim()
  if (!message || draft.chat.busy || !draft.subject) return
  const history = (draft.chat.log || [])
    .filter(m => m.role === 'user' || m.role === 'assistant')
    .slice(-10)
    .map(m => ({ role: m.role, content: m.content }))
  draft.chat.log.push({ role: 'user', content: message })
  draft.chat.input = ''
  draft.chat.busy = true
  render()
  try {
    const data = await ctx.api(`/api/zenan/students/${draft.subject.subject_type}/${draft.subject.subject_id}/chat`, {
      body: { message, history, operator_id: Number(ctx.userId), operator_role: ctx.role },
    })
    draft.chat.log.push({ role: 'assistant', content: data?.reply || '（无回复）' })
    draft.chat.suggestions = data?.suggestions || []
  } catch (error) {
    draft.chat.log.push({ role: 'assistant', content: '', error: safeMessage(error) })
    say(safeMessage(error), true)
  } finally {
    draft.chat.busy = false
    await refreshAfterWrite()
    render()
  }
}

async function refreshStudentReports() {
  const subject = draft.subject
  if (!subject) {
    draft.studentReports = { total: 0, items: [] }
    return
  }
  draft.studentReports = await ctx.api(
    `/api/zenan/reports?subject_type=${subject.subject_type}&subject_id=${subject.subject_id}&limit=5`,
  ) || { total: 0, items: [] }
}

function studentReportTab() {
  const wrap = make('div', 'stack')
  const data = draft.studentReports
  wrap.append(row(
    btn('刷新报告', async () => { await refreshStudentReports(); render() }),
    btn('生成报告', () => openReportDialog(), 'primary'),
  ))
  if (!data) {
    wrap.append(make('p', 'muted', '尚未加载报告。'))
    return wrap
  }
  if (!data.items?.length) {
    wrap.append(make('p', 'empty', '该学员暂无研判报告，点击「生成报告」。'))
    return wrap
  }
  wrap.append(table(['编号', '产品线', '生成时间', '操作'], data.items.map(r => [
    '#' + r.report_id, r.product_line || '—', r.create_time,
    row(
      btn('查看', async () => {
        const detail = await ctx.api(`/api/zenan/reports/${r.report_id}`)
        draft.reports.detail = detail
        openDialog('研判报告 #' + r.report_id, reportDetailBlock(), async () => { draft.reports.detail = null; closeDialog(); render() }, { wide: true })
      }, 'soft'),
      btn('导出', async () => {
        await download('/api/zenan/reports/export', `report-${r.report_id}.xlsx`, {
          body: {
            subject_type: r.subject_type, subject_ids: [r.subject_id],
            product_line: r.product_line || undefined, polish: false,
            operator_id: Number(ctx.userId),
          },
        })
      }),
    ),
  ])))
  return wrap
}

function studentLeadTab() {
  const data = draft.student || {}
  const base = data.student || {}
  const wrap = make('div', 'stack')
  if (base.lead) {
    wrap.append(leadCard(base.lead))
    wrap.append(row(
      btn('更新线索状态', () => openStatusDialog(), 'primary'),
      btn('刷新档案', async () => { await refreshStudent(); render() }),
    ))
  } else if (base.claim?.can_claim) {
    wrap.append(make('p', 'muted', '这个潜在学员还没有认领，认领后会生成一条跟进线索。'))
    wrap.append(btn('认领到我的线索', async () => {
      await openConfirm('potential.claim', { potential_id: Number(base.subject_id), owner_employee_id: Number(ctx.userId) }, '从学生中心认领')
    }, 'primary'))
  } else {
    wrap.append(make('p', 'empty', '该学员暂无线索。'))
  }
  if (base.claim) {
    const claimLabel = { claimed: '已认领', available: '可认领', formal: '正式档案' }[base.claim.claim_status] || base.claim.claim_status || '—'
    wrap.append(kv([
      ['认领状态', claimLabel],
      ['认领人', base.claim.claimed_by_name || '—'],
      ['认领时间', base.claim.claimed_at || '—'],
      ['关联线索', base.claim.lead_id ? '#' + base.claim.lead_id : '—'],
      ['不可认领原因', base.claim.claim_block_reason || '—'],
    ]))
  }
  if (base.recommendation) {
    wrap.append(recCard({ recommendation: base.recommendation, profile_source: 'student' }))
  }
  return wrap
}

function actionBar() {
  const data = draft.student || {}
  const base = data.student || {}
  const actions = make('div', 'z-actions')
  if (base.subject_type === 'potential' && base.claim?.can_claim) {
    actions.append(btn('认领到我的线索', async () => {
      await openConfirm('potential.claim', { potential_id: Number(base.subject_id), owner_employee_id: Number(ctx.userId) }, '从学生中心认领')
    }, 'primary'))
  }
  actions.append(btn('快速录入', () => openIntakeDialog(), 'primary'))
  if (base.can_edit) actions.append(btn('编辑画像字段', () => openFieldEditDialog()))
  if (base.lead?.lead_id) actions.append(btn('更新线索状态', () => openStatusDialog()))
  actions.append(btn('生成报告', () => openReportDialog(), 'primary'))
  actions.append(btn('管理台', () => openManageDialog()))
  return actions
}

function studentCard() {
  const wrap = make('div', 'stack')
  if (!draft.student) {
    wrap.append(make('p', 'empty', draft.subject ? '正在加载学员档案…' : '从左侧星图或名单中选择一位学员。'))
    return wrap
  }
  const data = draft.student
  const base = data.student || {}
  const head = make('div', 'spread')
  const title = make('div', 'stack')
  title.append(make('h2', '', `${base.name || '未命名学员'}`))
  title.append(make('p', 'muted', `${base.subject_type === 'formal' ? '正式学员' : '潜在学员'} · ${base.contact_info || '—'} · 来源：${base.source_channel || '—'}`))
  head.append(title, levelBadge(base))
  wrap.append(head)
  const metrics = make('div', 'z-metric')
  const fields = base.fields || []
  const filled = fields.filter(f => f.value !== null && f.value !== undefined && f.value !== '').length
  metrics.append(metric('综合评分', base.composite_score ?? '—'))
  metrics.append(metric('画像置信度', base.portrait_confidence != null ? Math.round(Number(base.portrait_confidence) * 100) + '%' : '—'))
  metrics.append(metric('字段完整度', `${filled}/${fields.length || 22}`))
  const claimText = base.subject_type === 'formal'
    ? (base.claimed_by_name ? '负责人 ' + base.claimed_by_name : '—')
    : (base.claim?.claim_status === 'claimed' ? (base.claim.claimed_by_name || '已认领') : (base.can_claim ? '可认领' : (base.claim?.claim_block_reason || '—')))
  metrics.append(metric('认领状态', claimText))
  wrap.append(metrics)
  wrap.append(actionBar())
  const tabs = make('div', 'z-tabs')
  for (const [id, text] of [['overview', '总览'], ['fields', '画像字段'], ['chat', 'AI 顾问'], ['lead', '线索与推荐'], ['report', '研判报告']]) {
    const b = btn(text, async () => {
      draft.studentTab = id
      if (id === 'report' && !draft.studentReports) {
        try { await refreshStudentReports() } catch (error) { say(safeMessage(error), true) }
      }
      render()
    }, 'soft')
    b.setAttribute('aria-pressed', draft.studentTab === id ? 'true' : 'false')
    tabs.append(b)
  }
  wrap.append(tabs)
  const panel = make('div', 'stack')
  if (draft.studentTab === 'fields') panel.append(fieldsTab())
  else if (draft.studentTab === 'chat') panel.append(chatTab())
  else if (draft.studentTab === 'lead') panel.append(studentLeadTab())
  else if (draft.studentTab === 'report') panel.append(studentReportTab())
  else panel.append(overviewTab())
  wrap.append(panel)
  return wrap
}

function studentCenter() {
  const shell = make('div', 'z-shell' + (draft.view === 'star' ? ' is-star' : ''))
  const left = make('aside', 'z-left')
  left.append(rosterPanel())
  const right = make('section', 'z-right')
  right.append(studentCard())
  shell.append(left, right)
  return shell
}

// ---------- 弹窗：快速录入 / 编辑字段 / 状态 / 报告 / 管理台 ----------

function openIntakeDialog() {
  const state = { text: '', file: null, payload: null, fields: {}, busy: false, error: '' }
  const content = make('div', 'stack')
  const redraw = () => drawIntake(state, redraw, content)
  redraw()
  openDialog('快速录入（录入 → 抽取确认 → 审计确认）', content, async () => { closeDialog(); render() })
}

function drawIntake(state, redraw, content) {
  content.replaceChildren()
  if (!state.payload) {
    content.append(make('p', 'muted', '第 1 步：粘贴咨询记录或上传文本/简历（txt/md/docx/pdf），AI 抽取字段后再确认。'))
    const textArea = area('intake_text', '粘贴咨询文本、简历要点或口述记录…', 6, state.text)
    textArea.addEventListener('input', () => { state.text = textArea.value })
    const fileInput = make('input')
    fileInput.type = 'file'
    fileInput.accept = '.txt,.md,.docx,.pdf'
    fileInput.addEventListener('change', () => { state.file = fileInput.files?.[0] || null })
    content.append(fieldRow('文本内容', textArea), fieldRow('或 上传文件（xlsx 请走管理台批量导入）', fileInput))
    const run = async () => {
      if (state.busy) return
      state.busy = true; state.error = ''
      try {
        let data
        if (state.file && !state.text.trim()) {
          const form = new FormData()
          form.append('file', state.file)
          form.append('operator_id', String(ctx.userId))
          form.append('operator_role', ctx.role)
          data = await ctx.api('/api/zenan/students/quick-intake/file', { body: form })
        } else {
          if (!state.text.trim()) { state.error = '请输入文本，或选择一个文件。'; redraw(); return }
          data = await ctx.api('/api/zenan/students/quick-intake/text', { body: {
            content: state.text.trim(), operator_id: Number(ctx.userId), operator_role: ctx.role,
          } })
        }
        state.payload = data || {}
        state.fields = {}
        for (const f of state.payload.fields || []) {
          if (f.value !== null && f.value !== undefined && f.value !== '') state.fields[f.field_key] = f.value
        }
        redraw()
      } catch (error) {
        state.error = safeMessage(error)
        redraw()
      } finally {
        state.busy = false
      }
    }
    content.append(row(btn(state.busy ? '正在抽取…' : '抽取字段', run, 'primary'), btn('取消', async () => { closeDialog(); render() })))
    if (state.error) content.append(make('p', 'danger', state.error))
    return
  }
  const p = state.payload
  content.append(make('p', 'muted', `第 2 步：核对抽取字段（可修改/补充）。来源记录 #${p.source_id}，仍缺 ${p.missing_fields?.length ?? 0} 个字段。`))
  if (p.warnings?.length) content.append(make('p', 'notice', '提示：' + p.warnings.join('；')))
  if (p.needs_review?.length) content.append(make('p', 'notice', '需复核字段：' + p.needs_review.join('、')))
  const grid = make('div', 'z-intake-fields')
  for (const field of p.fields || []) {
    const cell = make('label', 'field')
    cell.append(make('span', 'muted', field.label + (field.missing ? '（待补）' : '')))
    const inp = make('input')
    inp.type = 'text'
    inp.value = state.fields[field.field_key] ?? ''
    inp.placeholder = field.missing ? '待补充' : ''
    inp.addEventListener('input', () => {
      const v = inp.value.trim()
      if (v) state.fields[field.field_key] = v
      else delete state.fields[field.field_key]
    })
    cell.append(inp)
    grid.append(cell)
  }
  content.append(grid)
  const excerpt = make('details')
  excerpt.append(make('summary', '', '查看原文摘要'))
  excerpt.append(make('p', 'muted', p.text_excerpt || '—'))
  content.append(excerpt)
  content.append(row(
    btn('返回修改文本/文件', () => { state.payload = null; state.fields = {}; state.error = ''; redraw() }),
    btn('确认并写入画像', async () => {
      if (!Object.keys(state.fields).length) { state.error = '至少保留一个字段后再确认。'; redraw(); return }
      await openConfirm('student.intake.confirm', { source_id: p.source_id, fields: state.fields }, '快速录入确认')
    }, 'primary'),
  ))
  if (state.error) content.append(make('p', 'danger', state.error))
}

function openFieldEditDialog() {
  const data = draft.student || {}
  const base = data.student || {}
  const fields = base.fields || []
  const original = {}
  const values = {}
  for (const f of fields) {
    original[f.field_key] = f.value ?? ''
    values[f.field_key] = f.value ?? ''
  }
  const content = make('div', 'stack')
  content.append(make('p', 'muted', '修改或补充字段，留空表示不写入。提交后进入审计确认，执行后会追加人工锁证据。'))
  const grid = make('div', 'z-intake-fields')
  for (const f of fields) {
    const cell = make('label', 'field')
    cell.append(make('span', 'muted', (f.label || f.field_key) + (f.locked ? '（已锁定）' : '')))
    const inp = make('input')
    inp.type = 'text'
    inp.value = values[f.field_key] ?? ''
    inp.addEventListener('input', () => { values[f.field_key] = inp.value })
    cell.append(inp)
    grid.append(cell)
  }
  content.append(grid)
  const errorBox = make('p', 'danger')
  content.append(row(
    btn('提交修改', async () => {
      const changed = {}
      for (const f of fields) {
        const next = String(values[f.field_key] ?? '').trim()
        const prev = String(original[f.field_key] ?? '').trim()
        if (next !== prev) changed[f.field_key] = next
      }
      if (!Object.keys(changed).length) { errorBox.textContent = '没有字段发生变化。'; return }
      errorBox.textContent = ''
      await openConfirm('profile.fields.update', {
        subject_type: base.subject_type, subject_id: Number(base.subject_id), fields: changed,
      }, '人工补录/修改画像字段')
    }, 'primary'),
    btn('取消', async () => { closeDialog(); render() }),
  ))
  content.append(errorBox)
  openDialog('编辑画像字段', content, async () => { closeDialog(); render() })
}

function openStatusDialog() {
  const data = draft.student || {}
  const lead = data.student?.lead || {}
  if (!lead.lead_id) { say('该学员暂无线索，无法更新状态。', true); render(); return }
  const content = make('div', 'stack')
  content.append(kv([['线索', '#' + lead.lead_id], ['当前状态', label(STATUS_LABEL, lead.status)]]))
  const statusSel = select('lead_status', ['new', 'contacting', 'qualified', 'signed', 'lost'].map(s => [s, label(STATUS_LABEL, s)]), lead.status || 'contacting')
  const lost = input('lead_lost', '若标记为 lost，请填写流失原因')
  const reason = input('lead_reason', '更新原因（会进入审计说明）')
  content.append(fieldRow('目标状态', statusSel), fieldRow('流失原因', lost), fieldRow('更新原因', reason))
  const errorBox = make('p', 'danger')
  content.append(row(
    btn('提交更新', async () => {
      const params = { lead_id: Number(lead.lead_id), target_status: statusSel.value }
      if (statusSel.value === 'lost') {
        if (!lost.value.trim()) { errorBox.textContent = '标记 lost 需要填写流失原因。'; return }
        params.lost_reason = lost.value.trim()
      }
      if (reason.value.trim()) params.reason = reason.value.trim()
      errorBox.textContent = ''
      await openConfirm('crm.lead.update_status', params, reason.value.trim() || '更新线索状态')
    }, 'primary'),
    btn('取消', async () => { closeDialog(); render() }),
  ))
  content.append(errorBox)
  openDialog('更新线索状态', content, async () => { closeDialog(); render() })
}

function openReportDialog() {
  const data = draft.student || {}
  const base = data.student || {}
  if (!base.subject_type || !base.subject_id) return
  const rec = base.recommendation || {}
  const lines = [...new Set([
    ...(rec.recommendations || []).map(r => r.product_line),
    ...(rec.other_products || []).map(r => (typeof r === 'string' ? r : r.product_line)),
  ].filter(Boolean))]
  const content = make('div', 'stack')
  content.append(make('p', 'muted', `主体：${base.subject_type}:${base.subject_id} · ${base.name || ''}`))
  const lineSel = select('report_line', [['', '自动匹配默认产品线'], ...lines.map(l => [l, l])], lines[0] || '')
  const polish = make('input')
  polish.type = 'checkbox'
  polish.checked = true
  content.append(row(fieldRow('产品线', lineSel), fieldRow('AI 润色', polish)))
  const errorBox = make('p', 'danger')
  content.append(row(
    btn('生成报告并查看', async () => {
      try {
        const report = await ctx.api('/api/zenan/reports/generate', { body: {
          subject_type: base.subject_type, subject_id: Number(base.subject_id),
          product_line: lineSel.value || undefined, polish: polish.checked,
          operator_id: Number(ctx.userId),
        } })
        draft.reports.detail = report
        draft.studentReports = null
        draft.studentTab = 'report'
        say('报告已生成：#' + report.report_id)
        await refreshStudentReports().catch(() => {})
        render()
        openDialog('研判报告 #' + report.report_id, reportDetailBlock(), async () => { draft.reports.detail = null; closeDialog(); render() }, { wide: true })
      } catch (error) {
        errorBox.textContent = safeMessage(error)
      }
    }, 'primary'),
    btn('取消', async () => { closeDialog(); render() }),
  ))
  content.append(errorBox)
  openDialog('生成研判报告', content, async () => { closeDialog(); render() })
}

function openManageDialog() {
  const content = make('div', 'stack')
  const tools = [
    ['batch', '批量任务（M1-10）', batchTab],
    ['review', '人工复核（M1-05）', reviewTab],
    ['reports', '报告与导出（M2-08）', reportsTab],
    ['rules', '画像规则与维度（M1-03）', rulesTab],
    ['ops', '写操作记录（M3-12）', opsTab],
    ['stats', '统计与合规（M1-08 / M2-08）', statsTab],
  ]
  for (const [key, title, fn] of tools) {
    const fold = make('details', 'z-fold')
    fold.dataset.zFold = key
    fold.open = Boolean(draft.open?.[key])
    fold.addEventListener('toggle', () => {
      draft.open = draft.open || {}
      draft.open[key] = fold.open
    })
    fold.append(make('summary', '', title))
    const inner = make('div', 'stack')
    inner.append(fn())
    fold.append(inner)
    content.append(fold)
  }
  openDialog('管理台（按需展开）', content, async () => { closeDialog(); render() })
}

function render() {
  if (!ctx || !root) return
  const body = root.querySelector('[data-z-body]')
  if (!body) return
  const active = document.activeElement?.dataset?.keep
  body.replaceChildren()
  const notice = make('p', 'notice')
  notice.dataset.zNotice = '1'
  notice.textContent = draft.notice?.text || ''
  if (draft.notice?.bad) notice.className = 'notice danger'
  body.append(studentCenter(), notice)
  if (draft.error) { notice.textContent = draft.error; notice.className = 'notice danger' }
  if (active) {
    const next = body.querySelector(`[data-keep="${CSS.escape(active)}"]`)
    next?.focus?.()
  }
}

function boot() {
  const header = make('section', 'stack')
  header.append(make('p', 'muted', '紫南 · 学生中心：左侧挑选学员，右侧一站式查看画像、认领/修改（弹窗二次确认+审计）、线索与推荐、报告；批量/复核/规则/记录/统计收在「管理台」。'))
  const bodyNode = make('div', 'stack')
  bodyNode.dataset.zBody = '1'
  const holder = make('section', 'stack')
  holder.append(header, bodyNode)
  root.replaceChildren(holder)
  render()
  ;(async () => {
    await refreshAll()
    render()
  })()
}

export function zenan(rootNode, context) {
  root = rootNode
  ctx = context
  const key = String(context?.userId || '') + ':' + String(context?.role || '')
  if (key !== sessionKey) {
    sessionKey = key
    draft.leadId = null; draft.lead = null; draft.rec = null; draft.confirm = null
    draft.pool = { total: 0, counts: null, levels: [], items: [] }
    draft.poolFilter = { level: '', keyword: '', claim: '' }
    draft.poolDetail = null
    draft.open = {}
    draft.notice = { text: '', bad: false }
    draft.error = ''
    draft.ops = { items: [], total: 0, limit: 20, offset: 0 }
    draft.opFilter = { status: '', action_id: '', operation_kind: '' }
    draft.authLoaded = false; draft.accessLoaded = false
    draft.reportsLoaded = false
    draft.l = { total: 0, items: [], limit: 12, offset: 0 }
    draft.query = ''; draft.status = ''
    draft.view = 'star'
    draft.roster = { total: 0, counts: null, items: [] }
    draft.keyword = ''; draft.levelFilter = ''; draft.claimFilter = ''
    draft.subject = null; draft.student = null; draft.studentTab = 'overview'
    draft.chat = { log: [], input: '', busy: false, suggestions: [] }
    draft.studentReports = null
  }
  boot()
}
