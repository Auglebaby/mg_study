// M0-04 admin console. The backend enforces admin and append-only review.
const BASE = '/api/junjie/audit'
const V = '20261222-audit-ledger-v6'
function h(tag, className = '', ...children) {
  const node = document.createElement(tag)
  if (className) node.className = className
  for (const child of children) if (child != null) node.append(child instanceof Node ? child : document.createTextNode(String(child)))
  return node
}
function style() {
  if (document.querySelector('link[data-jj-audit]')) return
  const link = document.createElement('link'); link.rel = 'stylesheet'; link.dataset.jjAudit = V
  link.href = `/api/junjie/ui/integration/audit-console.css?v=${V}`; document.head.append(link)
}

export const AUDIT_STATUS_LABELS = Object.freeze({ approved: '通过', rejected: '驳回', pending: '待审核', bypassed: '已跳过' })
export const AUDIT_ACTION_LABELS = Object.freeze({ db_write: '数据写入', db_read: '数据读取', llm_audit: '模型调用', manual_override: '人工改判', high_risk: '高风险操作' })
export const AUDIT_TARGET_LABELS = Object.freeze({
  daily_management_ai_observation: '管理观察草稿',
  report_generation: '报告草稿',
  student_score: '学生成绩',
  customer_profile: '客户档案',
  student_admin_service: '学生管理服务',
  crm_lead: '客户线索',
  llm_model_config: '模型配置',
  ai_audit_log: '审计日志',
  student_feedback_ticket: '学生反馈工单',
})

export function auditStatusLabel(value) { return Object.hasOwn(AUDIT_STATUS_LABELS, value) ? AUDIT_STATUS_LABELS[value] : (value || '未知') }
export function auditActionLabel(value) { return Object.hasOwn(AUDIT_ACTION_LABELS, value) ? AUDIT_ACTION_LABELS[value] : (value || '未记录') }
export function auditTargetLabel(value) { return Object.hasOwn(AUDIT_TARGET_LABELS, value) ? AUDIT_TARGET_LABELS[value] : (value || '未指定对象') }
export function auditTime(value, withSeconds = false) {
  if (typeof value !== 'string' || !value.trim()) return '—'
  const text = value.trim().replace('T', ' ')
  return text.length >= (withSeconds ? 19 : 16) ? text.slice(0, withSeconds ? 19 : 16) : text
}

export function auditConsole(root, ctx) {
  style()
  if (ctx.role !== 'admin') {
    root.replaceChildren(h('p', 'ja-empty', '仅管理员可查看审计日志与人工复核。'))
    return
  }
  const state = { status: '', module: '', offset: 0, limit: 30, items: [], total: 0, openId: null, openItem: null, openLoading: false, openError: '' }
  let detailSeq = 0
  const filterStatus = h('select'); filterStatus.dataset.action = 'audit-filter-status'; filterStatus.id = 'ja-filter-status'
  for (const [v, label] of [['', '全部有效结论'], ['pending', '待审核'], ['approved', '通过'], ['rejected', '驳回']]) {
    const option = h('option', '', label); option.value = v; filterStatus.append(option)
  }
  const moduleInput = h('input'); moduleInput.placeholder = '模块名，例如 M3-05'; moduleInput.maxLength = 64; moduleInput.id = 'ja-filter-module'
  const status = h('p', 'ja-count', '正在读取审计日志…'); status.setAttribute('role', 'status'); status.setAttribute('aria-live', 'polite')
  const tbody = h('tbody')
  const pager = h('div', 'ja-pager')

  const statusPill = outcome => {
    const pill = h('span', `ja-pill ja-${outcome || 'unknown'}`)
    const dot = h('span', 'ja-dot'); dot.setAttribute('aria-hidden', 'true')
    pill.append(dot, auditStatusLabel(outcome))
    return pill
  }

  const requestDetail = async id => {
    const seq = ++detailSeq
    state.openId = id; state.openItem = null; state.openLoading = true; state.openError = ''
    paint()
    try {
      const item = await ctx.api(`${BASE}/logs/${id}`, { signal: ctx.signal })
      if (ctx.signal.aborted || seq !== detailSeq) return
      state.openItem = item; state.openLoading = false; paint()
      const row = tbody.querySelector('.ja-detail-row')
      const wrap = tbody.closest('.ja-table-wrap')
      if (row) { wrap.scrollLeft = 0; row.scrollIntoView({ block: 'nearest', inline: 'nearest' }); wrap.scrollLeft = 0 }
    } catch (error) {
      if (ctx.signal.aborted || seq !== detailSeq) return
      state.openLoading = false; state.openError = error?.message || '审计详情读取失败。'; paint()
      const button = tbody.querySelector(`[data-action="audit-open"][data-id="${id}"]`)
      if (button) button.focus({ preventScroll: true })
    }
  }

  const closeDetail = () => {
    const previous = state.openId
    detailSeq += 1; state.openId = null; state.openItem = null; state.openLoading = false; state.openError = ''
    paint()
    const button = previous == null ? null : tbody.querySelector(`[data-action="audit-open"][data-id="${previous}"]`)
    if (button) button.focus({ preventScroll: true })
  }

  const renderDetail = item => {
    const box = h('section', 'ja-detail'); box.setAttribute('aria-label', `审计记录 #${item.id} 详情`)
    const close = h('button', 'ja-close', '收起详情'); close.type = 'button'; close.addEventListener('click', closeDetail)
    const original = auditStatusLabel(item.original_audit_status)
    const effective = auditStatusLabel(item.effective_status)
    const head = h('div', 'ja-detail-head',
      h('div', 'ja-detail-title', h('h3', '', '审计详情 ', h('span', 'ja-detail-id', `#${item.id}`)), h('p', 'ja-detail-subtitle', `${item.module_name || '未标注模块'} · ${item.action_type || '未记录动作'}${item.latest_review ? ' · 已人工复核' : ''}`)),
      close)
    const facts = h('div', 'ja-facts')
    for (const [label, value] of [
      ['操作人', `用户 #${item.operator_id ?? '—'}`], ['模块', item.module_name || '—'], ['动作', `${auditActionLabel(item.action_type)}${Object.hasOwn(AUDIT_ACTION_LABELS, item.action_type) ? `（${item.action_type}）` : ''}`], ['对象', `${item.target_table || '未指定目标'}${item.target_id != null ? ` · #${item.target_id}` : ''}`],
      ['AI 原判', original], ['当前有效结论', effective], ['主模型', item.primary_model || '—'], ['审计模型', item.audit_model || '—'], ['记录时间', auditTime(item.create_time, true)],
    ]) facts.append(h('div', 'ja-fact', h('span', 'ja-fact-label', label), h('strong', 'ja-fact-value', value)))
    const reason = h('div', 'ja-reason', h('span', 'ja-reason-label', 'AI 原始理由'), h('p', 'ja-reason-text', item.audit_reason || '未提供原始理由'))
    const evidence = h('details', 'ja-evidence-box', h('summary', '', '查看脱敏操作快照'), h('pre', 'ja-evidence', JSON.stringify(item.payload_snapshot ?? null, null, 2)))
    box.append(head, facts, reason, evidence)

    if (Array.isArray(item.reviews) && item.reviews.length) {
      const list = h('ul', 'ja-review-list')
      for (const review of item.reviews) {
        const line = h('li', 'ja-review-item',
          h('div', 'ja-review-summary', h('span', 'ja-review-time', auditTime(review.created_at, true)), statusPill(review.decision), h('span', 'ja-reviewer', `复核人 #${review.reviewer_id ?? '—'}`)),
          h('p', 'ja-review-reason', review.reason || '未填写复核依据'))
        list.append(line)
      }
      box.append(h('div', 'ja-history', h('h4', 'ja-section-title', `人工复核记录（${item.reviews.length}）`), list))
    }

    if (item.original_audit_status === 'approved' || item.original_audit_status === 'rejected') {
      const reasonInput = h('textarea'); reasonInput.rows = 3; reasonInput.maxLength = 500; reasonInput.placeholder = '请填写复核依据，例如已核验的凭据与结论'; reasonInput.setAttribute('aria-label', '复核依据')
      let reviewKey = `audit-${item.id}-${crypto.randomUUID()}`.slice(0, 64)
      let submitting = false
      const choose = async outcome => {
        if (submitting) return
        if (!reasonInput.value.trim()) { status.textContent = '请先填写复核依据。'; reasonInput.focus(); return }
        const actionText = outcome === 'approved' ? '人工复核结论为通过（不替代独立模型审批）' : '人工复核结论为驳回'
        if (!window.confirm(`确认${actionText}？原 AI 记录会保留，不会自动执行或重试业务写入。`)) return
        submitting = true; approve.disabled = true; reject.disabled = true
        try {
          const id = item.id
          await ctx.api(`${BASE}/logs/${id}/review`, { method: 'POST', body: { decision: outcome, reason: reasonInput.value.trim(), idempotency_key: reviewKey }, signal: ctx.signal })
          if (ctx.signal.aborted) return
          state.openItem = null; state.openLoading = true
          await load(state.offset, { keepOpen: true })
          await requestDetail(item.id)
          status.textContent = '人工复核已追加保存；原始 AI 结论未改写，不会自动重试或执行业务写入。'
        } catch (error) { submitting = false; approve.disabled = false; reject.disabled = false; if (!ctx.signal.aborted) status.textContent = error?.message || '人工复核提交失败，原结论未改动。' }
      }
      const approve = h('button', 'primary', '人工复核通过'); approve.type = 'button'; approve.addEventListener('click', () => choose('approved'))
      const reject = h('button', 'ja-reject-btn', '人工复核驳回'); reject.type = 'button'; reject.addEventListener('click', () => choose('rejected'))
      box.append(h('div', 'ja-review', h('h4', 'ja-section-title', '追加人工复核意见'), h('p', 'ja-review-hint', '仅原始 AI 结论已进入终态的记录可以追加。原始结论继续保留；人工意见不会自动重试或执行业务写入。'), reasonInput, h('div', 'ja-actions', approve, reject)))
    } else {
      box.append(h('p', 'ja-review-blocked', '待审、无结论、已跳过或失败记录不能由人工一键放行；请先由独立审计服务给出最终结论。'))
    }
    return box
  }

  const load = async (offset = state.offset, { keepOpen = false } = {}) => {
    state.status = filterStatus.value; state.module = moduleInput.value.trim(); state.offset = offset
    if (!keepOpen) { detailSeq += 1; state.openId = null; state.openItem = null; state.openLoading = false; state.openError = '' }
    status.textContent = '正在读取审计日志…'
    const q = new URLSearchParams({ page: String(Math.floor(offset / state.limit) + 1), page_size: String(state.limit) })
    if (state.status) q.set('status', state.status)
    if (state.module) q.set('module_name', state.module)
    try {
      const data = await ctx.api(`${BASE}/logs?${q}`, { signal: ctx.signal })
      if (!data || !Array.isArray(data.items)) throw new Error('返回格式异常')
      state.items = data.items; state.total = Number(data.total) || 0
      paint()
    } catch (error) { if (!ctx.signal.aborted) status.textContent = error?.message || '审计日志读取失败，请稍后重试。' }
  }

  const paint = () => {
    tbody.replaceChildren(); pager.replaceChildren()
    status.textContent = `共 ${state.total} 条审计尝试 · 当前显示 ${state.items.length} 条。`
    if (!state.items.length) {
      const td = h('td', 'ja-empty-cell', h('p', 'ja-empty', '没有符合条件的审计记录。')); td.colSpan = 8
      tbody.append(h('tr', '', td)); return
    }
    for (const item of state.items) {
      const open = state.openId === item.id
      const view = h('button', 'ja-view', open ? '收起' : '查看'); view.type = 'button'; view.dataset.action = 'audit-open'; view.dataset.id = String(item.id); view.setAttribute('aria-expanded', String(open)); view.setAttribute('aria-controls', `ja-detail-${item.id}`)
      view.addEventListener('click', () => {
        if (state.openId === item.id) { closeDetail(); return }
        requestDetail(item.id).then(() => {
          const button = tbody.querySelector(`[data-action="audit-open"][data-id="${item.id}"]`)
          if (button) button.focus({ preventScroll: true })
        })
      })
      const rawAction = item.action_type || '未记录'
      const targetRaw = item.target_table || '未指定目标'
      const targetTitle = auditTargetLabel(targetRaw)
      const targetMeta = targetTitle === targetRaw ? `记录 #${item.id}` : `#${item.id} · ${targetRaw}`
      const statusCell = h('div', 'ja-status-cell', statusPill(item.effective_status))
      if (item.latest_review) statusCell.append(h('span', 'ja-reviewed', '人工复核'))
      const time = h('td', 'ja-cell-time', auditTime(item.create_time)); time.title = item.create_time || ''
      const row = h('tr', `ja-row${open ? ' is-open' : ''}`,
        time,
        h('td', 'ja-cell-user', h('strong', 'ja-operator', `用户 #${item.operator_id ?? '—'}`)),
        h('td', 'ja-cell-module', h('span', 'ja-module', item.module_name || '未标注')),
        h('td', 'ja-cell-action', h('span', 'ja-action', auditActionLabel(rawAction))),
        h('td', 'ja-cell-object', h('span', 'ja-object-name', targetTitle), h('span', 'ja-object-meta', targetMeta)),
        h('td', 'ja-cell-status', statusCell),
        h('td', 'ja-cell-model', h('span', 'ja-model', item.audit_model || '—')),
        h('td', 'ja-cell-view', view))
      if (item.action_type) row.querySelector('.ja-action')?.setAttribute('title', rawAction)
      if (item.audit_model) row.querySelector('.ja-model')?.setAttribute('title', item.audit_model)
      tbody.append(row)
      if (!open) continue
      const holder = h('div', 'ja-inline-detail'); holder.id = `ja-detail-${item.id}`
      if (state.openLoading) holder.append(h('p', 'ja-inline-loading', '正在读取审计详情…'))
      else if (state.openError) holder.append(h('p', 'ja-error', state.openError))
      else if (state.openItem) holder.append(renderDetail(state.openItem))
      const td = h('td', 'ja-detail-cell', holder); td.colSpan = 8
      tbody.append(h('tr', 'ja-detail-row', td))
    }
    const prev = h('button', 'ja-page-btn', '上一页'); prev.type = 'button'; prev.disabled = state.offset <= 0; prev.addEventListener('click', () => load(Math.max(0, state.offset - state.limit)))
    const next = h('button', 'ja-page-btn', '下一页'); next.type = 'button'; next.disabled = state.offset + state.limit >= state.total; next.addEventListener('click', () => load(state.offset + state.limit))
    pager.append(prev, h('span', 'ja-page-range', `${state.offset + 1}–${state.offset + state.items.length} / ${state.total}`), next)
  }

  const query = h('button', 'primary', '查询日志'); query.type = 'button'; query.dataset.action = 'audit-query'; query.addEventListener('click', () => load(0))
  filterStatus.addEventListener('change', () => load(0)); moduleInput.addEventListener('keydown', e => { if (e.key === 'Enter') load(0) })
  const toolbar = h('div', 'ja-toolbar', h('label', '', h('span', '', '有效结论'), filterStatus), h('label', '', h('span', '', '模块名'), moduleInput), query)
  const table = h('table', 'ja-table', h('caption', 'ja-sr-only', '操作审计记录；选择“查看”在记录下方展开详情'))
  const widths = [['ja-col-time', '150px'], ['ja-col-user', '82px'], ['ja-col-module', '116px'], ['ja-col-action', '88px'], ['ja-col-object', 'auto'], ['ja-col-status', '106px'], ['ja-col-model', '140px'], ['ja-col-view', '62px']]
  const cols = h('colgroup'); for (const [name, width] of widths) { const col = h('col', name); col.style.width = width; cols.append(col) }
  table.append(cols, h('thead', '', h('tr', '', ...['时间', '用户', '模块', '动作', '对象', '结论', '审计模型', '详情'].map(label => h('th', '', label)))), tbody)
  root.replaceChildren(h('section', 'ja-console', h('div', 'ja-head', h('div', 'ja-heading', h('p', 'ja-kicker', 'M0-04 · 俊杰操作审计'), h('h2', '', '审计日志与人工复核')), status), toolbar, h('div', 'ja-table-wrap', table), pager))
  load(0)
}
