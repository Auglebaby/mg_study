// 员工日报：本人编辑 + 个人台账 + 负责人只读管理视图。浏览器只经工作台会话访问俊杰后端，不接触数据库或模型密钥。
import { ensureDailyInsightsStyle, mountManagement, mountMyLedger } from './daily-insights.js?v=20261221-closure-v1'

export const DAILY_API = '/api/junjie/daily-reports/me'
export const DAILY_STYLE_VERSION = 'jj-daily.v3-ai-confirm'
export const DAILY_LIMITS = Object.freeze({
  raw: 4000, lines: 50, contentLine: 1000, riskLine: 500, planLine: 1000
})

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

export function splitDailyLines(value) {
  return String(value ?? '').replace(/\r\n?/g, '\n').split('\n').map(line => line.trim()).filter(Boolean)
}

function parseField(raw, label, { required, maxChars }) {
  if (typeof raw !== 'string') return { ok: false, field: label, error: `${label}必须是文本。` }
  const text = raw.replace(/\r\n?/g, '\n').trim()
  if ([...text].length > DAILY_LIMITS.raw) return { ok: false, field: label, error: `${label}不能超过 ${DAILY_LIMITS.raw} 字。` }
  if (BAD_CONTROL.test(text)) return { ok: false, field: label, error: `${label}含有不可见的控制字符，请删除后重试。` }
  const lines = splitDailyLines(text)
  if (required && !lines.length) return { ok: false, field: label, error: `请填写${label}。` }
  if (lines.length > DAILY_LIMITS.lines) return { ok: false, field: label, error: `${label}最多填写 ${DAILY_LIMITS.lines} 条，每行一条。` }
  if (lines.some(line => [...line].length > maxChars)) {
    return { ok: false, field: label, error: `${label}每条不能超过 ${maxChars} 字，请拆分或精简。` }
  }
  return { ok: true, raw: text, lines, value: lines.join('\n') }
}

// 与后端相同的三项文本规范；后端仍是权威校验者，这里避免明显无效请求和不必要试错。
export function buildDailyPayload({ content = '', risks = '', next_plan = '' } = {}) {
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

export function aiPreviewRows(draft, transcript = '') {
  return [
    ['strong', '', 'AI 草稿建议 · 尚未保存'],
    transcript ? ['p', 'jd-muted', `口述原文：${transcript}`] : null,
    ['p', '', `关键进展建议：${(draft.key_progress || []).join('；') || '无'}`],
    ['p', '', `需协调事项建议：${(draft.coordination_needed || []).join('；') || '无'}`],
    ['p', 'jd-muted', '关键进展与协调事项目前没有独立存储列，仅供你核对采纳；可把同意的事项补进上面对应输入区。']
  ].filter(Boolean)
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
  if (error?.status === 409) return '该日期的日报已被其他页面更新或提交。请重新载入后再修改。'
  if (error?.status === 422) return '内容未通过服务端校验，请检查各项长度与格式后重试。'
  if (error?.status === 403) return '当前账号不能操作员工本人日报。'
  if (error?.status === 401) return error.message || '登录已失效，请重新登录后重试。'
  if (error?.status >= 500 || error?.status === 502) {
    return `服务暂时没有确认${action === 'submit' ? '提交' : '保存'}结果。请重新载入该日期核实状态后再操作，避免重复提交。`
  }
  return error?.message || '操作未完成，请稍后重试。'
}

export function dailyReports(root, ctx) {
  ensureDailyStyle()
  ensureDailyInsightsStyle()
  const today = shanghaiToday()
  const requested = typeof ctx.requested === 'string' && validateDailyDate(ctx.requested, today) === null
    ? ctx.requested : today
  let state = {
    date: requested, record: undefined, loadError: null, dirty: false, saving: false,
    notice: null, history: [], historyTotal: 0, historyLoading: true, historyError: null,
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
  let tabBar = null
  let mediaRecorder = null
  let mediaStream = null
  let audioChunks = []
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
    if (tab === state.tab) return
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
    if (state.scope?.can_manage) tabBar.append(h('span', 'jdi-tab-note', `${state.scope.is_admin ? '管理员全公司范围' : '负责人仅本人明确负责的启用部门'} · 仅后端授权后可读`))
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
    const count = splitDailyLines(area.value).length
    node.textContent = `${count} 项 · ${[...area.value.replace(/\r\n?/g, '\n').trim()].length} / ${DAILY_LIMITS.raw} 字`
  }

  function setBusy(busy, label = '') {
    if (!controls.length) return
    if (busy) {
      for (const control of controls) control.disabled = true
      if (saveButton && label) saveButton.textContent = label
      return
    }
    for (const control of controls) control.disabled = false
    for (const area of Object.values(fields)) area.disabled = submitted()
    if (saveButton) saveButton.textContent = '保存草稿'
    if (previewButton) previewButton.textContent = '预览并提交'
  }

  function readValues() {
    return {
      content: fields.content?.value ?? '', risks: fields.risks?.value ?? '', next_plan: fields.next_plan?.value ?? ''
    }
  }

  function focusField(key) {
    const target = fields[key || 'content']
    if (target) target.focus()
  }

  function dateLabel(value) {
    if (value === today) return `${value}（今天）`
    return value
  }

  function paintHistory() {
    if (!historyBody) return
    if (state.historyLoading) {
      historyBody.replaceChildren(h('p', 'jd-state', '正在读取我的历史日报…'))
      return
    }
    if (state.historyError) {
      historyBody.replaceChildren(
        h('p', 'jd-error', state.historyError),
        button('重试读取记录', () => refreshHistory(), 'daily-history-retry')
      )
      return
    }
    if (!state.history.length) {
      historyBody.replaceChildren(h('p', 'jd-state', '还没有历史日报。保存第一份草稿后，会出现在这里。'))
      return
    }
    const list = h('div', 'jd-history-list')
    for (const item of state.history) {
      const active = item.report_date === state.date
      const isSubmitted = item.status === 'submitted'
      const excerpt = (Array.isArray(item.key_progress) ? item.key_progress : []).slice(0, 2).join('；')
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
    if (state.historyTotal > state.history.length) {
      historyBody.append(h('p', 'jd-muted', `共 ${state.historyTotal} 条，当前显示最近 ${state.history.length} 条。`))
    } else {
      historyBody.append(h('p', 'jd-muted', `共 ${state.historyTotal} 条，仅显示当前账号自己的日报。`))
    }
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
    stopMicrophone()
    render()
    try {
      const data = await ctx.api(`${DAILY_API}/${encodeURIComponent(day)}`, { signal: ctx.signal })
      if (ctx.signal.aborted || seq !== loadSeq) return
      if (!data || (data.report !== null && (typeof data.report !== 'object' || Array.isArray(data.report)))) {
        throw new Error('日报详情格式异常。')
      }
      state.record = data.report || null
      render()
    } catch (error) {
      if (ctx.signal.aborted || seq !== loadSeq) return
      state.loadError = error?.status === 403 ? '当前账号不能读取员工本人日报。' : error?.message || '读取该日期的日报失败。'
      render()
    }
  }

  function reloadDate() {
    if (state.saving) return
    loadRecord(state.date)
  }

  function openHistory(day) {
    if (state.saving) return
    if (day === state.date) return
    if (state.dirty && !window.confirm('当前日期有尚未保存的修改，切换日期会丢失这些修改。是否继续？')) return
    loadRecord(day)
  }

  function stopMicrophone() {
    try {
      if (mediaRecorder) mediaRecorder.onstop = null
      if (mediaRecorder && mediaRecorder.state !== 'inactive') mediaRecorder.stop()
    } catch { /* ignore */ }
    try { if (mediaStream) for (const track of mediaStream.getTracks()) track.stop() } catch { /* ignore */ }
    mediaStream = null
    mediaRecorder = null
    audioChunks = []
  }

  function renderAiResult(node) {
    if (!node) return
    if (!state.ai) { node.replaceChildren(); node.hidden = true; return }
    node.hidden = false
    const { draft, transcript } = state.ai
    node.replaceChildren(...aiPreviewRows(draft, transcript).map(([tag, className, text]) => h(tag, className, text)))
  }

  function applyDraft(result, transcript = '') {
    const draft = result?.draft
    const keys = ['completed_today', 'key_progress', 'issues_and_risks', 'coordination_needed', 'tomorrow_plan']
    if (!draft || typeof draft !== 'object' || keys.some(k => !Array.isArray(draft[k]) || draft[k].some(v => typeof v !== 'string'))) {
      throw new Error('口述整理返回格式异常，未写入表单。')
    }
    if (submitted()) throw new Error('已提交的日报不可修改，本次 AI 结果未写入。')
    if (!fields.content || !fields.risks || !fields.next_plan) throw new Error('日报编辑区尚未就绪，请稍后重试。')
    const hasContent = [fields.content, fields.risks, fields.next_plan].some(a => a.value.trim())
    if (hasContent && !window.confirm('AI 整理会覆盖当前三个输入区中的已有内容。是否继续？')) return false
    fields.content.value = draft.completed_today.join('\n')
    fields.risks.value = draft.issues_and_risks.join('\n')
    fields.next_plan.value = draft.tomorrow_plan.join('\n')
    state.ai = { draft, transcript, workflow_run_id: result.workflow_run_id || '' }
    state.dirty = true
    paintDirty()
    for (const key of ['content', 'risks', 'next_plan']) updateCounter(key)
    const node = root.querySelector('[data-ai-result]')
    renderAiResult(node)
    showNotice('success', result.notice || 'AI 草稿已预填；尚未保存或提交，请逐项核对。')
    return true
  }

  function aiPanel() {
    const box = h('section', 'jd-card jd-ai-panel')
    box.dataset.aiPanel = 'm3-04'
    const status = h('p', 'jd-muted', '可先口述或输入文字，再由 AI 整理为待确认草稿。AI 不保存、不提交，也不会替代你的判断。')
    status.setAttribute('role', 'status')
    const raw = h('textarea')
    raw.rows = 3
    raw.maxLength = 12000
    raw.dataset.aiRaw = 'true'
    raw.placeholder = '例如：今天完成了三份申请材料核对，发现两份缺少证明，明天上午联系学生补交。'
    raw.setAttribute('aria-label', '口述文字或语音转写内容')
    const textButton = button('AI 整理为草稿', async () => {
      if (aiBusy) return
      const value = raw.value.trim()
      if (!value) { status.textContent = '请先输入或转写口述内容。'; raw.focus(); return }
      aiBusy = true; textButton.disabled = true
      status.textContent = '正在由 M3-04 整理，结果只作预填，不会自动保存…'
      try {
        const result = await ctx.api('/api/junjie/daily-reports/me/ai-draft', { method: 'POST', body: { text: value, report_date: state.date }, signal: ctx.signal })
        if (ctx.signal.aborted) return
        if (applyDraft(result)) status.textContent = result.notice || 'AI 草稿已预填；尚未保存或提交，请逐项核对。'
        else status.textContent = '已保留你现有的填写内容，未应用 AI 草稿。'
      } catch (error) {
        if (!ctx.signal.aborted) { status.textContent = error?.message || '口述整理暂时失败，原输入未改动。'; showNotice('error', status.textContent) }
      } finally { aiBusy = false; textButton.disabled = false }
    }, 'daily-ai-text-draft')
    const voiceButton = button('开始录音并转文字', async () => {
      if (mediaRecorder && mediaRecorder.state === 'recording') {
        status.textContent = '正在转写语音并整理草稿，请稍候…'
        mediaRecorder.stop()
        return
      }
      if (aiBusy) return
      if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
        status.textContent = '当前浏览器不支持页内录音，请使用文字输入整理。'
        return
      }
      try {
        mediaStream = await navigator.mediaDevices.getUserMedia({ audio: true })
        audioChunks = []
        mediaRecorder = new MediaRecorder(mediaStream)
        mediaRecorder.ondataavailable = event => { if (event.data?.size) audioChunks.push(event.data) }
        mediaRecorder.onstop = async () => {
          const mime = (mediaRecorder?.mimeType || 'audio/webm').split(';')[0]
          const ext = mime === 'audio/mp4' ? 'mp4' : mime === 'audio/ogg' ? 'ogg' : mime === 'audio/wav' || mime === 'audio/x-wav' ? 'wav' : mime === 'audio/mpeg' || mime === 'audio/mp3' ? 'mp3' : mime === 'audio/x-m4a' || mime === 'audio/m4a' ? 'm4a' : 'webm'
          const blob = new Blob(audioChunks, { type: mime })
          stopMicrophone()
          voiceButton.textContent = '开始录音并转文字'
          if (!blob.size) { status.textContent = '没有录到有效声音，请重试或改用文字输入。'; aiBusy = false; return }
          if (blob.size > 10 * 1024 * 1024) { status.textContent = '录音超过 10MB，请缩短后重试。'; aiBusy = false; return }
          const fd = new FormData()
          fd.append('audio', blob, `daily-voice.${ext}`)
          status.textContent = '正在由语音服务转写为文字，随后整理为待确认草稿…'
          try {
            const transcribed = await ctx.api('/api/junjie/daily-reports/me/ai/transcribe', { method: 'POST', body: fd, signal: ctx.signal })
            if (ctx.signal.aborted) return
            const transcript = typeof transcribed?.text === 'string' ? transcribed.text.trim() : ''
            if (!transcript) throw new Error('未收到可用的转写文字，未改动你的日报。')
            raw.value = transcript
            status.textContent = '转写已完成，正在由 M3-04 整理为待确认草稿…'
            const result = await ctx.api('/api/junjie/daily-reports/me/ai-draft', { method: 'POST', body: { text: transcript, report_date: state.date }, signal: ctx.signal })
            if (ctx.signal.aborted) return
            if (applyDraft(result, transcript)) status.textContent = result.notice || 'AI 草稿已预填；尚未保存或提交，请逐项核对。'
            else status.textContent = '转写原文已保留在口述框；已保留你现有的填写内容，未应用 AI 草稿。'
          } catch (error) {
            if (!ctx.signal.aborted) { status.textContent = error?.message || '语音转写暂时失败，未生成草稿；可改用文字输入。'; showNotice('error', status.textContent) }
          } finally { aiBusy = false; voiceButton.disabled = false }
        }
        mediaRecorder.start()
        aiBusy = true
        voiceButton.textContent = '停止录音并转文字'
        status.textContent = '正在录音（最长约 120 秒）。完成后请点击停止；音频只用于本次转写，不上传为日报附件。'
        setTimeout(() => { if (mediaRecorder && mediaRecorder.state === 'recording') mediaRecorder.stop() }, 120000)
      } catch {
        stopMicrophone(); aiBusy = false; voiceButton.textContent = '开始录音并转文字'
        status.textContent = '未获得麦克风权限或录音启动失败；仍可直接输入文字整理，或手工填写。'
      }
    }, 'daily-ai-voice-draft')
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') voiceButton.disabled = true
    const resultNode = h('div', 'jd-ai-result')
    resultNode.dataset.aiResult = 'true'
    resultNode.hidden = true
    box.append(h('div', 'jd-card-head', h('h3', '', '口述整理（可选）'),
      h('span', 'jd-muted', 'AI 辅助 · 需本人确认')), raw,
      h('div', 'jd-actions', textButton, voiceButton), status, resultNode)
    renderAiResult(resultNode)
    return box
  }

  function onDateInput() {
    const input = dateControl
    const next = input.value
    const error = validateDailyDate(next, today)
    if (error) {
      input.value = state.date
      showNotice('error', error)
      return
    }
    if (next === state.date) return
    if (state.dirty && !window.confirm('当前日期有尚未保存的修改，切换日期会丢失这些修改。是否继续？')) {
      input.value = state.date
      return
    }
    loadRecord(next)
  }

  async function saveDraft() {
    if (state.saving || submitted()) return
    const built = buildDailyPayload(readValues())
    if (!built.ok) {
      showNotice('error', built.error)
      focusField(built.key)
      return
    }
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
      state.notice = { kind: 'success', text: `草稿已保存（编号 #${result.report.id}）。仅你本人可见，下次进入仍可继续编辑。` }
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

  function openPreview() {
    if (state.saving || submitted()) return
    const built = buildDailyPayload(readValues())
    if (!built.ok) {
      showNotice('error', built.error)
      focusField(built.key)
      return
    }
    const values = built.payload
    const dialog = h('dialog', 'jd-dialog')
    dialog.setAttribute('aria-labelledby', 'jd-daily-preview-title')
    const cancel = button('返回修改', () => dialog.close('cancel'), 'daily-preview-cancel')
    const confirm = button('确认提交', () => dialog.close('confirm'), 'daily-confirm-submit', 'primary')
    const dialogTitle = h('h2', '', '这份日报可以提交了吗？')
    dialogTitle.id = 'jd-daily-preview-title'
    dialog.append(
      h('div', 'jd-dialog-head', h('p', 'jd-kicker', '提交前核对'), dialogTitle),
      h('p', 'jd-dialog-sub', `日报日期：${dateLabel(state.date)}。请确认下面的内容由你本人填写。`),
      previewSection('今日完成的工作', values.content, ''),
      previewSection('问题与风险', values.risks, '未填写问题与风险。'),
      previewSection('明日计划', values.next_plan, '未填写明日计划。'),
      h('p', 'jd-dialog-warning', '提交后计入日报汇总，个人不可再修改或撤回。'),
      h('div', 'jd-dialog-actions', cancel, confirm)
    )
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
      if (!result?.report || result.report.status !== 'submitted' || !result.submitted) {
        throw new Error('服务端未确认日报已提交，请重新载入该日期核实。')
      }
      state.saving = false
      state.record = result.report
      state.dirty = false
      state.loadError = null
      state.ai = null
      state.notice = { kind: 'success', text: `日报已提交（编号 #${result.report.id}，${state.date}）。本次记录已只读；提交的真实内容将进入对应日期的汇总材料。` }
      render()
      refreshHistory()
    } catch (error) {
      if (ctx.signal.aborted) return
      state.saving = false
      setBusy(false)
      showNotice('error', failureMessage(error, 'submit'), { reload: error?.status === 409 })
    }
  }

  function areaField({ key, label, required, hint, value, maxChars, disabled }) {
    const area = h('textarea')
    area.rows = key === 'content' ? 6 : 4
    area.maxLength = DAILY_LIMITS.raw
    area.value = value
    area.dataset.field = key
    area.setAttribute('aria-required', required ? 'true' : 'false')
    area.setAttribute('aria-describedby', `jd-hint-${key} jd-count-${key}`)
    if (disabled) area.disabled = true
    const counter = h('small', 'jd-counter')
    counter.id = `jd-count-${key}`
    const hintNode = h('small', 'jd-hint', hint)
    hintNode.id = `jd-hint-${key}`
    const wrapper = h('label', `jd-field jd-field-${key}`,
      h('span', 'jd-field-label', h('strong', '', label),
        h('span', `jd-required ${required ? 'is-required' : ''}`, required ? '必填' : '选填')),
      area, h('span', 'jd-field-meta', hintNode, counter),
      key === 'content' ? h('details', 'jd-format', h('summary', '', '填写示例'),
        h('p', '', '每行写一项已完成的工作，例如：'),
        h('ul', '', h('li', '', '完成新加坡项目 3 份申请材料核对'), h('li', '', '整理并录入 2 条意向学生的跟进结果'))) : null)
    fields[key] = area
    counterNodes[key] = counter
    controls.push(area)
    area.addEventListener('input', () => {
      updateCounter(key)
      if (!state.dirty) {
        state.dirty = true
        paintDirty()
      }
      if (!state.saving && !state.notice?.persistent) clearNotice()
    })
    return wrapper
  }

  function render() {
    if (insightCleanup) {
      try { insightCleanup() } catch { /* 视图清理失败不阻断本人日报 */ }
      insightCleanup = null
    }
    fields = {}
    counterNodes = {}
    controls = []
    dateControl = null
    saveButton = previewButton = null
    noticeNode = null
    dirtyNode = null
    historyBody = null
    tabBar = null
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
        h('p', 'jd-kicker', '我的真实工作记录'),
        h('h2', '', '员工日报'),
        h('p', '', '记录今天完成的工作、问题风险与明日计划。你可以先保存草稿，确认无误后再提交。')),
      h('div', 'jd-daily-controls',
        h('label', 'jd-date-label', '日报日期', dateInput),
        h('p', 'jd-muted', '可选今天或过去日期补写；不能填写未来日期。'),
        h('p', 'jd-privacy', '仅本人可见且只能读写自己的日报')))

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
      editor.append(h('p', 'jd-error', state.loadError),
        button('重试读取该日期', () => reloadDate(), 'daily-retry', 'primary'))
    } else {
      const values = dailyEditorValues(state.record)
      const disabled = submitted()
      const form = h('form', 'jd-form')
      form.noValidate = true
      form.append(
        areaField({ key: 'content', label: '今日完成的工作', required: true, value: values.content, maxChars: DAILY_LIMITS.contentLine, disabled,
          hint: '每行一项，最多 50 项，单条最多 1000 字。' }),
        areaField({ key: 'risks', label: '问题与风险', required: false, value: values.risks, maxChars: DAILY_LIMITS.riskLine, disabled,
          hint: '每行一项，最多 50 项，单条最多 500 字；没有可留空。' }),
        areaField({ key: 'next_plan', label: '明日计划', required: false, value: values.next_plan, maxChars: DAILY_LIMITS.planLine, disabled,
          hint: '每行一项，最多 50 项，单条最多 1000 字；没有可留空。' })
      )
      if (editable) {
        editor.append(aiPanel())
        saveButton = button('保存草稿', saveDraft, 'daily-save-draft')
        previewButton = h('button', 'primary', '预览并提交')
        previewButton.type = 'submit'
        previewButton.dataset.action = 'daily-preview-submit'
        controls.push(saveButton, previewButton)
        form.append(h('div', 'jd-form-foot', h('p', 'jd-muted', '草稿仅你本人可见；提交前会再次请你确认。'), h('div', 'jd-actions', saveButton, previewButton)))
        form.addEventListener('submit', event => {
          event.preventDefault()
          openPreview()
        })
      } else {
        form.append(h('p', 'jd-submitted-note', '该日报已提交，内容与提交时间已归档；本人不可再修改或撤回。要补写其他日期，请选择上方日期或左侧记录。'))
      }
      editor.append(form)
    }
    editor.append(h('p', 'jd-footnote', '可直接手工填写，或自愿选择 AI/语音辅助预填。AI 与转写结果尚未保存，必须由本人核对后点击保存草稿或预览提交；不会自动提交、生成汇总报告或发送通知。语音使用后台已启用的转写服务（可由部署方配置为本机模型）；若转写不可用，可改用文字整理。'))

    const side = h('aside', 'jd-card jd-side', h('div', 'jd-card-head', h('h2', '', '我的日报记录'),
      h('span', 'jd-muted', '仅自己可见')))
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
      if (state.tab === 'ledger') {
        mountMyLedger(host, ctx, { today, onOpenOriginal: openOriginalFromInsight })
      } else {
        mountManagement(host, ctx, { today, scope: state.scope, onOpenOriginal: openOriginalFromInsight })
      }
      insightCleanup = host._cleanup || null
    }
    root.replaceChildren(article)
    if (state.tab === 'mine') for (const key of ['content', 'risks', 'next_plan']) updateCounter(key)
  }

  render()
  loadRecord(state.date)
  refreshHistory()
  loadScope()
}
