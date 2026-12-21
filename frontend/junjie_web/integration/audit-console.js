// M0-04 admin console. The backend enforces admin and append-only review.
const BASE = '/api/junjie/audit'
const V = '20261221-2'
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
const labels = { approved: '通过', rejected: '驳回', pending: '待审核', bypassed: '已跳过' }
export function auditConsole(root, ctx) {
  style()
  if (ctx.role !== 'admin') {
    root.replaceChildren(h('p', 'ja-empty', '仅管理员可查看审计日志与人工复核。'))
    return
  }
  const state = { status: '', module: '', offset: 0, limit: 30, items: [], total: 0 }
  const filterStatus = h('select'); filterStatus.dataset.action = 'audit-filter-status'
  for (const [v, label] of [['', '全部有效结论'], ['pending', '待审核'], ['approved', '通过'], ['rejected', '驳回']]) {
    const option = h('option', '', label); option.value = v; filterStatus.append(option)
  }
  const moduleInput = h('input'); moduleInput.placeholder = '模块，如 M3-05'; moduleInput.maxLength = 64
  const status = h('p', 'ja-muted', '只读查询与追加式人工复核；不改写原始 AI 结论，不自动重试或执行业务写入。')
  status.setAttribute('role', 'status')
  const list = h('div', 'ja-list')
  const detail = h('section', 'ja-detail'); detail.hidden = true
  const pager = h('div', 'ja-pager')
  const load = async (offset = state.offset) => {
    state.status = filterStatus.value; state.module = moduleInput.value.trim(); state.offset = offset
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
  const show = async id => {
    detail.hidden = false; detail.replaceChildren(h('p', 'ja-muted', '正在读取审计详情…'))
    try {
      const item = await ctx.api(`${BASE}/logs/${id}`, { signal: ctx.signal })
      if (ctx.signal.aborted) return
      const original = labels[item.original_audit_status] || item.original_audit_status
      const effective = labels[item.effective_status] || item.effective_status
      const close = h('button', '', '关闭详情'); close.type = 'button'; close.addEventListener('click', () => { detail.hidden = true })
      const meta = h('div', 'ja-detail-meta',
        h('p', '', `#${item.id} · ${item.module_name} · ${item.action_type} · ${item.target_table || ''}`),
        h('p', '', `AI 原判：${original} · 当前有效结论：${effective}`),
        h('p', 'ja-muted', `操作人 #${item.operator_id} · 主模型 ${item.primary_model || '—'} · 审计模型 ${item.audit_model || '—'} · ${item.create_time || ''}`),
        h('p', '', `原理由：${item.audit_reason || '—'}`))
      const evidence = h('pre', 'ja-evidence', JSON.stringify(item.payload_snapshot ?? null, null, 2))
      detail.replaceChildren(h('div', 'ja-detail-head', h('h3', '', '审计详情'), close), meta, evidence)
      if (Array.isArray(item.reviews) && item.reviews.length) {
        detail.append(h('h4', '', '人工复核历史（只追加；最新一条为当前有效结论）'), h('ul', '', ...item.reviews.map(x => h('li', '', `${x.created_at || ''} · 复核人 #${x.reviewer_id} · ${labels[x.decision] || x.decision} · ${x.reason}`))))
      }
      if (item.original_audit_status === 'approved' || item.original_audit_status === 'rejected') {
        const reason = h('textarea'); reason.rows = 3; reason.maxLength = 500; reason.placeholder = '请填写复核依据，例如已核验的凭据与结论'
        let reviewKey = `audit-${id}-${crypto.randomUUID()}`.slice(0, 64)
        let submitting = false
        const choose = async outcome => {
          if (submitting) return
          if (!reason.value.trim()) { status.textContent = '请先填写复核依据。'; reason.focus(); return }
          const actionText = outcome === 'approved' ? '人工复核结论为通过（不替代独立模型审批）' : '人工复核结论为驳回'
          if (!window.confirm(`确认${actionText}？原 AI 记录会保留，不会自动执行或重试业务写入。`)) return
          submitting = true; approve.disabled = true; reject.disabled = true
          try {
            await ctx.api(`${BASE}/logs/${id}/review`, { method: 'POST', body: { decision: outcome, reason: reason.value.trim(), idempotency_key: reviewKey }, signal: ctx.signal })
            if (ctx.signal.aborted) return
            status.textContent = '人工复核已追加保存；原始 AI 结论未改写，不会自动重试或执行业务写入。'
            await load(); await show(id)
          } catch (error) { submitting = false; approve.disabled = false; reject.disabled = false; if (!ctx.signal.aborted) status.textContent = error?.message || '人工复核提交失败，原结论未改动。' }
        }
        const approve = h('button', 'primary', '人工复核通过'); approve.type = 'button'; approve.addEventListener('click', () => choose('approved'))
        const reject = h('button', '', '人工复核驳回'); reject.type = 'button'; reject.addEventListener('click', () => choose('rejected'))
        detail.append(h('div', 'ja-review', h('h4', '', '追加人工复核意见（仅原始结论已终态的记录）'), reason, h('div', 'ja-actions', approve, reject)))
      } else {
        detail.append(h('p', 'ja-muted', '待审、无结论或失败记录不能由人工一键放行；请先由独立审计服务给出最终结论。'))
      }
      detail.scrollIntoView({ block: 'nearest' })
    } catch (error) { if (!ctx.signal.aborted) detail.replaceChildren(h('p', 'ja-error', error?.message || '审计详情读取失败。')) }
  }
  const paint = () => {
    list.replaceChildren(); pager.replaceChildren()
    status.textContent = `共 ${state.total} 条审计尝试 · 当前显示 ${state.items.length} 条。`
    if (!state.items.length) { list.append(h('p', 'ja-empty', '没有符合条件的审计记录。')); return }
    for (const item of state.items) {
      const btn = h('button', 'ja-row'); btn.type = 'button'; btn.dataset.action = 'audit-open'; btn.dataset.id = item.id
      btn.append(h('span', 'ja-row-main', h('strong', '', `#${item.id} · ${item.module_name}`), h('span', '', `${item.action_type} · ${item.target_table || '未指定目标'} · 操作人 #${item.operator_id}`)),
        h('span', `ja-badge ja-${item.effective_status}`, `${labels[item.effective_status] || item.effective_status}${item.latest_review ? ' · 人工复核' : ''}`),
        h('span', 'ja-row-side', `${(item.created_at || '').replace('T', ' ').slice(0, 19)} → ${item.audit_model || '无可用模型'}`))
      btn.addEventListener('click', () => show(item.id)); list.append(btn)
    }
    const prev = h('button', '', '上一页'); prev.type = 'button'; prev.disabled = state.offset <= 0; prev.addEventListener('click', () => load(Math.max(0, state.offset - state.limit)))
    const next = h('button', '', '下一页'); next.type = 'button'; next.disabled = state.offset + state.limit >= state.total; next.addEventListener('click', () => load(state.offset + state.limit))
    pager.append(prev, h('span', 'ja-muted', `${state.offset + 1}–${state.offset + state.items.length} / ${state.total}`), next)
  }
  const query = h('button', 'primary', '查询日志'); query.type = 'button'; query.dataset.action = 'audit-query'; query.addEventListener('click', () => load(0))
  filterStatus.addEventListener('change', () => load(0)); moduleInput.addEventListener('keydown', e => { if (e.key === 'Enter') load(0) })
  const toolbar = h('div', 'ja-toolbar', h('label', '', '有效结论', filterStatus), h('label', '', '模块名', moduleInput), query)
  root.replaceChildren(h('section', 'ja-console', h('p', 'ja-kicker', 'M0-04 · 俊杰操作审计'), h('h2', '', '审计日志与人工复核'), status, toolbar, list, pager), detail)
  load(0)
}
