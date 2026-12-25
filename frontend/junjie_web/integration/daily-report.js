// 员工日报：本人单框编辑 + 个人台账 + 负责人只读管理视图。浏览器只经工作台会话访问俊杰后端，不接触数据库或模型密钥。
import { ensureDailyInsightsStyle, mountManagement, mountMyLedger } from './daily-insights.js?v=20261221-closure-v2'

export const DAILY_API = '/api/junjie/daily-reports/me'
export const DAILY_STYLE_VERSION = 'jj-daily.v6-withdraw-revise'
export const DAILY_LIMITS = Object.freeze({
  raw: 4000, lines: 50, contentLine: 1000, riskLine: 500, planLine: 1000
})
export const VOICE_STREAM_MAX_SECONDS = 40
const VOICE_CHUNK_SAMPLES = 4000

/** Append only the new spoken region; the pre-recording text is never rewritten. */
export function joinVoiceText(base, transcript) {
  const previous = String(base || '')
  const spoken = String(transcript || '').trim()
  if (!spoken) return previous
  if (!previous.trim()) return spoken
  return previous + (/[\s\u3000]$/.test(previous) ? '' : '\n') + spoken
}

/**
 * Stateful linear downsampler for microphone float samples -> mono Pcm16le.
 * It keeps the interpolation tail across ScriptProcessor callbacks, so no
 * boundary click or dropped sample is introduced between packets.
 */
export function createPcmDownsampler(inputRate, outputRate = 16000) {
  if (!Number.isFinite(inputRate) || inputRate <= 0 || inputRate < outputRate) throw new Error('采样率不受支持')
  const ratio = inputRate / outputRate
  let pending = new Float32Array(0)
  let position = 0
  return {
    push(samples) {
      if (!samples?.length) return new Int16Array(0)
      const merged = new Float32Array(pending.length + samples.length)
      merged.set(pending)
      merged.set(samples, pending.length)
      const level = []
      let i = position
      while (i + 1 < merged.length) {
        const left = Math.floor(i)
        const fraction = i - left
        level.push(merged[left] * (1 - fraction) + merged[left + 1] * fraction)
        i += ratio
      }
      const drop = Math.min(Math.floor(i), Math.max(0, merged.length - 1))
      pending = merged.slice(drop)
      position = i - drop
      const pcm = new Int16Array(level.length)
      for (let n = 0; n < level.length; n++) {
        const value = Math.max(-1, Math.min(1, level[n]))
        pcm[n] = value < 0 ? Math.round(value * 32768) : Math.round(value * 32767)
      }
      return pcm
    }
  }
}

const DRAFT_KEYS = ['completed_today', 'key_progress', 'issues_and_risks', 'coordination_needed', 'tomorrow_plan']
const ANALYSIS_KEYS = ['overall', 'completed', 'risks_or_gaps', 'manager_brief', 'suggestions']
const BAD_CONTROL = /[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/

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

export function shanghaiToday(now = new Date()) {
  const parts = Object.fromEntries(new Intl.DateTimeFormat('en-US', {
    timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit'
  }).formatToParts(now).map(part => [part.type, part.value]))
  return `${parts.year}-${parts.month}-${parts.day}`
}

export function isIsoDate(value) {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false
  const parsed = new Date(value + 'T00:00:00Z')
  return Number.isFinite(parsed.getTime()) && parsed.toISOString().slice(0, 10) === value
}

export function validateDailyDate(value, today = shanghaiToday()) {
  if (!isIsoDate(value)) return '请选择有效的日报日期。'
  if (value > today) return '不能填写未来日期的日报，请选择今天或过去的日期。'
  return null
}

/** 仅本人今天已提交的日报可撤回；后端还会按业务时区、归属和修订版本二次校验。 */
export function canWithdrawReport(report, today = shanghaiToday()) {
  return report?.status === 'submitted' && report?.report_date === today
}

export function splitDailyLines(value) {
  return String(value ?? '').replace(/\r\n?/g, '\n').split('\n').map(line => line.trim()).filter(Boolean)
}

// 单框原文是本人自由填写的事实来源：只做长度、控制字符与空白校验，不按行分栏、不替员工补写。
export function buildSingleDailyPayload(rawText) {
  if (typeof rawText !== 'string') return { ok: false, field: '日报原文', key: 'raw_text', error: '日报原文必须是文本。' }
  const text = rawText.replace(/\r\n?/g, '\n').trim()
  if (!text) return { ok: false, field: '日报原文', key: 'raw_text', error: '请先在日报框里输入或转写今天的日报。' }
  if ([...text].length > DAILY_LIMITS.raw) return { ok: false, field: '日报原文', key: 'raw_text', error: `日报原文不能超过 ${DAILY_LIMITS.raw} 字。` }
  if (BAD_CONTROL.test(text)) return { ok: false, field: '日报原文', key: 'raw_text', error: '日报原文含有不可见的控制字符，请删除后重试。' }
  return { ok: true, payload: { raw_text: text } }
}

function validDraft(draft) {
  return !!draft && typeof draft === 'object' && !Array.isArray(draft) && DRAFT_KEYS.every(key =>
    Array.isArray(draft[key]) && draft[key].every(item => typeof item === 'string')) &&
    Object.keys(draft).length === DRAFT_KEYS.length
}

// 仅当本人点击“采用”时，才把 AI 五类建议和原文一起随草稿保存；原文不会被建议替换。
export function buildStructuredDailyPayload(rawText, draft) {
  const raw = buildSingleDailyPayload(rawText)
  if (!raw.ok) return raw
  if (!validDraft(draft)) return { ok: false, field: 'AI 整理建议', key: 'raw_text', error: 'AI 整理建议格式不合格，未采用；原文未改动。' }
  const sections = {}
  for (const key of DRAFT_KEYS) {
    sections[key] = draft[key].map(item => item.trim()).filter(Boolean)
    if (sections[key].length > 12 || sections[key].some(item => [...item].length > 800 || BAD_CONTROL.test(item))) {
      return { ok: false, field: 'AI 整理建议', key: 'raw_text', error: 'AI 整理建议过长或含不可见字符，未采用；可重试或直接保存原文。' }
    }
  }
  if (!sections.completed_today.length) return { ok: false, field: 'AI 整理建议', key: 'raw_text', error: 'AI 没有提取到已完成事项，未采用；可重试或直接保存原文。' }
  return { ok: true, payload: { raw_text: raw.payload.raw_text, structured_sections: sections } }
}

// 旧三栏格式保留给历史记录与台账兼容；新填写页只使用下面的 raw_text。
export function buildDailyPayload({ content = '', risks = '', next_plan = '' } = {}) {
  const parseField = (raw, label, { required, maxChars }) => {
    if (typeof raw !== 'string') return { ok: false, field: label, error: `${label}必须是文本。` }
    const text = raw.replace(/\r\n?/g, '\n').trim()
    if ([...text].length > DAILY_LIMITS.raw) return { ok: false, field: label, error: `${label}不能超过 ${DAILY_LIMITS.raw} 字。` }
    if (BAD_CONTROL.test(text)) return { ok: false, field: label, error: `${label}含有不可见的控制字符，请删除后重试。` }
    const lines = splitDailyLines(text)
    if (required && !lines.length) return { ok: false, field: label, error: `请填写${label}。` }
    if (lines.length > DAILY_LIMITS.lines) return { ok: false, field: label, error: `${label}最多填写 ${DAILY_LIMITS.lines} 条，每行一条。` }
    if (lines.some(line => [...line].length > maxChars)) return { ok: false, field: label, error: `${label}每条不能超过 ${maxChars} 字，请拆分或精简。` }
    return { ok: true, raw: text, lines, value: lines.join('\n') }
  }
  const today = parseField(content, '今日完成的工作', { required: true, maxChars: DAILY_LIMITS.contentLine })
  if (!today.ok) return { ...today, key: 'content' }
  const risk = parseField(risks, '问题与风险', { required: false, maxChars: DAILY_LIMITS.riskLine })
  if (!risk.ok) return { ...risk, key: 'risks' }
  const plan = parseField(next_plan, '明日计划', { required: false, maxChars: DAILY_LIMITS.planLine })
  if (!plan.ok) return { ...plan, key: 'next_plan' }
  return { ok: true, payload: { content: today.value, risks: risk.value, next_plan: plan.value } }
}

export function dailyEditorValues(report) {
  if (!report) return { content: '', risks: '', next_plan: '' }
  return {
    content: String(report.completed_today ?? ''),
    risks: String(report.risks_text ?? ''),
    next_plan: String(report.tomorrow_plan ?? '')
  }
}

export function singleEditorValue(report) {
  if (!report) return ''
  if (typeof report.raw_text === 'string') return report.raw_text
  const legacy = dailyEditorValues(report)
  return [legacy.content, legacy.risks, legacy.next_plan].filter(Boolean).join('\n')
}

export function aiPreviewRows(draft, transcript = '') {
  return [
    ['strong', '', 'AI 草稿建议 · 尚未保存'],
    transcript ? ['p', 'jd-muted', `口述原文：${transcript}`] : null,
    ['p', '', `关键进展建议：${(draft.key_progress || []).join('；') || '无'}`],
    ['p', '', `需协调事项建议：${(draft.coordination_needed || []).join('；') || '无'}`]
  ].filter(Boolean)
}

export function validAnalysis(analysis) {
  return !!(analysis && typeof analysis === 'object' && !Array.isArray(analysis) &&
    Object.keys(analysis).length === ANALYSIS_KEYS.length && ANALYSIS_KEYS.every(key => Object.hasOwn(analysis, key)) &&
    typeof analysis.overall === 'string' && analysis.overall.trim() && typeof analysis.manager_brief === 'string' && analysis.manager_brief.trim() &&
    ['completed', 'risks_or_gaps', 'suggestions'].every(key => Array.isArray(analysis[key]) && analysis[key].every(item => typeof item === 'string' && item.trim())))
}

// The renderer reads a nested view. Keep that contract in one tested helper so a
// valid server response cannot be spread into the wrong shape and fail to paint.
export function buildAnalysisView(result) {
  if (!result || typeof result !== 'object' || !validAnalysis(result.analysis)) return null
  return {
    analysis: result.analysis,
    workflow_run_id: typeof result.workflow_run_id === 'string' ? result.workflow_run_id : '',
    persisted: false,
    formal: false
  }
}

export function ensureDailyStyle(documentRef = globalThis.document) {
  if (!documentRef?.head || documentRef.querySelector('link[data-jj-daily-style]')) return
  const link = documentRef.createElement('link')
  link.rel = 'stylesheet'
  link.href = `/api/junjie/ui/integration/daily-report.css?v=${encodeURIComponent(DAILY_STYLE_VERSION)}`
  link.dataset.jjDailyStyle = DAILY_STYLE_VERSION
  documentRef.head.append(link)
}

function failureMessage(error, action = 'save') {
  if (error?.status === 409) {
    return action === 'withdraw'
      ? '该日报状态已变化，或已超出“仅今天提交可撤回”的范围。请重新载入核对后再操作。'
      : '该日期的日报已被其他页面更新或提交。请重新载入后再修改。'
  }
  if (error?.status === 422) return '内容未通过服务端校验，请检查原文长度与格式后重试。'
  if (error?.status === 403) return '当前账号不能操作员工本人日报。'
  if (error?.status === 401) return error.message || '登录已失效，请重新登录后重试。'
  if (error?.status >= 500 || error?.status === 502) {
    const verb = action === 'submit' ? '提交' : action === 'withdraw' ? '撤回' : '保存'
    return `服务暂时没有确认${verb}结果。请重新载入该日期核实状态后再操作，避免重复提交。`
  }
  return error?.message || '操作未完成，请稍后重试。'
}

export function dailyReports(root, ctx) {
  ensureDailyStyle()
  ensureDailyInsightsStyle()
  const today = shanghaiToday()
  const requested = typeof ctx.requested === 'string' && validateDailyDate(ctx.requested, today) === null
    ? ctx.requested : today
  const state = {
    date: requested, record: undefined, loadError: null, dirty: false, saving: false,
    notice: null, ai: null, aiAnalysis: null, aiStatus: null, structured: null,
    history: [], historyTotal: 0, historyLoading: true, historyError: null,
    tab: 'mine', scope: undefined, scopeError: null
  }
  let insightCleanup = null
  let loadSeq = 0
  let historySeq = 0
  let controls = []
  let dateControl = null
  let fields = {}
  let counterNodes = {}
  let historyBody = null
  let noticeNode = null
  let dirtyNode = null
  let saveButton = null
  let previewButton = null
  let withdrawButton = null
  let tabBar = null
  let aiRegion = null
  let aiButtons = {}
  let voice = null
  let aiBusy = false

  async function loadScope() {
    try {
      const data = await ctx.api('/api/junjie/daily-reports/manage/scope', { signal: ctx.signal })
      if (ctx.signal.aborted) return
      if (!data || typeof data.can_manage !== 'boolean') throw new Error('管理范围返回格式异常。')
      state.scope = data
      state.scopeError = null
    } catch (error) {
      if (ctx.signal.aborted) return
      state.scope = state.scope || null
      state.scopeError = error?.message || '读取管理范围失败。'
    }
    paintTabs()
  }

  function switchTab(tab) {
    if (tab === state.tab || aiBusy) return
    if (tab === 'manage' && !state.scope?.can_manage) return
    if (state.tab === 'mine' && state.dirty && !window.confirm('当前日报有尚未保存的修改，切换页签会丢失这些修改。是否继续？')) return
    state.tab = tab
    if (state.tab !== 'mine') state.dirty = false
    render()
  }

  function openOriginalFromInsight(day) {
    if (!validateDailyDate(day, today)) {
      state.tab = 'mine'
      render()
      if (day !== state.date) loadRecord(day)
    }
  }

  function paintTabs() {
    if (!tabBar) return
    tabBar.replaceChildren()
    for (const [key, label] of [['mine', '我的日报'], ['ledger', '个人台账'], ...(state.scope?.can_manage ? [['manage', '管理日报']] : [])]) {
      const control = button(label, () => switchTab(key), `daily-tab-${key}`, 'jd-insight-tab')
      control.setAttribute('role', 'tab')
      control.setAttribute('aria-selected', String(state.tab === key))
      control.dataset.tab = key
      tabBar.append(control)
    }
    if (state.scope?.can_manage) {
      const demo = (() => { try { return localStorage.getItem('junjie.workbench.fullDemo') === '1' } catch { return false } })()
      tabBar.append(h('span', 'jdi-tab-note', demo
        ? `${state.scope.is_admin ? '管理员全公司范围' : '负责人负责的启用部门'} · 全量演示的模拟数据，仅在当前页面内存中浏览`
        : `${state.scope.is_admin ? '管理员全公司范围' : '负责人仅本人明确负责的启用部门'} · 仅后端授权后可读`))
    }
    else if (state.scopeError) tabBar.append(button('重试读取管理范围', loadScope, 'daily-scope-retry', 'jd-link-btn'))
    else tabBar.append(h('span', 'jdi-tab-note', '个人台账只统计本人；未被指定为部门负责人时无管理日报'))
  }

  function showNotice(kind, text, { reload = false } = {}) {
    state.notice = { kind, text, persistent: reload }
    if (!noticeNode) return
    noticeNode.hidden = false
    noticeNode.className = `jd-notice is-${kind}`
    noticeNode.setAttribute('role', kind === 'error' ? 'alert' : 'status')
    noticeNode.replaceChildren(h('span', '', text))
    if (reload) noticeNode.append(button('重新载入该日期', () => reloadDate(), 'daily-reload', 'jd-link-btn'))
  }

  function clearNotice() {
    state.notice = null
    if (noticeNode) {
      noticeNode.hidden = true
      noticeNode.replaceChildren()
    }
  }

  function submitted() { return state.record?.status === 'submitted' }

  function paintDirty() {
    if (!dirtyNode) return
    dirtyNode.textContent = state.dirty ? '有未保存的修改' : submitted() ? '已提交 · 只读' : state.record?.status === 'draft' ? '内容已保存' : '尚未填写'
    dirtyNode.classList.toggle('is-dirty', state.dirty)
  }

  function updateCounter(key) {
    const area = fields[key]
    const node = counterNodes[key]
    if (!area || !node) return
    node.textContent = `${[...area.value].length} / ${DAILY_LIMITS.raw} 字`
  }

  function syncAiControls() {
    const area = fields.raw_text
    const recording = Boolean(voice && !voice.stopping && !voice.finished)
    const finishing = Boolean(voice && voice.stopping && !voice.finished)
    const unavailable = !navigator.mediaDevices?.getUserMedia || !(globalThis.AudioContext || globalThis.webkitAudioContext)
    if (aiButtons.voice) {
      aiButtons.voice.disabled = state.saving || submitted() || unavailable || (aiBusy && !recording)
      aiButtons.voice.textContent = recording ? '停止录音并转文字' : finishing ? '正在收尾转写…' : '开始录音转文字'
      aiButtons.voice.setAttribute('aria-pressed', String(recording))
    }
    if (aiButtons.organize) aiButtons.organize.disabled = state.saving || submitted() || aiBusy || !area
    if (aiButtons.analyze) aiButtons.analyze.disabled = state.saving || aiBusy || !area
    if (aiButtons.adopt) aiButtons.adopt.disabled = state.saving || aiBusy
    if (aiButtons.revert) aiButtons.revert.disabled = state.saving || aiBusy
    if (withdrawButton) withdrawButton.disabled = state.saving || aiBusy
    if (area && !submitted()) area.readOnly = Boolean(voice && !voice.finished)
  }

  function setBusy(busy, label = '') {
    if (!controls.length) return
    if (busy) {
      for (const control of controls) control.disabled = true
      if (saveButton && label) saveButton.textContent = label
      syncAiControls()
      return
    }
    for (const control of controls) control.disabled = false
    for (const area of Object.values(fields)) area.disabled = submitted()
    if (saveButton) saveButton.textContent = '保存草稿'
    if (previewButton) previewButton.textContent = '预览并提交'
    syncAiControls()
  }

  function readValues() { return { raw_text: fields.raw_text?.value ?? '' } }

  function currentPayload() {
    const text = fields.raw_text?.value ?? ''
    if (state.structured && state.structured.source === text.trim()) return { ok: true, payload: state.structured.payload }
    return buildSingleDailyPayload(text)
  }

  function focusField(key) {
    const target = fields[key || 'raw_text']
    if (target) target.focus()
  }

  function dateLabel(value) {
    if (value === today) return `${value}（今天）`
    return value
  }

  function paintHistory() {
    if (!historyBody) return
    if (state.historyLoading) { historyBody.replaceChildren(h('p', 'jd-state', '正在读取我的历史日报…')); return }
    if (state.historyError) {
      historyBody.replaceChildren(h('p', 'jd-error', state.historyError), button('重试读取记录', () => refreshHistory(), 'daily-history-retry'))
      return
    }
    if (!state.history.length) { historyBody.replaceChildren(h('p', 'jd-state', '还没有历史日报。保存第一份草稿后，会出现在这里。')); return }
    const list = h('div', 'jd-history-list')
    for (const item of state.history) {
      const active = item.report_date === state.date
      const isSubmitted = item.status === 'submitted'
      const excerpt = splitDailyLines(item.raw_text || '')[0] || (Array.isArray(item.key_progress) ? item.key_progress : []).slice(0, 1).join('；')
        || String(item.completed_today || '').split('\n')[0] || '尚无完成事项'
      const row = h('button', `jd-history-item${active ? ' is-active' : ''}`,
        h('span', 'jd-history-top', h('strong', '', dateLabel(String(item.report_date || ''))),
          h('span', `jd-pill ${isSubmitted ? 'is-submitted' : 'is-draft'}`, isSubmitted ? '已提交' : '草稿')),
        h('span', 'jd-history-excerpt', excerpt),
        h('span', 'jd-history-time', `${isSubmitted ? '提交于' : '保存于'} ${String(isSubmitted ? item.submitted_at || item.updated_at : item.updated_at || '').replace('T', ' ').slice(0, 16)}`))
      row.type = 'button'
      row.dataset.action = 'daily-history-open'
      row.dataset.date = item.report_date
      if (active) row.setAttribute('aria-current', 'true')
      row.addEventListener('click', () => openHistory(item.report_date))
      list.append(row)
    }
    historyBody.replaceChildren(list)
    if (state.historyTotal > state.history.length) historyBody.append(h('p', 'jd-muted', `共 ${state.historyTotal} 条，当前显示最近 ${state.history.length} 条。`))
    else historyBody.append(h('p', 'jd-muted', `共 ${state.historyTotal} 条，仅显示当前账号自己的日报。`))
  }

  async function refreshHistory() {
    const seq = ++historySeq
    state.historyLoading = true
    state.historyError = null
    paintHistory()
    try {
      const data = await ctx.api(`${DAILY_API}?limit=${DAILY_LIMITS.lines}&offset=0`, { signal: ctx.signal })
      if (ctx.signal.aborted || seq !== historySeq) return
      if (!data || !Array.isArray(data.items)) throw new Error('日报记录列表格式异常。')
      state.history = data.items
      state.historyTotal = Number(data.total) || 0
      state.historyLoading = false
      paintHistory()
    } catch (error) {
      if (ctx.signal.aborted || seq !== historySeq) return
      state.historyLoading = false
      state.historyError = error?.status === 403 ? '当前账号不能查看员工本人日报。' : `读取历史日报失败：${error?.message || '请稍后重试。'}`
      paintHistory()
    }
  }

  async function loadRecord(day) {
    const seq = ++loadSeq
    state.date = day
    state.record = undefined
    state.loadError = null
    state.dirty = false
    state.saving = false
    state.notice = null
    state.ai = null
    state.aiAnalysis = null
    state.aiStatus = null
    state.structured = null
    stopMicrophone()
    aiBusy = false
    render()
    try {
      const data = await ctx.api(`${DAILY_API}/${encodeURIComponent(day)}`, { signal: ctx.signal })
      if (ctx.signal.aborted || seq !== loadSeq) return
      if (!data || (data.report !== null && (typeof data.report !== 'object' || Array.isArray(data.report)))) throw new Error('日报详情格式异常。')
      state.record = data.report || null
      render()
    } catch (error) {
      if (ctx.signal.aborted || seq !== loadSeq) return
      state.loadError = error?.status === 403 ? '当前账号不能读取员工本人日报。' : error?.message || '读取该日期的日报失败。'
      render()
    }
  }

  function reloadDate() {
    if (state.saving || aiBusy) return
    loadRecord(state.date)
  }

  function openHistory(day) {
    if (state.saving || aiBusy) return
    if (day === state.date) return
    if (state.dirty && !window.confirm('当前日期有尚未保存的修改，切换日期会丢失这些修改。是否继续？')) return
    loadRecord(day)
  }

  function stopMicrophone() {
    const current = voice
    if (current) disposeVoice(current, true)
    voice = null
  }

  function setAiStatus(text, kind = 'info') {
    state.aiStatus = text ? { text, kind } : null
    paintAiRegion()
  }

  function analysisSection(title, content, attr) {
    const section = h('section', 'jd-ai-subsection')
    section.dataset.analysisSection = attr
    section.append(h('h4', '', title))
    if (Array.isArray(content)) {
      if (!content.length) section.append(h('p', 'jd-muted', '本次结果没有列出这一项，不代表实际不存在；可结合原文判断。'))
      else section.append(h('ul', '', ...content.map(item => h('li', '', item))))
    } else section.append(h('p', '', content))
    return section
  }

  function paintAiRegion() {
    if (!aiRegion) return
    const children = []
    if (state.aiStatus) {
      const status = h('p', `jd-ai-status is-${state.aiStatus.kind}`, state.aiStatus.text)
      status.setAttribute('role', state.aiStatus.kind === 'error' ? 'alert' : 'status')
      children.push(status)
    }
    if (state.ai) {
      const { draft } = state.ai
      const adopted = !!state.structured
      const card = h('section', 'jd-ai-result jd-ai-draft')
      card.dataset.aiResult = 'true'
      card.append(
        h('div', 'jd-ai-result-head', h('h3', '', 'AI 整理建议 · 待确认'),
          h('span', `jd-ai-badge${adopted ? ' is-adopted' : ''}`, adopted ? '已采用 · 随草稿保存' : '尚未采用')),
        h('p', 'jd-ai-result-lead', 'AI 只从上方原文提取，不替换原文，不替你保存或提交。请逐项核对后再决定是否采用为结构化草稿。'))
      const labels = [['completed_today', '已完成事项'], ['key_progress', '关键进展'], ['issues_and_risks', '问题与风险'], ['coordination_needed', '需协调事项'], ['tomorrow_plan', '明日计划']]
      const grid = h('div', 'jd-ai-draft-grid')
      for (const [key, label] of labels) {
        const items = draft[key].map(item => item.trim()).filter(Boolean)
        const block = h('section', 'jd-ai-draft-block')
        block.dataset.draftSection = key
        block.append(h('h4', '', label))
        if (!items.length) block.append(h('p', 'jd-muted', '原文未提到'))
        else block.append(h('ul', '', ...items.map(item => h('li', '', item))))
        grid.append(block)
      }
      card.append(grid)
      const actions = h('div', 'jd-ai-result-actions')
      if (adopted) {
        aiButtons.revert = button('改为仅保存原文', revertStructured, 'daily-ai-clear-structure', 'jd-link-btn')
        actions.append(aiButtons.revert, h('span', 'jd-muted', '当前提交会同时保存原文和以上五类结构；尚未保存或提交。'))
      } else {
        aiButtons.adopt = button('采用为结构化草稿', adoptStructured, 'daily-ai-apply-structure', 'primary')
        actions.append(aiButtons.adopt, h('span', 'jd-muted', '不点采用则只保存上方原文。采用只影响后续保存/提交，不会自动提交。'))
      }
      card.append(actions)
      children.push(card)
    }
    if (state.aiAnalysis) {
      const { analysis, workflow_run_id: runId } = state.aiAnalysis
      const card = h('section', 'jd-ai-result jd-analysis')
      card.dataset.aiAnalysis = 'true'
      card.append(
        h('div', 'jd-ai-result-head', h('h3', '', 'AI 分析 · 基于当前日报原文'), h('span', 'jd-ai-badge', '非正式参考 · 未保存')),
        h('p', 'jd-ai-result-lead', '以下由 AI 依据上方文字生成，仅供你本人核对，不是评分或正式结论，不会自动发送给管理者。'))
      card.append(
        analysisSection('这份日报写得怎么样', analysis.overall, 'overall'),
        analysisSection('原文明确提到的完成事项', analysis.completed, 'completed'),
        analysisSection('可能的风险、遗漏或待补充信息', analysis.risks_or_gaps, 'risks_or_gaps'),
        analysisSection('可参考的补充建议', analysis.suggestions, 'suggestions'))
      const brief = analysisSection('给管理者的提炼（只在此展示，未发送）', analysis.manager_brief, 'manager_brief')
      brief.classList.add('jd-ai-manager')
      card.append(brief, h('p', 'jd-ai-disclaimer', 'AI 分析可能有误漏；未核实的信息请以原文与实际情况为准。本次分析不会自动改写、保存、提交日报，也不会生成通知或绩效结论。'))
      if (runId) card.append(h('p', 'jd-ai-run', `模型工作流运行编号：${runId}`))
      children.push(card)
    }
    aiRegion.replaceChildren(...children)
    aiRegion.hidden = !children.length
    syncAiControls()
  }

  function clearAiSuggestions() {
    state.ai = null
    state.aiAnalysis = null
    state.aiStatus = null
    state.structured = null
    paintAiRegion()
  }

  async function organizeDraft() {
    if (aiBusy || state.saving || submitted()) return
    const text = readValues().raw_text.trim()
    if (!text) { setAiStatus('请先在日报框里输入文字，或使用录音转文字，再让 AI 整理结构。', 'error'); focusField('raw_text'); return }
    if ([...text].length > DAILY_LIMITS.raw) { setAiStatus(`日报原文不能超过 ${DAILY_LIMITS.raw} 字，请精简后再整理。`, 'error'); focusField('raw_text'); return }
    clearNotice()
    aiBusy = true
    state.ai = null
    state.structured = null
    setAiStatus('正在由 AI 整理为五类待确认建议，不会改动原文，也不会自动保存…', 'info')
    try {
      const result = await ctx.api('/api/junjie/daily-reports/me/ai-draft', {
        method: 'POST', body: { text, report_date: state.date }, signal: ctx.signal
      })
      if (ctx.signal.aborted) return
      if (readValues().raw_text.trim() !== text) { state.aiStatus = null; paintAiRegion(); return }
      if (!validDraft(result?.draft)) throw new Error('AI 整理返回格式异常，未生成可用建议；原文未改动，也尚未保存。')
      state.ai = { draft: result.draft, workflow_run_id: result.workflow_run_id || '' }
      setAiStatus('AI 已拆出五类建议，尚未采用、尚未保存；请先核对，也可不采用而直接保存原文。', 'info')
    } catch (error) {
      if (!ctx.signal.aborted) setAiStatus(error?.message || 'AI 整理暂时不可用，原文未改动，也尚未保存。', 'error')
    } finally {
      aiBusy = false
      syncAiControls()
    }
  }

  function adoptStructured() {
    if (!state.ai || aiBusy || state.saving || submitted()) return
    const text = readValues().raw_text
    const built = buildStructuredDailyPayload(text, state.ai.draft)
    if (!built.ok) { setAiStatus(built.error, 'error'); return }
    state.structured = { payload: built.payload, source: text.trim(), draft: state.ai.draft }
    state.dirty = true
    paintDirty()
    setAiStatus('已采用为结构化草稿，尚未保存或提交；原文保持不变。可在“预览并提交”里核对原文与五类结构，也可改为仅保存原文。', 'success')
  }

  function revertStructured() {
    if (aiBusy || state.saving || submitted()) return
    state.structured = null
    setAiStatus('已改为仅保存原文；以下 AI 建议仍可查看，但不会写入或随日报提交。', 'info')
  }

  async function analyzeReport() {
    if (aiBusy || state.saving) return
    const text = readValues().raw_text.trim()
    if (!text) { setAiStatus('请先在日报框里输入文字，或使用录音转文字，再生成 AI 分析。', 'error'); focusField('raw_text'); return }
    if ([...text].length > DAILY_LIMITS.raw) { setAiStatus(`日报原文不能超过 ${DAILY_LIMITS.raw} 字，请精简后再分析。`, 'error'); focusField('raw_text'); return }
    clearNotice()
    aiBusy = true
    state.aiAnalysis = null
    setAiStatus('正在让 AI 分析这份日报的文字，仅用于本人核对；不会修改、保存或提交日报…', 'info')
    try {
      const result = await ctx.api('/api/junjie/daily-reports/me/ai-analyze', {
        method: 'POST', body: { text, report_date: state.date }, signal: ctx.signal
      })
      if (ctx.signal.aborted) return
      if (readValues().raw_text.trim() !== text) { state.aiAnalysis = null; setAiStatus(null); return }
      const view = buildAnalysisView(result)
      if (!view) throw new Error('AI 分析返回格式异常，本次结果未展示；日报原文与保存状态均未改变。')
      state.aiAnalysis = view
      setAiStatus('AI 分析已完成，仅供核对、未保存；它不会自动提交日报、生成通知或向管理者发送。', 'success')
    } catch (error) {
      state.aiAnalysis = null
      if (!ctx.signal.aborted) setAiStatus(error?.message || 'AI 分析暂时不可用或结果未通过校验，本次未展示；原文与保存状态均未改变。', 'error')
    } finally {
      aiBusy = false
      syncAiControls()
    }
  }

  function closeVoiceCapture(v) {
    if (!v || v.captureClosed) return
    v.captureClosed = true
    try {
      if (v.processor) { v.processor.onaudioprocess = null; v.processor.disconnect() }
    } catch { /* already disconnected */ }
    try { v.source?.disconnect() } catch { /* already disconnected */ }
    try { v.sink?.disconnect() } catch { /* already disconnected */ }
    try { if (v.stream) for (const track of v.stream.getTracks()) track.stop() } catch { /* already stopped */ }
    try { if (v.audioCtx) Promise.resolve(v.audioCtx.close()).catch(() => {}) } catch { /* already closed */ }
  }

  function disposeVoice(v, cancelSession = true) {
    if (!v || v.finished) { if (voice === v) voice = null; return }
    v.finished = true
    if (v.maxTimer) clearTimeout(v.maxTimer)
    v.maxTimer = null
    closeVoiceCapture(v)
    v.pending = []
    v.pendingSamples = 0
    if (voice === v) voice = null
    if (cancelSession && v.sessionId && !v.cancelled) {
      v.cancelled = true
      Promise.resolve(ctx.api(`/api/junjie/daily-reports/me/ai/stream/${encodeURIComponent(v.sessionId)}/cancel`, {
        method: 'POST', body: {}, signal: ctx.signal
      })).catch(() => {})
    }
  }

  function updateVoiceRegion(v, transcript) {
    if (voice !== v || v.finished) return
    const area = fields.raw_text
    if (!area) throw new Error('日报框尚未就绪，本次转写未写入；请稍后重新录音或直接输入文字。')
    const joined = joinVoiceText(v.baseValue, transcript)
    if ([...joined].length > DAILY_LIMITS.raw) {
      throw new Error(`语音转写后总字数将超过 ${DAILY_LIMITS.raw} 字，本次已停止；请删减原文或分段填写后重新录音。原有文字未丢失。`)
    }
    if (area.value === joined) return
    area.value = joined
    updateCounter('raw_text')
    if (!state.dirty) { state.dirty = true; paintDirty() }
  }

  function voiceFailed(v, error) {
    if (voice !== v) return
    disposeVoice(v, true)
    aiBusy = false
    syncAiControls()
    if (!ctx.signal.aborted) setAiStatus(error?.message || '本机实时转写暂时中断，已保留目前文字；可核对后继续手工输入、保存或重新录音。', 'error')
  }

  function finalizeVoice(v) {
    if (!v || voice !== v || v.finished || v.finalizing || !v.stopping || !v.captureClosed || v.pendingSamples !== 0) return
    v.finalizing = true
    void (async () => {
      try {
        const result = await ctx.api(`/api/junjie/daily-reports/me/ai/stream/${encodeURIComponent(v.sessionId)}/finish`, {
          method: 'POST', body: {}, signal: ctx.signal
        })
        if (voice !== v || v.finished) return
        const text = typeof result?.text === 'string' ? result.text.trim() : ''
        if (!text) throw new Error('未收到完整转写文字；已显示的内容仍保留，可核对后手工修改、保存或重新录音。')
        updateVoiceRegion(v, text)
        if (v.maxTimer) clearTimeout(v.maxTimer)
        v.finished = true
        voice = null
        aiBusy = false
        if (!state.notice?.persistent) clearNotice()
        setAiStatus('实时转写已收尾，最后一段已补全到上面的日报框；音频已清除，文字尚未保存或提交。请核对或手工修改，再选择保存草稿或预览提交。', 'success')
        paintDirty()
        updateCounter('raw_text')
        syncAiControls()
      } catch (error) {
        if (voice === v) voiceFailed(v, error)
      }
    })()
  }

  function pumpVoice(token) {
    const v = voice
    if (!v || v.token !== token || v.finished || v.finalizing || v.pumping || v.pendingSamples <= 0) return
    if (!v.stopping && v.pendingSamples < VOICE_CHUNK_SAMPLES) return
    v.pumping = true
    void (async () => {
      try {
        while (voice === v && !v.finished && !v.finalizing && v.pendingSamples > 0 && (v.stopping || v.pendingSamples >= VOICE_CHUNK_SAMPLES)) {
          const pieces = v.pending
          const total = v.pendingSamples
          const chunk = new Int16Array(total)
          let offset = 0
          for (const piece of pieces) { chunk.set(piece, offset); offset += piece.length }
          v.pending = []
          v.pendingSamples = 0
          const result = await ctx.api(`/api/junjie/daily-reports/me/ai/stream/${encodeURIComponent(v.sessionId)}/chunk`, {
            method: 'POST', body: chunk, signal: ctx.signal
          })
          if (voice !== v || v.finished || v.finalizing) return
          const text = typeof result?.transcript === 'string' ? result.transcript.trim() : ''
          if (text) {
            updateVoiceRegion(v, text)
            if (!v.receivedText) {
              v.receivedText = true
              setAiStatus('正在本机实时听写…文字已先放进上面的同一个框，停止后还会补全最后一句。不会保存音频、自动保存或提交。', 'info')
            }
          }
        }
      } catch (error) {
        if (voice === v) voiceFailed(v, error)
        return
      } finally {
        v.pumping = false
      }
      if (voice !== v || v.finished || v.finalizing) return
      if (v.stopping && v.captureClosed && v.pendingSamples === 0) finalizeVoice(v)
      else if (v.pendingSamples >= VOICE_CHUNK_SAMPLES || (v.stopping && v.pendingSamples > 0)) pumpVoice(v.token)
    })()
  }

  async function stopVoice(automatic = false) {
    const v = voice
    if (!v || v.stopping || v.finished) return
    v.stopping = true
    syncAiControls()
    setAiStatus(automatic
      ? `已到本次实时转写上限（约 ${VOICE_STREAM_MAX_SECONDS} 秒），正在自动收尾并补全最后一段，请稍候…`
      : '正在结束录音并补全整段的最后一段，请稍候；已经出现的文字会先保留…', 'info')
    // Keep capturing briefly so a final syllable already in the input callback
    // is not cut off at the click boundary. No audio outlives this session.
    await new Promise(resolve => setTimeout(resolve, 150))
    if (voice !== v || v.finished) return
    closeVoiceCapture(v)
    if (v.pendingSamples === 0 && !v.pumping) finalizeVoice(v)
    else pumpVoice(v.token)
  }

  async function voiceButtonHandler() {
    if (voice && !voice.stopping && !voice.finished) { await stopVoice(false); return }
    if (voice || aiBusy || state.saving || submitted()) return
    const AudioCtor = globalThis.AudioContext || globalThis.webkitAudioContext
    if (!navigator.mediaDevices?.getUserMedia || typeof AudioCtor === 'undefined') {
      setAiStatus('当前浏览器不支持页内流式录音，请直接在日报框里输入文字。', 'error')
      return
    }
    const area = fields.raw_text
    if (!area) return
    if ([...area.value].length >= DAILY_LIMITS.raw) {
      setAiStatus(`日报框已接近 ${DAILY_LIMITS.raw} 字上限，请先删减或保存，再录音追加；不会截断或丢失已有文字。`, 'error')
      focusField('raw_text')
      return
    }
    const requestedDate = state.date
    const baseValue = area.value
    const token = `voice-${Date.now()}-${Math.random().toString(16).slice(2)}`
    aiBusy = true
    syncAiControls()
    setAiStatus('正在准备本机实时听写，请允许使用麦克风…', 'info')
    let stream = null
    let audioCtx = null
    let session = null
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: { ideal: 1 }, echoCancellation: true, noiseSuppression: true, autoGainControl: true }
      })
      if (ctx.signal.aborted || state.date !== requestedDate) {
        for (const track of stream.getTracks()) track.stop()
        aiBusy = false; syncAiControls(); return
      }
      session = await ctx.api('/api/junjie/daily-reports/me/ai/stream/start', {
        method: 'POST', body: { report_date: requestedDate }, signal: ctx.signal
      })
      if (!session?.session_id || typeof session.session_id !== 'string') throw new Error('实时转写服务未返回可用会话，请稍后重试或直接用文字输入。')
      if (ctx.signal.aborted || state.date !== requestedDate) {
        for (const track of stream.getTracks()) track.stop()
        Promise.resolve(ctx.api(`/api/junjie/daily-reports/me/ai/stream/${encodeURIComponent(session.session_id)}/cancel`, { method: 'POST', body: {}, signal: ctx.signal })).catch(() => {})
        aiBusy = false; syncAiControls(); return
      }
      audioCtx = new AudioCtor()
      if (audioCtx.state === 'suspended') await audioCtx.resume()
      const source = audioCtx.createMediaStreamSource(stream)
      const processor = audioCtx.createScriptProcessor(4096, 1, 1)
      const sink = audioCtx.createGain()
      sink.gain.value = 0
      source.connect(processor)
      processor.connect(sink)
      sink.connect(audioCtx.destination)
      const v = {
        token, sessionId: session.session_id, date: requestedDate, baseValue, stream, audioCtx, source, processor, sink,
        downsampler: createPcmDownsampler(audioCtx.sampleRate, 16000), pending: [], pendingSamples: 0,
        pumping: false, stopping: false, captureClosed: false, finished: false, finalizing: false,
        receivedText: false, maxTimer: null, cancelled: false
      }
      voice = v
      processor.onaudioprocess = event => {
        if (voice !== v || v.finished || v.captureClosed) return
        const pcm = v.downsampler.push(event.inputBuffer.getChannelData(0))
        if (!pcm.length) return
        v.pending.push(pcm)
        v.pendingSamples += pcm.length
        if (v.pendingSamples >= VOICE_CHUNK_SAMPLES) pumpVoice(v.token)
      }
      clearAiSuggestions()
      if (!state.notice?.persistent) clearNotice()
      aiBusy = true
      syncAiControls()
      setAiStatus(`正在本机实时听写（最长约 ${VOICE_STREAM_MAX_SECONDS} 秒）。请直接说话；文字会逐段出现在同一个日报框，停止后还会补全最后一句。不会保存音频、自动保存或提交。`, 'info')
      v.maxTimer = setTimeout(() => { if (voice === v && !v.stopping) void stopVoice(true) }, VOICE_STREAM_MAX_SECONDS * 1000)
    } catch (error) {
      if (voice && voice.token === token) {
        disposeVoice(voice, true)
      } else {
        try { if (stream) for (const track of stream.getTracks()) track.stop() } catch { /* already stopped */ }
        try { if (audioCtx) Promise.resolve(audioCtx.close()).catch(() => {}) } catch { /* already closed */ }
        if (session?.session_id) {
          Promise.resolve(ctx.api(`/api/junjie/daily-reports/me/ai/stream/${encodeURIComponent(session.session_id)}/cancel`, {
            method: 'POST', body: {}, signal: ctx.signal
          })).catch(() => {})
        }
      }
      voice = null
      aiBusy = false
      syncAiControls()
      if (!ctx.signal.aborted) setAiStatus(error?.message || '未获得麦克风权限或实时转写启动失败；仍可直接在日报框里输入文字。', 'error')
    }
  }

  function onDateInput() {
    const input = dateControl
    const next = input.value
    const error = validateDailyDate(next, today)
    if (error) { input.value = state.date; showNotice('error', error); return }
    if (next === state.date) return
    if (aiBusy) { input.value = state.date; showNotice('error', '语音或 AI 请求仍在进行，请稍候再切换日期。'); return }
    if (state.dirty && !window.confirm('当前日期有尚未保存的修改，切换日期会丢失这些修改。是否继续？')) { input.value = state.date; return }
    loadRecord(next)
  }

  async function saveDraft() {
    if (state.saving || aiBusy || submitted()) return
    const built = currentPayload()
    if (!built.ok) { showNotice('error', built.error); focusField(built.key); return }
    state.saving = true
    clearNotice()
    setBusy(true, '正在保存…')
    const expected = state.record && state.record.status === 'draft' ? state.record.update_time : null
    try {
      const result = await ctx.api(`${DAILY_API}/${encodeURIComponent(state.date)}`, {
        method: 'PUT', body: { ...built.payload, expected_update_time: expected ?? null }, signal: ctx.signal
      })
      if (ctx.signal.aborted) return
      if (!result?.report || typeof result.report !== 'object' || !result.saved) throw new Error('服务端未返回已保存的日报。')
      state.saving = false
      state.record = result.report
      state.dirty = false
      state.loadError = null
      state.ai = null
      state.aiAnalysis = null
      state.aiStatus = null
      state.structured = null
      state.notice = { kind: 'success', text: `草稿已保存（编号 #${result.report.id}）。${result.report.structured_sections ? '已同时保存原文与你采用的结构化建议。' : '已按原文保存；仅你本人可见。'}下次进入仍可继续编辑。` }
      render()
      refreshHistory()
    } catch (error) {
      if (ctx.signal.aborted) return
      state.saving = false
      setBusy(false)
      showNotice('error', failureMessage(error), { reload: error?.status === 409 })
    }
  }

  function previewSection(title, value, emptyText) {
    const lines = splitDailyLines(value)
    const section = h('section', 'jd-preview-section', h('h3', '', title))
    if (!lines.length) section.append(h('p', 'jd-muted', emptyText))
    else section.append(h('ul', '', ...lines.map(line => h('li', '', line))))
    return section
  }

  function openWithdrawDialog() {
    if (state.saving || aiBusy || !canWithdrawReport(state.record, today)) return
    const dialog = h('dialog', 'jd-dialog jd-withdraw-dialog')
    dialog.setAttribute('aria-labelledby', 'jd-daily-withdraw-title')
    const cancel = button('暂不撤回', () => dialog.close('cancel'), 'daily-cancel-withdraw')
    const confirm = button('确认撤回并继续修改', () => dialog.close('confirm'), 'daily-confirm-withdraw', 'primary')
    const dialogTitle = h('h2', '', '要撤回今天的已提交日报吗？')
    dialogTitle.id = 'jd-daily-withdraw-title'
    dialog.append(
      h('div', 'jd-dialog-head', h('p', 'jd-kicker', '仅限今天 · 撤回后修改'), dialogTitle),
      h('p', 'jd-dialog-sub', `日报日期：${dateLabel(state.date)}。撤回后，这份日报会恢复为可编辑草稿，修改期间不计入已提交统计。`),
      h('p', 'jd-dialog-warning', '原提交内容会保留在修订记录中，不会被删除或覆盖。撤回不会自动保存或重新提交；你修改并核对后，需要再次点击“预览并提交”并确认。'),
      h('p', 'jd-muted', '仅本人今天已提交的日报可以撤回；历史日期已归档，不能撤回。'),
      h('div', 'jd-dialog-actions', cancel, confirm))
    dialog.addEventListener('close', () => {
      const confirmed = dialog.returnValue === 'confirm'
      dialog.remove()
      if (confirmed) void withdrawReport()
    }, { once: true })
    root.append(dialog)
    dialog.showModal()
    cancel.focus()
  }

  async function withdrawReport() {
    if (state.saving || aiBusy) return
    const current = state.record
    if (!canWithdrawReport(current, today)) {
      showNotice('error', '仅本人今天已提交的日报可以撤回；请重新载入并核对当前状态。', { reload: true })
      return
    }
    state.saving = true
    clearNotice()
    setBusy(true)
    if (withdrawButton) withdrawButton.textContent = '正在撤回…'
    try {
      const result = await ctx.api(`${DAILY_API}/${encodeURIComponent(state.date)}/withdraw`, {
        method: 'POST', body: { expected_update_time: current.update_time }, signal: ctx.signal
      })
      if (ctx.signal.aborted) return
      if (!result?.report || result.report.status !== 'draft' || !result.withdrawn) {
        throw new Error('服务端未确认日报已撤回，请重新载入该日期核实。')
      }
      state.saving = false
      state.record = result.report
      state.dirty = false
      state.loadError = null
      state.ai = null
      state.aiAnalysis = null
      state.aiStatus = null
      state.structured = null
      state.notice = {
        kind: 'success',
        text: `已撤回 ${state.date} 的已提交日报（编号 #${result.report.id}），恢复为可编辑草稿。原提交内容已保留在修订记录中；修改后请再次预览并确认提交。`
      }
      render()
      refreshHistory()
    } catch (error) {
      if (ctx.signal.aborted) return
      state.saving = false
      setBusy(false)
      showNotice('error', failureMessage(error, 'withdraw'), { reload: error?.status === 409 })
    }
  }

  function openPreview() {
    if (state.saving || aiBusy || submitted()) return
    const built = currentPayload()
    if (!built.ok) { showNotice('error', built.error); focusField(built.key); return }
    const values = built.payload
    const dialog = h('dialog', 'jd-dialog')
    dialog.setAttribute('aria-labelledby', 'jd-daily-preview-title')
    const cancel = button('返回修改', () => dialog.close('cancel'), 'daily-preview-cancel')
    const confirm = button('确认提交', () => dialog.close('confirm'), 'daily-confirm-submit', 'primary')
    const dialogTitle = h('h2', '', '这份日报可以提交了吗？')
    dialogTitle.id = 'jd-daily-preview-title'
    dialog.append(
      h('div', 'jd-dialog-head', h('p', 'jd-kicker', '提交前核对'), dialogTitle),
      h('p', 'jd-dialog-sub', `日报日期：${dateLabel(state.date)}。请确认下面的内容由你本人填写或明确确认。`),
      h('section', 'jd-preview-section', h('h3', '', '日报原文'), h('div', 'jd-preview-raw', values.raw_text)))
    if (values.structured_sections) {
      dialog.append(
        h('p', 'jd-dialog-warning', '你已明确采用 AI 整理建议。提交时会同时保存上方原文和以下五类结构；原文不改写，AI 不会代你提交。'),
        previewSection('已完成事项', values.structured_sections.completed_today.join('\n'), ''),
        previewSection('关键进展', values.structured_sections.key_progress.join('\n'), '原文未提取到关键进展。'),
        previewSection('问题与风险', values.structured_sections.issues_and_risks.join('\n'), '原文未提取到问题与风险。'),
        previewSection('需协调事项', values.structured_sections.coordination_needed.join('\n'), '原文未提取到需协调事项。'),
        previewSection('明日计划', values.structured_sections.tomorrow_plan.join('\n'), '原文未提取到明日计划。'))
    } else {
      dialog.append(h('p', 'jd-muted', '本次将仅按上面的单框原文保存，不添加 AI 推断的结构；如需结构化，可返回修改并明确采用 AI 建议。'))
    }
    dialog.append(
      h('p', 'jd-dialog-warning', '提交后计入日报汇总。当天提交的日报可由本人撤回修改一次或多次：撤回后恢复为草稿并可编辑，原提交内容保留在修订记录中，修改后须再次预览并确认提交；历史日期已归档，不能撤回。'),
      h('div', 'jd-dialog-actions', cancel, confirm))
    dialog.addEventListener('close', () => {
      const confirmed = dialog.returnValue === 'confirm'
      dialog.remove()
      if (confirmed) submitReport(values)
    }, { once: true })
    root.append(dialog)
    dialog.showModal()
    cancel.focus()
  }

  async function submitReport(values) {
    if (state.saving || submitted()) return
    state.saving = true
    clearNotice()
    setBusy(true, '正在提交…')
    const expected = state.record && state.record.status === 'draft' ? state.record.update_time : null
    try {
      const result = await ctx.api(`${DAILY_API}/${encodeURIComponent(state.date)}/submit`, {
        method: 'POST', body: { ...values, expected_update_time: expected ?? null }, signal: ctx.signal
      })
      if (ctx.signal.aborted) return
      if (!result?.report || result.report.status !== 'submitted' || !result.submitted) throw new Error('服务端未确认日报已提交，请重新载入该日期核实。')
      state.saving = false
      state.record = result.report
      state.dirty = false
      state.loadError = null
      state.ai = null
      state.aiAnalysis = null
      state.aiStatus = null
      state.structured = null
      state.notice = { kind: 'success', text: `日报已提交（编号 #${result.report.id}，${state.date}）。${state.date === today ? '今天提交的日报可点“撤回并修改”撤回到草稿；' : '历史日期的提交已归档；'}提交的真实内容将进入对应日期的汇总材料。` }
      render()
      refreshHistory()
    } catch (error) {
      if (ctx.signal.aborted) return
      state.saving = false
      setBusy(false)
      showNotice('error', failureMessage(error, 'submit'), { reload: error?.status === 409 })
    }
  }

  function composerField({ value, disabled }) {
    const area = h('textarea')
    area.rows = 12
    area.maxLength = DAILY_LIMITS.raw
    area.value = value
    area.dataset.field = 'raw_text'
    area.placeholder = '今天做了什么、遇到什么问题、还需要谁配合、接下来准备做什么……都可以写在这里。也可以点下方“开始录音转文字”口述。'
    area.setAttribute('aria-label', '日报内容（可直接输入或口述转成文字）')
    area.setAttribute('aria-required', 'true')
    area.setAttribute('aria-describedby', 'jd-hint-raw_text jd-count-raw_text')
    if (disabled) area.disabled = true
    const counter = h('small', 'jd-counter')
    counter.id = 'jd-count-raw_text'
    const hintNode = h('small', 'jd-hint', '一个框自由写，支持任意段落；必填，最多 4000 字。')
    hintNode.id = 'jd-hint-raw_text'
    const wrapper = h('label', 'jd-field jd-field-raw_text',
      h('span', 'jd-field-label', h('strong', '', '今天的日报'), h('span', 'jd-required is-required', disabled ? '已提交' : '必填')),
      area, h('span', 'jd-field-meta', hintNode, counter))
    fields.raw_text = area
    counterNodes.raw_text = counter
    controls.push(area)
    area.addEventListener('input', () => {
      updateCounter('raw_text')
      if (!state.dirty) { state.dirty = true; paintDirty() }
      if (!state.saving && !state.notice?.persistent) clearNotice()
      if (!aiBusy && (state.ai || state.aiAnalysis || state.aiStatus || state.structured)) clearAiSuggestions()
      syncAiControls()
    })
    return wrapper
  }

  function render() {
    const demo = (() => { try { return localStorage.getItem('junjie.workbench.fullDemo') === '1' } catch { return false } })()
    if (insightCleanup) {
      try { insightCleanup() } catch { /* 视图清理失败不阻断本人日报 */ }
      insightCleanup = null
    }
    fields = {}
    counterNodes = {}
    controls = []
    dateControl = null
    saveButton = previewButton = withdrawButton = null
    noticeNode = null
    dirtyNode = null
    historyBody = null
    tabBar = null
    aiRegion = null
    aiButtons = {}
    const article = h('article', 'jd-daily')

    const dateInput = h('input')
    dateInput.type = 'date'
    dateInput.max = today
    dateInput.value = state.date
    dateInput.id = 'jd-daily-date'
    dateInput.dataset.action = 'daily-date'
    dateInput.disabled = state.saving
    dateInput.addEventListener('change', onDateInput)
    dateControl = dateInput
    controls.push(dateInput)

    noticeNode = h('div', 'jd-notice')
    noticeNode.hidden = true
    if (state.notice) showNotice(state.notice.kind, state.notice.text)

    const header = h('section', 'jd-daily-top',
      h('div', 'jd-daily-title',
        h('p', 'jd-kicker', demo ? '全量演示 · 模拟工作记录' : '我的真实工作记录'),
        h('h2', '', '员工日报'),
        h('p', '', '一份日报，一个框。把今天的工作、问题与打算写在一起，也可口述转成文字；可选让 AI 整理结构或分析这份日报。')),
      h('div', 'jd-daily-controls',
        h('label', 'jd-date-label', '日报日期', dateInput),
        h('p', 'jd-muted', '可选今天或过去日期补写；不能填写未来日期。'),
        h('p', 'jd-privacy', demo ? '演示身份 · 数据仅在本页内存中更新' : '仅本人可见且只能读写自己的日报')))

    const editor = h('section', 'jd-card jd-editor')
    const loading = state.record === undefined && !state.loadError
    const editable = !loading && !state.loadError && !submitted()
    const statusText = loading ? '正在读取' : state.loadError ? '读取失败' : submitted() ? '已提交 · 只读' : state.record?.status === 'draft' ? '草稿 · 可修改' : '尚未填写'
    const statusClass = loading ? 'is-loading' : state.loadError ? 'is-error' : submitted() ? 'is-submitted' : state.record?.status === 'draft' ? 'is-draft' : 'is-empty'
    dirtyNode = h('span', 'jd-dirty', state.dirty ? '有未保存的修改' : submitted() ? '已提交 · 只读' : state.record?.status === 'draft' ? '内容已保存' : '尚未填写')
    if (state.dirty) dirtyNode.classList.add('is-dirty')
    editor.append(h('div', 'jd-card-head', h('h2', '', '日报内容'),
      h('div', 'jd-statuses', h('span', `jd-pill ${statusClass}`, statusText), dirtyNode)))

    if (loading) {
      editor.append(h('p', 'jd-state', '正在读取该日期的日报…'))
    } else if (state.loadError) {
      editor.append(h('p', 'jd-error', state.loadError), button('重试读取该日期', () => reloadDate(), 'daily-retry', 'primary'))
    } else {
      const value = singleEditorValue(state.record)
      const disabled = submitted()
      const form = h('form', 'jd-form')
      form.noValidate = true
      form.append(composerField({ value, disabled }))
      if (editable) {
        const voice = button('开始录音转文字', () => voiceButtonHandler(aiButtons.voice), 'daily-ai-voice-draft', 'jd-ai-tool')
        const organize = button('AI 整理结构', organizeDraft, 'daily-ai-text-draft', 'jd-ai-tool')
        const analyze = button('AI 分析这份日报', analyzeReport, 'daily-ai-analyze', 'jd-ai-tool is-analysis')
        if (!navigator.mediaDevices?.getUserMedia || !(globalThis.AudioContext || globalThis.webkitAudioContext)) voice.disabled = true
        aiButtons = { voice, organize, analyze }
        form.append(h('div', 'jd-compose-tools', h('span', 'jd-tools-label', '可选辅助'), voice, organize, analyze),
          h('p', 'jd-ai-privacy', demo
            ? '全量演示：语音、整理与分析均使用浏览器内的模拟结果，不录音、不调用真实模型。AI 整理建议不会改写原文，采用与提交均由演示管理员确认；AI 分析仅供核对，所有回执都不写入真实系统。'
            : '录音由本机模型实时逐段转写并追加到同一个框，不保存音频；停止后会重新补全尾句，随后可直接手改。AI 整理只给待确认建议，不改写原文、不自动保存或提交；采用为结构化草稿必须由你点击确认。AI 分析仅供核对，不会替你做决定。'))
      } else {
        const analyze = button('AI 分析这份日报', analyzeReport, 'daily-ai-analyze', 'jd-ai-tool is-analysis')
        aiButtons = { analyze }
        const withdrawable = canWithdrawReport(state.record, today)
        if (withdrawable) {
          withdrawButton = button('撤回并修改', openWithdrawDialog, 'daily-withdraw-report', 'jd-ai-tool is-withdraw')
        }
        form.append(
          h('p', 'jd-submitted-note', withdrawable
            ? '这份日报今天已提交，目前为只读。需要更正时，可点“撤回并修改”恢复为可编辑草稿；原提交内容会保留，修改后需要再次预览并确认提交。'
            : '该日报已提交，内容与提交时间已归档。仅今天提交的日报可以撤回修改；历史日期不能撤回。要补写其他日期，请选择上方日期或左侧记录。'),
          h('div', 'jd-compose-tools', h('span', 'jd-tools-label', withdrawable ? '只读 / 修改' : '只读辅助'), analyze, ...(withdrawButton ? [withdrawButton] : [])),
          h('p', 'jd-ai-privacy', withdrawable
            ? 'AI 分析只供当前核对，不会修改原文或替你做决定。主动点“撤回并修改”后才会恢复可编辑；撤回、保存或重提都不会自动发生，原提交留有修订快照。'
            : '已提交日报只读。仍可让 AI 分析当前内容供你查看，不会修改归档、自动保存或发送给他人。'))
      }
      aiRegion = h('section', 'jd-ai-workspace')
      aiRegion.dataset.aiRegion = 'true'
      aiRegion.hidden = true
      form.append(aiRegion)
      if (editable) {
        saveButton = button('保存草稿', saveDraft, 'daily-save-draft')
        previewButton = h('button', 'primary', '预览并提交')
        previewButton.type = 'submit'
        previewButton.dataset.action = 'daily-preview-submit'
        controls.push(saveButton, previewButton)
        form.append(h('div', 'jd-form-foot', h('p', 'jd-muted', '草稿仅你本人可见；提交前会再次请你确认原文及是否采用结构。'), h('div', 'jd-actions', saveButton, previewButton)))
        form.addEventListener('submit', event => { event.preventDefault(); openPreview() })
      }
      editor.append(form)
    }
    editor.append(h('p', 'jd-footnote', demo
      ? '全量演示：这里是一份预填的模拟日报。AI 建议与分析不会覆盖原文，采用、保存、提交与撤回仅模拟对应流程，不生成真实报告、通知或正式评价。'
      : '只需填写原文。手工输入与语音转写使用同一个框；转写/分析需后台已启用对应服务，若不可用仍可直接输入和保存原文。AI 产出的建议与分析均未保存，须本人明确决定；不会自动提交、生成汇总报告、发送通知或形成正式评价。'))

    const side = h('aside', 'jd-card jd-side', h('div', 'jd-card-head', h('h2', '', '我的日报记录'), h('span', 'jd-muted', '仅自己可见')))
    historyBody = h('div', 'jd-history-body')
    side.append(historyBody)
    paintHistory()

    tabBar = h('nav', 'jd-insight-tabs')
    tabBar.setAttribute('role', 'tablist')
    tabBar.setAttribute('aria-label', '员工日报视图')
    article.append(header, tabBar)
    paintTabs()
    if (state.tab === 'mine') {
      article.append(noticeNode, h('div', 'jd-daily-grid', editor, side))
    } else {
      const host = h('div', 'jd-insights')
      article.append(host)
      if (state.tab === 'ledger') mountMyLedger(host, ctx, { today, onOpenOriginal: openOriginalFromInsight })
      else mountManagement(host, ctx, { today, scope: state.scope, onOpenOriginal: openOriginalFromInsight })
      insightCleanup = host._cleanup || null
    }
    root.replaceChildren(article)
    if (state.tab === 'mine') {
      updateCounter('raw_text')
      syncAiControls()
      paintAiRegion()
    }
  }

  render()
  loadRecord(state.date)
  refreshHistory()
  loadScope()
}
