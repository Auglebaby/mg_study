/**
 * 智能报告与看板：工作台的非侵入式扩展。
 *
 * 默认真实数据；显式开启答辩演示后才在浏览器内生成随机数据。真实模式只使用
 * /api/junjie/report/* 接口与工作台现有的
 * sessionStorage 会话。不把令牌放进 URL、DOM、日志或 localStorage。
 * 报告正文仅在禁用脚本的 iframe 中展示；所有服务端文本都以 textContent 写入。
 */

import { DEMO_NOTICE, createDemoReportStore, isDemoMode, resetDemoSeed, setDemoMode } from './demo-data.js';

const API_ROOT = '/api/junjie/report';
const INTEGRATION_ROOT = '/api/junjie/ui/integration';
const WORKBENCH_SESSION_KEY = 'workbench:session';
const REPORT_UI_VERSION = 'junjie.m5-06.ui.v2';

export const REPORT_TYPES = Object.freeze({
  daily_summary: '员工日报汇总',
  weekly_summary: '员工周报汇总',
  customer_ops: '客户经营分析',
  complaint_weekly: '投诉服务质效周报',
  psych_weekly: '学生心理关怀周报',
});

export const REPORT_FILTERS = Object.freeze([
  { value: 'all', label: '全部报告' },
  { value: 'formal', label: '当前正式版' },
  { value: 'draft', label: '草稿 / 非正式' },
  { value: 'failed', label: '生成失败' },
]);

export const AI_DRAFT_TYPES = Object.freeze([
  { value: 'customer_ops', code: 'M5-01', defaultDate: '2026-11-18', periodHint: '按观察日所在自然月统计' },
  { value: 'daily_summary', code: 'M5-02', defaultDate: '2026-11-02', periodHint: '按观察日当日统计' },
  { value: 'weekly_summary', code: 'M5-03', defaultDate: '2026-11-08', periodHint: '按观察日所在自然周统计' },
  { value: 'complaint_weekly', code: 'M5-05', defaultDate: '2026-11-29', periodHint: '按观察日所在自然周统计' },
]);

export const AI_DRAFT_TYPE_LABELS = Object.freeze({
  customer_ops: '全域客户经营分析',
  daily_summary: '员工日报汇总',
  weekly_summary: '员工日报周汇总',
  complaint_weekly: '投诉处理周报',
});

const STAGE_LABELS = Object.freeze({
  formal: '正式版 · 当前',
  formal_history: '正式版 · 历史',
  draft: '预览草稿',
  failed: '生成失败',
  generating: '生成中',
});

export class RequestError extends Error {
  constructor(message, { status = 0, code = null, data = null, serverMessage = '' } = {}) {
    super(message);
    this.name = 'RequestError';
    this.status = status;
    this.code = code;
    this.data = data;
    this.serverMessage = serverMessage || message;
  }
}

export function cleanText(value, limit = 180) {
  return String(value ?? '')
    .replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f<>]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, limit);
}

function plainText(value, limit = 4000) {
  return String(value ?? '')
    .replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/g, ' ')
    .trim()
    .slice(0, limit);
}

export function typeLabel(type) {
  const key = String(type || '');
  return REPORT_TYPES[key] || cleanText(key, 60) || '报告';
}

export function stageOf(report = {}) {
  const raw = String(report.stage || '').trim();
  if (raw) return raw;
  if (report.status === 'failed') return 'failed';
  if (report.status === 'generating') return 'generating';
  if (Number(report.is_formal) === 1) {
    return Number(report.is_current) === 1 ? 'formal' : 'formal_history';
  }
  return 'draft';
}

export function stageLabel(stage) {
  return STAGE_LABELS[stage] || cleanText(stage, 40) || '状态未知';
}

export function reportDisplayTitle(report = {}) {
  const raw = cleanText(report.report_title, 180);
  if (raw && !/^[a-z_]+ 报告 #\d+$/.test(raw)) return raw;
  return `${typeLabel(report.report_type)} · #${report.id ?? '—'}`;
}

export function reportPeriod(report = {}) {
  const start = cleanText(report.period_start, 32);
  const end = cleanText(report.period_end, 32);
  if (start && end && start !== end) return `${start} 至 ${end}`;
  return start || end || '统计周期未提供';
}

export function formatWhen(value) {
  const text = cleanText(value, 40);
  if (!text) return '暂无记录';
  return text.replace('T', ' ').replace(/\.\d+$/, '').slice(0, 16);
}

export function describeCron(cron) {
  const raw = cleanText(cron, 80);
  const parts = raw.split(' ');
  if (parts.length !== 5) return raw || '未设置';
  const [minute, hour, dom, month, dow] = parts;
  if (!/^\d+$/.test(minute) || !/^\d+$/.test(hour)) return raw;
  const time = `${hour.padStart(2, '0')}:${minute.padStart(2, '0')}`;
  if (month !== '*') return raw;
  if (dom === '*' && dow === '*') return `每天 ${time}`;
  if (dom === '*' && dow === '1-5') return `工作日 ${time}`;
  if (dom === '*' && /^\d+$/.test(dow)) {
    const weekday = ['每周日', '每周一', '每周二', '每周三', '每周四', '每周五', '每周六'][Number(dow) % 7];
    return `${weekday} ${time}`;
  }
  if (dom !== '*' && dow === '*' && /^\d+$/.test(dom)) return `每月 ${Number(dom)} 日 ${time}`;
  return raw;
}

export function scheduleTitle(schedule = {}) {
  const explicit = cleanText(schedule.schedule_name, 120);
  if (explicit) return explicit;
  return `${typeLabel(schedule.report_type)} · 定时任务 #${schedule.id ?? '—'}`;
}

export function isScheduleRunnable(schedule = {}) {
  const scope = schedule.department_scope;
  const fullCompany = scope === null || scope === undefined || String(scope).trim() === '';
  return schedule.report_type === 'daily_summary' && fullCompany;
}

export function recipientsLabel(recipients) {
  const values = Array.isArray(recipients)
    ? recipients
    : cleanText(recipients, 220).replace(/^\[|\]$/g, '').split(',');
  const ids = values
    .map((item) => Number(String(item).trim()))
    .filter((item) => Number.isInteger(item) && item > 0);
  if (!ids.length) return '未配置接收人';
  const uniqueIds = [...new Set(ids)];
  return `${uniqueIds.length} 人 · 用户 ID ${uniqueIds.join('、')}`;
}

export function filenameFromDisposition(header, fallback) {
  const text = typeof header === 'string' ? header : '';
  let raw = '';
  const encoded = /filename\*\s*=\s*(?:UTF-8'')?([^';]+)/i.exec(text);
  const plain = /filename\s*=\s*"?([^";]+)"?/i.exec(text);
  raw = (encoded && encoded[1]) || (plain && plain[1]) || '';
  if (encoded) {
    try {
      raw = decodeURIComponent(raw);
    } catch {
      // 保留原始 ASCII 文件名。
    }
  }
  raw = raw.trim().replace(/^["']|["']$/g, '').replace(/[\\/:*?"<>|]/g, '_').slice(0, 140);
  if (!raw || raw === '.' || raw === '..') return fallback;
  return raw;
}

function errorFromPayload(payload, status) {
  let message = '请求未能完成，请稍后重试。';
  if (status === 401) message = '登录状态已失效，请重新登录工作台。';
  else if (status === 403 || payload?.code === 4003) message = '当前账号无权执行该操作。';
  else if (payload?.message) message = cleanText(payload.message, 180) || message;
  return new RequestError(message, {
    status,
    code: payload?.code ?? null,
    data: payload?.data && typeof payload.data === 'object' ? payload.data : null,
    serverMessage: cleanText(payload?.message, 500),
  });
}

export function formatError(error) {
  if (error instanceof RequestError) return error.message;
  return '操作未完成，请稍后重试。';
}

export function isAiDraftReport(report = {}) {
  return report?.trigger_source === 'ai_draft';
}

export function canManageReports(roleCode, demoMode = false) {
  if (demoMode) return true;
  return roleCode === 'admin' || roleCode === 'manager';
}

export function validateAiDraftDate(value) {
  const text = String(value || '');
  if (!/^\d{4}-\d{2}-\d{2}$/.test(text)) return false;
  const parsed = new Date(`${text}T00:00:00Z`);
  return !Number.isNaN(parsed.getTime()) && parsed.toISOString().slice(0, 10) === text;
}

export function auditStatusLabel(status) {
  const key = cleanText(status, 30).toLowerCase();
  return ({ approved: '已通过', pending: '待审核', rejected: '已拒绝', denied: '已拒绝', blocked: '已拦截' })[key] || cleanText(key, 30) || '未提供';
}

export function aiRunFromReport(report = {}) {
  const candidates = [report?.ai_run, report?.report_content?.ai_run, report?.report_content?.ai_report?.ai_run];
  return candidates.find((item) => item && typeof item === 'object') || null;
}

/**
 * 把真实接口或演示 store 的失败转为可直接展示的文案。
 * 只展示错误体中的结构化状态，不把任何上游原文写入页面。
 */
export function aiFailureDetails(error, { demoMode = false } = {}) {
  const data = error?.data && typeof error.data === 'object' ? error.data : {};
  const run = data.ai_run && typeof data.ai_run === 'object' ? data.ai_run : null;
  const audit = data.audit && typeof data.audit === 'object'
    ? data.audit
    : (run?.audit && typeof run.audit === 'object' ? run.audit : null);
  const status = Number(error?.status) || 0;
  const code = error?.code ?? (error instanceof RequestError ? error.code : null);
  const message = cleanText(error?.serverMessage || (error instanceof RequestError ? error.message : ''), 500);
  const demoHint = demoMode ? '（演示模拟，未调用真实服务）' : '';
  if (status === 401) {
    return { kind: 'auth', title: '登录状态已失效', detail: '请重新登录工作台后再生成 AI 草稿。', notice: '登录状态已失效，请重新登录工作台。' };
  }
  if (audit || data.ai_verified === true || run) {
    const auditStatus = cleanText(audit?.audit_status, 30).toLowerCase();
    if (auditStatus && auditStatus !== 'approved') {
      return {
        kind: 'blocked',
        title: '独立审计未放行，草稿未保存',
        detail: `${demoMode ? '演示模拟：' : ''}AI 内容已生成并通过结构与引用校验，但独立审计没有明确批准，因此未写入报告列表。`,
        notice: '独立审计未放行，本次 AI 草稿未保存。',
        audit,
        run,
      };
    }
    return {
      kind: 'validation',
      title: 'AI 草稿未保存',
      detail: message || `保存前的校验或审计未通过，本次草稿未写入。${demoHint}`,
      notice: 'AI 草稿未保存，请查看失败说明。',
      audit,
      run,
    };
  }
  if (data.draft_saved === false && (data.workflow_run_id || data.ai_run || /校验/.test(message))) {
    return {
      kind: 'validation',
      title: 'AI 内容未通过校验，草稿未保存',
      detail: `${message || '服务端未接受工作流返回的内容，请稍后重试。'}${demoHint}`,
      notice: 'AI 草稿未通过校验，未保存。',
      audit,
      run,
    };
  }
  if (/尚未配置|未配置/.test(message)) {
    return {
      kind: 'config',
      title: 'AI 草稿服务尚未配置',
      detail: '服务端缺少 Dify 应用配置，请联系管理员；本次没有生成或保存草稿。',
      notice: 'AI 草稿服务尚未配置，未保存草稿。',
    };
  }
  if (code === 4003 || status === 403) {
    return { kind: 'forbidden', title: '当前无法生成 AI 草稿', detail: message || '当前账号没有生成该类报告的权限。', notice: message || '当前无法生成 AI 草稿。' };
  }
  return {
    kind: 'error',
    title: '生成未完成，草稿未保存',
    detail: message || '报告服务暂时未能完成请求，请稍后重试。',
    notice: message || '生成未完成，草稿未保存。',
  };
}

function currentToken() {
  try {
    return window.sessionStorage.getItem(WORKBENCH_SESSION_KEY)?.trim() || '';
  } catch {
    return '';
  }
}

async function requestRemote(path, { method = 'GET', body, signal } = {}) {
  const token = currentToken();
  if (!token) throw new RequestError('登录状态已失效，请重新登录工作台。', { status: 401 });
  let response;
  try {
    response = await fetch(`${API_ROOT}${path}`, {
      method,
      headers: {
        'X-Session-Token': token,
        ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
      cache: 'no-store',
    });
  } catch (error) {
    if (error?.name === 'AbortError') throw error;
    throw new RequestError('无法连接报告服务，请稍后重试。', { status: 0 });
  }
  let payload = null;
  try {
    payload = await response.json();
  } catch {
    // 非 JSON 响应在下方转为可读错误。
  }
  if (!response.ok || !payload || payload.code !== 0) {
    throw errorFromPayload(payload, response.status);
  }
  return payload.data;
}

async function requestDownloadRemote(path, { signal } = {}) {
  const token = currentToken();
  if (!token) throw new RequestError('登录状态已失效，请重新登录工作台。', { status: 401 });
  let response;
  try {
    response = await fetch(`${API_ROOT}${path}`, {
      headers: { 'X-Session-Token': token },
      signal,
      cache: 'no-store',
    });
  } catch (error) {
    if (error?.name === 'AbortError') throw error;
    throw new RequestError('无法连接报告服务，请稍后重试。', { status: 0 });
  }
  const contentType = response.headers.get('content-type') || '';
  if (!response.ok || contentType.includes('application/json')) {
    let payload = null;
    try {
      payload = await response.json();
    } catch {
      // 非 JSON 错误使用统一提示。
    }
    throw errorFromPayload(payload, response.status);
  }
  return response;
}

/**
 * 答辩演示模式的本地数据入口：不抓包、不发请求。
 * 路径形式与真实报告接口一致，所有变更只作用于本次页面内存。
 */
async function requestLocal(store, path, { method = 'GET', body } = {}) {
  const target = new URL(path, 'https://demo.local');
  const pathname = target.pathname.replace(/\/+$/, '') || '/';
  const verb = String(method).toUpperCase();
  let match;
  try {
    if (pathname === '/reports' && verb === 'GET') {
      return store.listReports(target.search.slice(1));
    }
    if ((match = /^\/reports\/(\d+)$/.exec(pathname)) && verb === 'GET') {
      return store.getReport(Number(match[1]));
    }
    if ((match = /^\/reports\/(\d+)\/confirm$/.exec(pathname)) && verb === 'POST') {
      return store.confirmReport(Number(match[1]));
    }
    if ((match = /^\/reports\/(\d+)\/rerun$/.exec(pathname)) && verb === 'POST') {
      return store.rerunReport(Number(match[1]));
    }
    if (pathname === '/ai-drafts' && verb === 'POST') {
      return store.generateAiDraft(body || {});
    }
    if (/^\/reports\/\d+\/export$/.test(pathname)) {
      throw new RequestError('答辩演示模式不生成 PDF / Excel 文件；需要导出时请切换到真实数据。', { status: 409 });
    }
    if (pathname === '/schedules' && verb === 'GET') {
      return store.listSchedules();
    }
    if ((match = /^\/schedules\/(\d+)$/.exec(pathname)) && verb === 'PATCH') {
      return store.toggleSchedule(Number(match[1]), body?.status);
    }
    if ((match = /^\/schedules\/(\d+)\/run$/.exec(pathname)) && verb === 'POST') {
      return store.runSchedule(Number(match[1]));
    }
  } catch (error) {
    if (error instanceof RequestError) throw error;
    const message = cleanText(error?.message || '演示操作未完成，请重试。', 500);
    throw new RequestError(message, {
      status: 409,
      code: error?.code ?? null,
      data: error?.data ?? null,
      serverMessage: message,
    });
  }
  throw new RequestError('答辩演示模式暂不支持该操作。', { status: 404 });
}

let styleInjected = false;
function ensureStyle() {
  if (styleInjected || typeof document === 'undefined') return;
  styleInjected = true;
  if (document.querySelector('link[data-junjie-report-center]')) return;
  const link = document.createElement('link');
  link.rel = 'stylesheet';
  link.href = `${INTEGRATION_ROOT}/report-center.css?v=${encodeURIComponent(REPORT_UI_VERSION)}`;
  link.dataset.junjieReportCenter = REPORT_UI_VERSION;
  document.head.append(link);
}

function pauseWithSignal(milliseconds, signal) {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(Object.assign(new Error('Aborted'), { name: 'AbortError' }));
      return;
    }
    const onAbort = () => {
      clearTimeout(timer);
      reject(Object.assign(new Error('Aborted'), { name: 'AbortError' }));
    };
    const timer = setTimeout(() => {
      signal?.removeEventListener('abort', onAbort);
      resolve();
    }, milliseconds);
    signal?.addEventListener('abort', onAbort, { once: true });
  });
}

/**
 * 工作台页面的扩展渲染函数：reportCenter(root, ctx)。
 * 返回一个清理函数，路由离开时可移除仍在加载的请求。
 */
export function reportCenter(root, ctx = {}) {
  if (!(root instanceof Element)) throw new TypeError('reportCenter 需要一个挂载节点');
  ensureStyle();
  const abortController = new AbortController();
  const signal = abortController.signal;
  const fullDemo = (() => { try { return localStorage.getItem('junjie.workbench.fullDemo') === '1' } catch { return false } })();
  const demoMode = isDemoMode() || fullDemo;
  const demoStore = demoMode ? createDemoReportStore() : null;
  const canManage = canManageReports(ctx?.role, demoMode);
  const request = (path, options) => (demoStore ? requestLocal(demoStore, path, options) : requestRemote(path, options));
  const requestDownload = (path, options) => (demoStore
    ? Promise.reject(new RequestError('答辩演示模式不生成 PDF / Excel 文件；需要导出时请切换到真实数据。', { status: 409 }))
    : requestDownloadRemote(path, options));
  const contextSignal = ctx?.signal;
  if (contextSignal) {
    if (contextSignal.aborted) abortController.abort();
    else contextSignal.addEventListener('abort', () => abortController.abort(), { once: true });
  }

  let noticeElement;
  let contentElement;
  let reportsTab;
  let schedulesTab;
  let aiTab;
  let noticeId = 0;
  let aiRequestController = null;
  let aiSeq = 0;
  let aiElapsedTimer = null;

  const state = {
    view: 'reports',
    filter: canManage ? 'all' : 'formal',
    page: 1,
    pages: 0,
    total: 0,
    items: [],
    reportsLoading: true,
    reportsError: '',
    selectedId: null,
    detail: null,
    detailLoading: false,
    detailError: '',
    schedules: [],
    schedulesPage: 1,
    schedulesPages: 0,
    schedulesTotal: 0,
    schedulesLoading: false,
    schedulesError: '',
    aiType: 'daily_summary',
    aiDates: Object.fromEntries(AI_DRAFT_TYPES.map((item) => [item.value, item.defaultDate])),
    aiOutcome: 'approved',
    aiRunning: false,
    aiElapsed: 0,
    aiFailure: null,
    notice: { text: '', kind: 'info' },
  };
  let reportSeq = 0;
  let detailSeq = 0;
  let scheduleSeq = 0;

  function node(tag, attrs = {}, ...children) {
    const element = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs || {})) {
      if (value === null || value === undefined || value === false) continue;
      if (key === 'class') element.className = value;
      else if (key === 'dataset') Object.assign(element.dataset, value);
      else if (key === 'style') element.setAttribute('style', value);
      else if (key.startsWith('on') && typeof value === 'function') {
        element.addEventListener(key.slice(2).toLowerCase(), value);
      } else element.setAttribute(key, String(value));
    }
    for (const child of children.flat()) {
      if (child === null || child === undefined || child === false) continue;
      element.append(child instanceof Node ? child : document.createTextNode(String(child)));
    }
    return element;
  }

  function button(label, attrs = {}) {
    return node('button', { type: 'button', class: 'jj-btn', ...attrs }, label);
  }

  function setNotice(text, kind = 'info') {
    state.notice = { text: text || '', kind };
    if (!noticeElement) return;
    noticeElement.id = noticeElement.id || 'jj-report-notice';
    noticeElement.dataset.kind = kind;
    noticeElement.textContent = text || '';
    noticeElement.hidden = !text;
    noticeElement.setAttribute('role', kind === 'error' ? 'alert' : 'status');
    if (text) {
      noticeElement.scrollIntoView({
        block: 'nearest',
        behavior: window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches ? 'auto' : 'smooth',
      });
    }
  }

  function stamp(stage, { aiDraft = false } = {}) {
    const known = ['formal', 'formal_history', 'draft', 'failed', 'generating'].includes(stage);
    if (aiDraft) {
      return node('span', { class: 'jj-badge jj-badge-ai-draft', dataset: { stage: 'ai-draft' } }, 'AI 草稿 · 非正式');
    }
    return node('span', { class: `jj-badge jj-badge-${known ? stage : 'neutral'}`, dataset: { stage } }, stageLabel(stage));
  }

  async function confirmAction({ title, body, confirmLabel, tone = 'accent', busyLabel = '处理中…' }) {
    return new Promise((resolve) => {
      let settled = false;
      const titleId = `jj-confirm-title-${++noticeId}`;
      const dialog = node('dialog', { class: 'jj-dialog', 'aria-labelledby': titleId });
      const finish = (value) => {
        if (settled) return;
        settled = true;
        if (dialog.open) dialog.close();
        dialog.remove();
        resolve(value);
      };
      const cancel = button('取消', { onclick: () => finish(false) });
      const ok = button(confirmLabel, {
        class: `jj-btn ${tone === 'quiet' ? '' : tone === 'accent' ? 'jj-btn-accent' : 'jj-btn-primary'}`.trim(),
        onclick: () => finish(true),
      });
      dialog.append(
        node(
          'div',
          { class: 'jj-dialog-inner' },
          node('h3', { id: titleId }, title),
          node('p', {}, body),
          node('div', { class: 'jj-dialog-actions' }, cancel, ok),
        ),
      );
      dialog.addEventListener('cancel', (event) => {
        event.preventDefault();
        finish(false);
      });
      dialog.addEventListener('click', (event) => {
        if (event.target === dialog) finish(false);
      });
      root.append(dialog);
      if (typeof dialog.showModal === 'function') {
        dialog.showModal();
        cancel.focus();
      } else {
        dialog.remove();
        finish(window.confirm(`${title}\n\n${body}\n\n${busyLabel}`));
      }
    });
  }

  async function withBusy(control, busyLabel, work) {
    if (control?.disabled) return;
    const priorLabel = control?.textContent;
    if (control) {
      control.disabled = true;
      control.textContent = busyLabel;
      control.setAttribute('aria-busy', 'true');
    }
    try {
      await work();
    } finally {
      if (control?.isConnected) {
        control.disabled = false;
        control.textContent = priorLabel;
        control.removeAttribute('aria-busy');
      }
    }
  }

  function paintTabs() {
    reportsTab.setAttribute('aria-selected', String(state.view === 'reports'));
    if (schedulesTab) schedulesTab.setAttribute('aria-selected', String(state.view === 'schedules'));
    if (aiTab) aiTab.setAttribute('aria-selected', String(state.view === 'ai'));
  }

  function paintContent() {
    if (signal.aborted) return;
    contentElement.setAttribute('aria-labelledby', state.view === 'reports' ? 'jj-tab-reports' : state.view === 'ai' ? 'jj-tab-ai' : 'jj-tab-schedules');
    if (state.view === 'schedules') contentElement.replaceChildren(renderSchedules());
    else if (state.view === 'ai') contentElement.replaceChildren(renderAiDraft());
    else if (state.selectedId !== null) contentElement.replaceChildren(renderDetail());
    else contentElement.replaceChildren(renderReportList());
  }

  function stateBox(title, detail, options = {}) {
    return node(
      'div',
      { class: `jj-state${options.error ? ' jj-state-error' : ''}`, role: options.error ? 'alert' : undefined },
      options.loading ? node('span', { class: 'jj-skeleton', 'aria-hidden': 'true' }) : null,
      options.loading ? node('span', { class: 'jj-skeleton jj-skeleton-short', 'aria-hidden': 'true' }) : null,
      node('strong', {}, title),
      detail ? node('span', {}, detail) : null,
      options.retry ? button('重试', { class: 'jj-btn jj-btn-small', onclick: options.retry }) : null,
    );
  }

  function renderReportList() {
    const view = node('section', { class: 'jj-view', 'aria-labelledby': 'jj-reports-heading' });
    const select = node('select', { 'aria-label': '筛选报告', dataset: { action: 'report-filter' } });
    const availableFilters = canManage ? REPORT_FILTERS : REPORT_FILTERS.filter((option) => option.value === 'formal');
    for (const option of availableFilters) {
      select.append(
        node('option', { value: option.value, selected: option.value === state.filter ? 'selected' : null }, option.label),
      );
    }
    select.value = state.filter;
    select.addEventListener('change', () => {
      state.filter = select.value;
      state.page = 1;
      loadReports();
    });
    view.append(
      node(
        'div',
        { class: 'jj-section-head' },
        node('div', {}, node('h3', { id: 'jj-reports-heading' }, '报告列表'), node('span', { class: 'jj-count' }, state.reportsLoading ? '正在读取…' : `共 ${state.total} 份 · 第 ${state.page} / ${Math.max(state.pages, 1)} 页`)),
        node(
          'div',
          { class: 'jj-filters' },
          node('label', { class: 'jj-filter-label' }, '查看', select),
          button('刷新', { class: 'jj-btn jj-btn-small', onclick: () => loadReports() }),
        ),
      ),
    );
    if (state.reportsLoading) {
      view.append(stateBox('正在读取报告…', demoMode ? '正在生成本页的随机演示报告，不会查询数据库。' : '正在从报告服务获取当前账号可见的报告。', { loading: true }));
      return view;
    }
    if (state.reportsError) {
      view.append(stateBox('报告暂时无法加载', state.reportsError, { error: true, retry: () => loadReports() }));
      return view;
    }
    if (!state.items.length) {
      const emptyText = state.filter === 'all'
        ? '当前没有可查看的报告。'
        : '当前筛选条件下没有报告，可切换筛选或稍后刷新。';
      view.append(stateBox('这里还没有报告', emptyText));
      return view;
    }
    const tbody = node('tbody');
    for (const report of state.items) {
      const stage = stageOf(report);
      const version = Number(report.is_formal) === 1 && report.version_no
        ? `v${report.version_no}`
        : '未归档';
      const open = button('查看详情', {
        class: 'jj-btn jj-btn-small',
        dataset: { action: 'view-report', reportId: String(report.id) },
        onclick: () => openDetail(report.id),
      });
      tbody.append(
        node(
          'tr',
          { dataset: { reportId: String(report.id) } },
          node('td', { class: 'jj-title-cell', dataset: { label: '报告' } }, reportDisplayTitle(report)),
          node('td', { dataset: { label: '类型' } }, typeLabel(report.report_type)),
          node('td', { dataset: { label: '统计周期' } }, reportPeriod(report)),
          node('td', { dataset: { label: '状态' } }, stamp(stage, { aiDraft: isAiDraftReport(report) })),
          node('td', { dataset: { label: '版本' } }, version),
          node('td', { class: 'jj-action-cell' }, open),
        ),
      );
    }
    view.append(
      node(
        'div',
        { class: 'jj-table-wrap' },
        node(
          'table',
          { class: 'jj-table' },
          node('thead', {}, node('tr', {}, ...['报告', '类型', '统计周期', '状态', '版本', '操作'].map((label) => node('th', { scope: 'col' }, label)))),
          tbody,
        ),
      ),
    );
    if (state.pages > 1) {
      view.append(
        node(
          'nav',
          { class: 'jj-pagination', 'aria-label': '报告分页' },
          button('← 上一页', {
            class: 'jj-btn jj-btn-small',
            disabled: state.page <= 1 ? 'disabled' : null,
            onclick: () => {
              if (state.page > 1) {
                state.page -= 1;
                loadReports();
              }
            },
          }),
          node('span', {}, `${state.page} / ${state.pages}`),
          button('下一页 →', {
            class: 'jj-btn jj-btn-small',
            disabled: state.page >= state.pages ? 'disabled' : null,
            onclick: () => {
              if (state.page < state.pages) {
                state.page += 1;
                loadReports();
              }
            },
          }),
        ),
      );
    }
    return view;
  }

  async function loadReports({ background = false } = {}) {
    const seq = ++reportSeq;
    state.reportsLoading = true;
    state.reportsError = '';
    if (!background && state.view === 'reports' && state.selectedId === null) paintContent();
    const query = new URLSearchParams({ page: String(state.page), page_size: '10' });
    if (state.filter === 'formal') {
      query.set('is_formal', '1');
      query.set('is_current', '1');
    } else if (state.filter === 'draft') query.set('is_formal', '0');
    else if (state.filter === 'failed') query.set('status', 'failed');
    try {
      const data = await request(`/reports?${query.toString()}`, { signal });
      if (seq !== reportSeq) return;
      state.items = Array.isArray(data?.items) ? data.items : [];
      state.total = Number(data?.total) || 0;
      state.page = Number(data?.page) || state.page;
      state.pages = Number(data?.pages) || 0;
    } catch (error) {
      if (error?.name === 'AbortError' || seq !== reportSeq) return;
      state.reportsError = formatError(error);
      state.items = [];
      state.total = 0;
      state.pages = 0;
    } finally {
      if (seq === reportSeq) {
        state.reportsLoading = false;
        if (state.view === 'reports' && state.selectedId === null) paintContent();
      }
    }
  }

  function openDetail(reportId) {
    state.selectedId = Number(reportId);
    state.detail = null;
    state.detailError = '';
    state.detailLoading = true;
    paintContent();
    loadDetail(state.selectedId);
  }

  async function loadDetail(reportId) {
    const seq = ++detailSeq;
    state.detailLoading = true;
    state.detailError = '';
    if (state.view === 'reports' && state.selectedId === reportId) paintContent();
    try {
      const data = await request(`/reports/${reportId}`, { signal });
      if (seq !== detailSeq || state.view !== 'reports' || state.selectedId !== reportId) return;
      state.detail = data;
    } catch (error) {
      if (error?.name === 'AbortError' || seq !== detailSeq) return;
      state.detailError = formatError(error);
    } finally {
      if (seq === detailSeq) {
        state.detailLoading = false;
        if (state.view === 'reports' && state.selectedId === reportId) paintContent();
      }
    }
  }

  function backToList() {
    state.selectedId = null;
    state.detail = null;
    state.detailError = '';
    detailSeq += 1;
    paintContent();
    loadReports({ background: true });
  }

  function reportSummaryText(detail) {
    const summary = detail?.report_content?.summary;
    if (typeof summary === 'string') return plainText(summary);
    if (summary && typeof summary === 'object') {
      for (const key of ['text', 'conclusion', 'overview']) {
        if (typeof summary[key] === 'string') return plainText(summary[key]);
      }
    }
    return '';
  }

  function renderCaliber(caliber) {
    if (!caliber || typeof caliber !== 'object') return null;
    const notes = Array.isArray(caliber.notes) ? caliber.notes.filter((item) => typeof item === 'string') : [];
    const formulas = Array.isArray(caliber.formulas) ? caliber.formulas.filter((item) => item && typeof item === 'object') : [];
    const tables = Array.isArray(caliber.source_tables) ? caliber.source_tables : [];
    if (!notes.length && !formulas.length && !tables.length && !caliber.scope) return null;
    const body = node('div', { class: 'jj-caliber-body' });
    if (caliber.scope) body.append(node('p', {}, `统计范围：${cleanText(caliber.scope, 80)}`));
    if (tables.length) {
      body.append(
        node('h4', {}, '来源表'),
        node('div', { class: 'jj-chips' }, ...tables.map((table) => node('span', { class: 'jj-chip' }, cleanText(table, 70)))),
      );
    }
    if (notes.length) {
      body.append(node('h4', {}, '口径说明'));
      body.append(node('ul', {}, ...notes.map((note) => node('li', {}, plainText(note, 800)))));
    }
    if (formulas.length) {
      body.append(node('h4', {}, `指标公式（${formulas.length}）`));
      body.append(
        node(
          'div',
          { class: 'jj-formula-list' },
          ...formulas.map((formula) => {
            const head = `${cleanText(formula.name, 70) || cleanText(formula.metric_key, 70)}${formula.unit ? `（${cleanText(formula.unit, 20)}）` : ''}`;
            return node(
              'div',
              { class: 'jj-formula' },
              node('strong', {}, head),
              formula.source_table ? node('span', { class: 'jj-chip' }, cleanText(formula.source_table, 120)) : null,
              node('code', {}, plainText(formula.formula, 1200) || '未提供公式'),
            );
          }),
        ),
      );
    }
    return node('details', { class: 'jj-caliber', dataset: { section: 'caliber' } }, node('summary', {}, '统计口径、公式与来源表'), body);
  }

  function renderAiRunRecord(detail) {
    const run = aiRunFromReport(detail);
    if (!run) return null;
    const validation = run.validation && typeof run.validation === 'object' ? run.validation : {};
    const audit = run.audit && typeof run.audit === 'object' ? run.audit : {};
    const entries = [
      ['工作流运行 ID', cleanText(run.workflow_run_id, 120) || '未提供'],
      ['主生成模型', cleanText(run.primary_model, 100) || '未提供'],
      ['结构与引用校验', validation.passed === true ? '已通过；数字声明未逐项复算' : '未提供通过结论'],
      ['独立审计结论', auditStatusLabel(audit.audit_status)],
      ['审计模型', cleanText(audit.audit_model, 100) || '未提供'],
      ['审计风险级别', cleanText(audit.risk_level, 40) || '未提供'],
      ['审计记录 ID', audit.audit_log_id !== undefined && audit.audit_log_id !== null ? cleanText(audit.audit_log_id, 40) : '未提供'],
      ['审计说明', cleanText(audit.audit_reason, 260) || '未提供'],
    ];
    return node(
      'section',
      { class: 'jj-ai-run-record', dataset: { section: 'ai-run-record' } },
      node('div', { class: 'jj-ai-run-head' }, node('h4', {}, 'AI 生成与审核记录'), node('span', { class: 'jj-chip' }, detail.demo ? '演示模拟 · 非真实审计' : '服务端保存的审核信息')),
      node('dl', { class: 'jj-ai-run-grid' }, ...entries.map(([label, value]) => node('div', {}, node('dt', {}, label), node('dd', {}, value)))),
      node('p', { class: 'jj-hint' }, detail.demo
        ? '以上是浏览器内的演示流程记录，不来自 Dify 或独立审计服务。'
        : '页面只展示服务端随草稿保存的生成与审核记录；数字声明尚未逐项独立复算。'),
    );
  }

  function renderDetail() {
    const view = node('section', { class: 'jj-view jj-detail', 'aria-label': '报告详情' });
    const back = button('← 返回报告列表', { class: 'jj-btn jj-btn-small jj-btn-quiet jj-back', onclick: backToList });
    view.append(back);
    if (state.detailLoading) {
      view.append(stateBox('正在加载报告详情…', '正文、版本信息与操作权限会一起返回。', { loading: true }));
      return view;
    }
    if (state.detailError || !state.detail) {
      view.append(stateBox('报告详情暂时无法加载', state.detailError || '请稍后重试。', { error: true, retry: () => loadDetail(state.selectedId) }));
      return view;
    }
    const detail = state.detail;
    const stage = stageOf(detail);
    const aiDraft = isAiDraftReport(detail);
    const sharedReadOnly = !demoMode && !canManage && detail.permissions?.personal_details_redacted === true;
    // AI 草稿只供人工审阅：即使后端对日报返回 can_confirm，也不在工作台提供正式化、重跑或导出。
    const permissions = aiDraft ? {} : (detail.permissions || {});
    const version = aiDraft
      ? 'AI 草稿 · 未分配正式版本'
      : Number(detail.is_formal) === 1 && detail.version_no ? `正式 v${detail.version_no}` : '草稿 · 未分配正式版本';
    const actions = node('div', { class: 'jj-actions', dataset: { section: 'detail-actions' } });
    let confirmButton = null;
    let rerunButton = null;
    let pdfButton = null;
    let excelButton = null;
    if (permissions.can_confirm === true) {
      confirmButton = button('确认为正式版', {
        class: 'jj-btn jj-btn-accent',
        dataset: { action: 'confirm-report' },
        onclick: () => confirmReport(detail, confirmButton),
      });
      actions.append(confirmButton);
    }
    if (permissions.can_rerun === true) {
      rerunButton = button('重新生成草稿', {
        class: 'jj-btn',
        dataset: { action: 'rerun-report' },
        onclick: () => rerunReport(detail, rerunButton),
      });
      actions.append(rerunButton);
    }
    if (permissions.can_export === true) {
      pdfButton = button('导出 PDF', {
        class: 'jj-btn jj-btn-primary',
        dataset: { action: 'export-report', format: 'pdf' },
        onclick: () => downloadReport(detail, 'pdf', pdfButton),
      });
      excelButton = button('导出 Excel', {
        class: 'jj-btn',
        dataset: { action: 'export-report', format: 'xlsx' },
        onclick: () => downloadReport(detail, 'xlsx', excelButton),
      });
      actions.append(pdfButton, excelButton);
    }
    view.append(
      node(
        'div',
        { class: 'jj-detail-head' },
        node(
          'div',
          { class: 'jj-detail-title' },
          node('h3', {}, reportDisplayTitle(detail)),
          node('div', { class: 'jj-badges' }, stamp(stage, { aiDraft }), Number(detail.is_formal) === 1 && Number(detail.is_current) !== 1 ? node('span', { class: 'jj-badge jj-badge-neutral' }, '历史版本') : null),
        ),
        node(
          'dl',
          { class: 'jj-meta' },
          node('div', {}, node('dt', {}, '报告编号'), node('dd', {}, `#${detail.id}`)),
          node('div', {}, node('dt', {}, '报告类型'), node('dd', {}, typeLabel(detail.report_type))),
          node('div', {}, node('dt', {}, '统计周期'), node('dd', {}, reportPeriod(detail))),
          node('div', {}, node('dt', {}, '版本'), node('dd', {}, version)),
          node('div', {}, node('dt', {}, '生成时间'), node('dd', {}, formatWhen(detail.create_time))),
          node('div', {}, node('dt', {}, '数据范围'), node('dd', {}, cleanText(detail.department_scope, 80) || '全公司')),
        ),
        actions.childNodes.length ? actions : null,
      ),
    );
    const aiRecord = aiDraft ? renderAiRunRecord(detail) : null;
    if (aiRecord) view.append(aiRecord);
    if (sharedReadOnly) view.append(node('p', { class: 'jj-note jj-note-ai', dataset: { section: 'shared-readonly' } }, '共享只读视图：当前账号仅可查看正式发布的聚合报告，人员姓名、部门与个人明细已隐藏；本页不提供确认、重跑或导出。'));
    if (!actions.childNodes.length) {
      if (aiDraft) view.append(node('p', { class: 'jj-note jj-note-ai' }, demoMode
        ? '这是答辩演示模式下模拟生成的 AI 草稿，只保存在当前页面内存中，未调用工作流、未写入数据库。刷新后恢复初始演示数据。'
        : '这是一份由 AI 工作流生成的预览草稿，已保存为非正式记录，仅供人工审阅。本页不提供确认、正式化、重新生成或导出入口；需要正式报告时，请由管理员在权限范围内走正式报告流程。'));
      else if (stage === 'formal' && !sharedReadOnly) view.append(node('p', { class: 'jj-note' }, '当前报告已归档，此账号可查看；确认、重跑和导出入口由服务端权限决定。'));
      else if (stage === 'draft' && detail.status === 'completed') view.append(node('p', { class: 'jj-note' }, '这份草稿当前为只读。后端目前只为“员工日报汇总”开放确认与重跑；其他报告类型可继续查看已有内容。'));
      else if (stage === 'failed') view.append(node('p', { class: 'jj-note jj-note-warn' }, '本次报告生成失败，没有可导出的正式内容。可返回列表查看其它报告。'));
      else if (stage === 'generating') view.append(node('p', { class: 'jj-note' }, demoMode ? '这是用于展示版式的“生成中”演示状态，不会真正完成后台任务。' : '报告仍在生成中，完成后可回到列表刷新查看。'));
    }
    if (detail.status === 'failed') {
      view.append(node('p', { class: 'jj-note jj-note-warn' }, `失败原因：${cleanText(detail.error_message, 260) || '服务端未提供具体原因，请稍后重试或联系管理员。'}`));
      return view;
    }
    if (detail.status === 'generating') {
      view.append(stateBox('报告正在生成', demoMode ? '演示数据保持“生成中”状态以便展示；不会写入数据库，请返回列表查看其它报告。' : '生成期间不能确认或导出，请稍后刷新报告列表。'));
      return view;
    }
    const summaryText = reportSummaryText(detail);
    if (summaryText) {
      view.append(node('section', { class: 'jj-summary-box', dataset: { section: 'summary' } }, node('h4', {}, '报告摘要'), node('p', {}, summaryText)));
    }
    const html = typeof detail.report_html === 'string' ? detail.report_html.trim() : '';
    if (html) {
      const iframe = node('iframe', { title: '报告正文预览', sandbox: 'allow-same-origin', referrerpolicy: 'no-referrer', loading: 'lazy' });
      iframe.addEventListener('load', () => {
        try {
          const doc = iframe.contentDocument;
          if (!doc) return;
          const height = Math.max(doc.documentElement?.scrollHeight || 0, doc.body?.scrollHeight || 0) + 28;
          iframe.style.height = `${Math.min(Math.max(height, 250), 1400)}px`;
        } catch {
          // 某些浏览器在沙箱下不暴露文档高度，保留默认高度。
        }
      });
      iframe.srcdoc = html;
      view.append(
        node(
          'section',
          { class: 'jj-preview', dataset: { section: 'report-preview' } },
          node('div', { class: 'jj-preview-bar' }, node('span', {}, '报告正文预览'), node('span', {}, '脚本已禁用 · 不执行正文内交互')),
          iframe,
        ),
      );
    } else {
      view.append(node('p', { class: 'jj-note' }, '这份报告未包含 HTML 正文，以上为服务端保存的报告摘要。'));
    }
    const caliber = renderCaliber(detail.sql_caliber);
    if (caliber) view.append(caliber);
    return view;
  }

  async function confirmReport(detail, trigger) {
    const ok = await confirmAction({
      title: '确认转为正式版本？',
      body: demoMode
        ? `将在当前浏览器会话中把《${reportDisplayTitle(detail)}》（#${detail.id}）模拟确认为正式版，原正式版会变为历史版本。这是答辩演示，不会写入数据库。`
        : `将把《${reportDisplayTitle(detail)}》（#${detail.id}）确认为正式版。服务端会分配正式版本号并切换当前版本，历史记录仍会保留；本次操作会真实写入数据库。`,
      confirmLabel: '二次确认：转正式版',
      tone: 'accent',
    });
    if (!ok) return;
    await withBusy(trigger, '正在确认…', async () => {
      try {
        const updated = await request(`/reports/${detail.id}/confirm`, { method: 'POST', signal });
        state.selectedId = detail.id;
        state.detail = updated && typeof updated === 'object' ? updated : detail;
        state.detailLoading = false;
        state.detailError = '';
        const versionText = state.detail.version_no ? `，正式版本 v${state.detail.version_no}` : '';
        setNotice(demoMode ? `演示草稿 #${detail.id} 已在当前会话模拟确认为正式版${versionText}，未写入数据库。` : `报告 #${detail.id} 已确认为正式版${versionText}。`, 'success');
        paintContent();
        loadReports({ background: true });
      } catch (error) {
        if (error?.name !== 'AbortError') setNotice(formatError(error), 'error');
      }
    });
  }

  async function rerunReport(detail, trigger) {
    const ok = await confirmAction({
      title: '按原周期重新生成？',
      body: demoMode
        ? `将在当前浏览器会话中为《${reportDisplayTitle(detail)}》（#${detail.id}）模拟生成一份新的演示草稿，不会覆盖正式版本，也不会写入数据库。`
        : `将按《${reportDisplayTitle(detail)}》（#${detail.id}）的相同周期和范围生成一份新的预览草稿，不会覆盖当前正式版本。本次操作会新增一条报告记录。`,
      confirmLabel: '二次确认：重新生成',
      tone: 'primary',
    });
    if (!ok) return;
    await withBusy(trigger, '正在生成草稿…', async () => {
      try {
        const created = await request(`/reports/${detail.id}/rerun`, { method: 'POST', signal });
        const newId = Number(created?.id);
        if (newId) {
          state.view = 'reports';
          state.selectedId = newId;
          state.detail = created;
          state.detailLoading = false;
          state.detailError = '';
          paintTabs();
          setNotice(demoMode ? `已在本页生成演示草稿 #${newId}，仅本次会话可见，未写入数据库。` : `已生成新的预览草稿报告 #${newId}，当前正式版本未被覆盖。`, 'success');
          paintContent();
          loadReports({ background: true });
        } else {
          setNotice('已提交重新生成请求，请返回列表查看新草稿。', 'success');
          backToList();
        }
      } catch (error) {
        if (error?.name !== 'AbortError') setNotice(formatError(error), 'error');
      }
    });
  }

  async function downloadReport(detail, format, trigger) {
    const busyLabel = format === 'pdf' ? '正在导出 PDF…' : '正在导出 Excel…';
    await withBusy(trigger, busyLabel, async () => {
      try {
        const response = await requestDownload(`/reports/${detail.id}/export?format=${encodeURIComponent(format)}`, { signal });
        const extension = format === 'pdf' ? 'pdf' : 'xlsx';
        const fallback = `report-${detail.id}-v${detail.version_no || 1}.${extension}`;
        const filename = filenameFromDisposition(response.headers.get('content-disposition'), fallback);
        const blob = await response.blob();
        const objectUrl = URL.createObjectURL(blob);
        const anchor = node('a', { href: objectUrl, download: filename, style: 'display:none' });
        document.body.append(anchor);
        anchor.click();
        anchor.remove();
        window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1500);
        setNotice(`已开始下载：${filename}。`, 'success');
      } catch (error) {
        if (error?.name !== 'AbortError') setNotice(formatError(error), 'error');
      }
    });
  }

  function clearAiElapsedTimer() {
    if (aiElapsedTimer !== null) {
      clearInterval(aiElapsedTimer);
      aiElapsedTimer = null;
    }
  }

  function renderAiFailure(failure) {
    const issue = failure && typeof failure === 'object' ? failure : {};
    const run = issue.run && typeof issue.run === 'object' ? issue.run : null;
    const audit = issue.audit && typeof issue.audit === 'object' ? issue.audit : null;
    const card = node('section', {
      class: `jj-ai-result jj-ai-result-${cleanText(issue.kind, 24) || 'error'}`,
      role: 'alert',
      dataset: { section: 'ai-result', status: cleanText(issue.kind, 24) || 'error' },
      'aria-live': 'assertive',
    });
    card.append(node('strong', {}, cleanText(issue.title, 100) || 'AI 草稿未生成'), node('p', {}, cleanText(issue.detail, 500) || '本次没有保存草稿，请稍后重试。'));
    if (run || audit) {
      const validation = run?.validation && typeof run.validation === 'object' ? run.validation : {};
      const auditStatus = audit?.audit_status;
      card.append(
        node(
          'div',
          { class: 'jj-ai-checks', 'aria-label': '本次 AI 草稿处理状态' },
          node('span', { class: 'jj-ai-check is-done' }, '内容生成 · 已返回'),
          node('span', { class: `jj-ai-check ${validation.passed === true ? 'is-done' : 'is-stop'}` }, `结构与引用校验 · ${validation.passed === true ? '通过' : '结果未提供'}`),
          node('span', { class: 'jj-ai-check is-stop' }, `独立审计 · ${auditStatusLabel(auditStatus)}`),
          node('span', { class: 'jj-ai-check is-pending' }, '草稿保存 · 未保存'),
        ),
      );
      const details = [];
      if (run?.workflow_run_id) details.push(['工作流运行 ID', cleanText(run.workflow_run_id, 120)]);
      if (run?.primary_model) details.push(['主生成模型', cleanText(run.primary_model, 100)]);
      if (audit?.audit_model) details.push(['审计模型', cleanText(audit.audit_model, 100)]);
      if (audit?.risk_level) details.push(['审计风险级别', cleanText(audit.risk_level, 40)]);
      if (audit?.audit_log_id !== undefined && audit?.audit_log_id !== null) details.push(['审计记录 ID', cleanText(audit.audit_log_id, 40)]);
      if (audit?.audit_reason) details.push(['审计说明', cleanText(audit.audit_reason, 260)]);
      if (details.length) {
        card.append(node('dl', { class: 'jj-ai-failure-meta' }, ...details.map(([label, value]) => node('div', {}, node('dt', {}, label), node('dd', {}, value)))));
      }
      card.append(node('p', { class: 'jj-hint' }, demoMode ? '以上为演示模拟状态：未调用 Dify、未触发独立审计、未写入数据库。' : '以上仅展示已返回的失败状态；本次没有生成可加入报告列表的草稿，可直接人工重试。'));
    }
    return card;
  }

  function renderAiDraft() {
    const selected = AI_DRAFT_TYPES.find((item) => item.value === state.aiType) || AI_DRAFT_TYPES[1];
    const typeName = AI_DRAFT_TYPE_LABELS[selected.value];
    const view = node('section', { class: 'jj-view jj-ai-view', 'aria-labelledby': 'jj-ai-heading', dataset: { section: 'ai-draft' } });
    view.append(
      node(
        'div',
        { class: 'jj-section-head' },
        node('div', {}, node('h3', { id: 'jj-ai-heading' }, 'AI 草稿生成'), node('span', { class: 'jj-count' }, `4 类通用报告 · ${selected.code}`)),
        state.aiRunning ? node('span', { class: 'jj-ai-status-live' }, demoMode ? '演示模拟中' : '工作流处理中') : null,
      ),
      node('p', { class: 'jj-note' }, demoMode
        ? '当前是答辩演示模式：AI 草稿由浏览器按随机种子模拟生成，流程和状态仅用于展示，不调用 Dify、不触发独立审计，也不写入数据库。'
        : '选择一个已发布的通用报告工作流和观察日。服务端会调用 Dify、校验结构与引用，并在独立审计明确批准后仅保存为非正式 AI 草稿。本页不提供 AI 草稿的正式化、重跑或导出。'),
      node(
        'ol',
        { class: 'jj-ai-steps', 'aria-label': 'AI 草稿处理流程' },
        ...['服务端取数', '模型生成', '结构与引用校验', '独立审计后保存'].map((label, index) => node('li', {}, node('span', { class: 'jj-ai-step-index' }, String(index + 1).padStart(2, '0')), node('strong', {}, label))),
      ),
    );
    const form = node('form', { class: 'jj-ai-form', novalidate: 'novalidate' });
    const fieldset = node('fieldset', { class: 'jj-ai-fieldset', disabled: state.aiRunning ? 'disabled' : null });
    fieldset.append(
      node('legend', {}, '选择报告与观察日'),
      node(
        'div',
        { class: 'jj-ai-types', role: 'group', 'aria-label': '可生成的报告类型' },
        ...AI_DRAFT_TYPES.map((item) => button(
          node(
            'span',
            { class: 'jj-ai-type-copy' },
            node('span', { class: 'jj-ai-type-top' }, node('span', { class: 'jj-ai-code' }, item.code), node('strong', {}, AI_DRAFT_TYPE_LABELS[item.value])),
            node('span', { class: 'jj-ai-type-hint' }, item.periodHint),
          ),
          {
            class: 'jj-ai-type',
            dataset: { action: 'ai-type', aiType: item.value },
            'aria-pressed': String(state.aiType === item.value),
            onclick: () => {
              if (state.aiRunning) return;
              state.aiType = item.value;
              state.aiFailure = null;
              paintContent();
              contentElement.querySelector(`[data-action="ai-type"][data-ai-type="${item.value}"]`)?.focus();
            },
          },
        )),
      ),
      node(
        'div',
        { class: 'jj-ai-inputs' },
        node(
          'label',
          { class: 'jj-ai-date' },
          node('span', {}, '观察日'),
          node('input', {
            type: 'date',
            required: 'required',
            value: state.aiDates[selected.value],
            dataset: { action: 'ai-date' },
            'aria-describedby': 'jj-ai-date-hint',
            oninput: (event) => { state.aiDates[selected.value] = event.currentTarget.value; },
          }),
          node('small', { id: 'jj-ai-date-hint' }, `${selected.periodHint}；实际统计周期由服务端确定。`),
        ),
        demoMode ? node(
          'label',
          { class: 'jj-ai-outcome' },
          node('span', {}, '演示结果'),
          node(
            'select',
            {
              value: state.aiOutcome,
              dataset: { action: 'ai-demo-outcome' },
              onchange: (event) => { state.aiOutcome = event.target.value === 'audit_pending' ? 'audit_pending' : 'approved'; },
            },
            node('option', { value: 'approved', selected: state.aiOutcome === 'approved' ? 'selected' : null }, '校验通过、审计放行并模拟保存'),
            node('option', { value: 'audit_pending', selected: state.aiOutcome === 'audit_pending' ? 'selected' : null }, '独立审计未通过、不保存（失败示范）'),
          ),
          node('small', {}, '只影响浏览器内演示，不会触发真实模型或写库。'),
        ) : node('div', { class: 'jj-ai-origin' }, node('strong', {}, '服务端配置'), node('span', {}, 'Dify 应用 API Key 仅保存在后端，浏览器不会读取或保存密钥。')),
      ),
    );
    const generateButton = button(state.aiRunning ? '正在生成…' : (demoMode ? '模拟生成 AI 草稿' : '生成 AI 草稿'), {
      class: 'jj-btn jj-btn-primary jj-ai-submit',
      type: 'submit',
      disabled: state.aiRunning ? 'disabled' : null,
      'aria-busy': state.aiRunning ? 'true' : null,
      dataset: { action: 'generate-ai-draft' },
    });
    fieldset.append(
      node(
        'div',
        { class: 'jj-ai-form-footer' },
        node('p', { class: 'jj-hint' }, demoMode
          ? `本次将模拟：${selected.code}「${typeName}」。生成后可直接查看 AI 草稿与演示审计记录。`
          : `本次将真实调用 ${selected.code}「${typeName}」工作流。模型调用可能产生等待或用量；只有返回内容通过校验且独立审计批准，才会新增一条 AI 草稿。`),
        generateButton,
      ),
    );
    form.append(fieldset);
    form.addEventListener('submit', (event) => {
      event.preventDefault();
      submitAiDraft(generateButton);
    });
    view.append(form);
    if (state.aiRunning) {
      view.append(
        node(
          'div',
          { class: 'jj-ai-progress', role: 'status', 'aria-live': 'polite' },
          node('span', { class: 'jj-ai-spinner', 'aria-hidden': 'true' }),
          node(
            'div',
            {},
            node('strong', {}, demoMode ? '演示模拟正在生成并校验…' : '正在调用已发布工作流并校验…'),
            node('p', {}, demoMode ? '由浏览器在本地模拟，约一秒后返回演示结果，不会访问真实 AI 服务。' : '暂时只显示等待时间，不推断具体推理阶段；若校验或审计未通过，报告不会保存。'),
            node('small', {}, '已等待 ', node('span', { 'data-ai-elapsed': 'elapsed' }, String(state.aiElapsed)), ' 秒'),
          ),
        ),
      );
    }
    if (state.aiFailure) view.append(renderAiFailure(state.aiFailure));
    return view;
  }

  async function submitAiDraft(trigger) {
    if (state.aiRunning) return;
    const selected = AI_DRAFT_TYPES.find((item) => item.value === state.aiType) || AI_DRAFT_TYPES[1];
    const date = String(state.aiDates[selected.value] || '');
    if (!validateAiDraftDate(date)) {
      setNotice('请填写有效的观察日（YYYY-MM-DD）。', 'error');
      contentElement.querySelector('[data-action="ai-date"]')?.focus();
      return;
    }
    const typeName = AI_DRAFT_TYPE_LABELS[selected.value];
    const simulatedFailure = demoMode && state.aiOutcome !== 'approved';
    const ok = await confirmAction({
      title: demoMode ? '模拟生成一份 AI 草稿？' : '调用 Dify 生成 AI 草稿？',
      body: demoMode
        ? `将在当前浏览器内模拟运行 ${selected.code}「${typeName}」，观察日为 ${date}。${simulatedFailure ? '本次演示选择“独立审计未通过”，只展示拦截过程，不会把草稿加入报告列表。' : '本次演示会模拟校验通过、审计批准，并把一份随机 AI 草稿保存到当前页面内存。'}不会调用 Dify、独立审计或真实数据库。`
        : `将使用服务端配置的已发布工作流生成 ${selected.code}「${typeName}」，观察日为 ${date}。只有模型输出通过结构与引用校验且独立审计明确批准，才会保存为非正式 AI 草稿；不会生成正式报告。本次操作会真实调用模型服务。`,
      confirmLabel: demoMode ? '开始演示模拟' : '确认调用并生成',
      tone: 'primary',
    });
    if (!ok || signal.aborted) return;
    const seq = ++aiSeq;
    const controller = new AbortController();
    aiRequestController = controller;
    const onParentAbort = () => controller.abort();
    signal.addEventListener('abort', onParentAbort, { once: true });
    state.aiRunning = true;
    state.aiElapsed = 0;
    state.aiFailure = null;
    setNotice('');
    paintContent();
    const startedAt = Date.now();
    clearAiElapsedTimer();
    aiElapsedTimer = setInterval(() => {
      if (seq !== aiSeq || !state.aiRunning) return;
      state.aiElapsed = Math.floor((Date.now() - startedAt) / 1000);
      const elapsedNode = contentElement.querySelector('[data-ai-elapsed]');
      if (elapsedNode) elapsedNode.textContent = String(state.aiElapsed);
    }, 500);
    try {
      if (demoMode) await pauseWithSignal(950, controller.signal);
      const data = await request('/ai-drafts', {
        method: 'POST',
        body: {
          report_type: selected.value,
          report_date: date,
          ...(demoMode ? { outcome: simulatedFailure ? 'audit_pending' : 'approved' } : {}),
        },
        signal: controller.signal,
      });
      if (seq !== aiSeq || controller.signal.aborted || signal.aborted) return;
      const reportId = Number(data?.report?.id);
      if (!Number.isSafeInteger(reportId) || reportId <= 0) {
        throw new RequestError('服务端未返回有效的草稿编号，请刷新报告列表确认是否已保存。', { status: 502 });
      }
      state.aiRunning = false;
      clearAiElapsedTimer();
      setNotice(demoMode
        ? `演示模拟完成：报告 #${reportId} 已按 AI 草稿流程生成，仅保存在当前页面，未调用 Dify，也未写入数据库。`
        : `AI 草稿 #${reportId} 已生成并通过校验及独立审计，仅保存为非正式草稿。请人工审阅；本页不提供转正式操作。`, 'success');
      state.view = 'reports';
      state.selectedId = reportId;
      state.detail = null;
      state.detailError = '';
      state.detailLoading = true;
      state.filter = 'all';
      state.page = 1;
      paintTabs();
      paintContent();
      loadDetail(reportId);
      loadReports({ background: true });
    } catch (error) {
      if (error?.name === 'AbortError' || seq !== aiSeq || signal.aborted) return;
      state.aiRunning = false;
      clearAiElapsedTimer();
      state.aiFailure = aiFailureDetails(error, { demoMode });
      if (state.view === 'ai') paintContent();
      setNotice(state.aiFailure.notice, 'error');
    } finally {
      signal.removeEventListener('abort', onParentAbort);
      if (seq === aiSeq) {
        clearAiElapsedTimer();
        aiRequestController = null;
      }
    }
    if (trigger?.isConnected) trigger.blur();
  }

  function renderSchedules() {
    const view = node('section', { class: 'jj-view', 'aria-labelledby': 'jj-schedules-heading' });
    view.append(
      node(
        'div',
        { class: 'jj-section-head' },
        node('div', {}, node('h3', { id: 'jj-schedules-heading' }, '报告定时调度'), node('span', { class: 'jj-count' }, state.schedulesLoading ? '正在读取…' : `共 ${state.schedulesTotal} 条 · 第 ${state.schedulesPage} / ${Math.max(state.schedulesPages, 1)} 页`)),
        button('刷新调度', { class: 'jj-btn jj-btn-small', onclick: () => loadSchedules() }),
      ),
      node('p', { class: 'jj-note' }, demoMode
        ? '当前展示的是随机生成的演示调度。可体验启用、停用和立即执行的交互；状态只保存在本页内存，刷新或“换一批”后恢复，不会创建真实任务。'
        : '这里只管理已有的报告调度：启用、停用或立即执行。接收人、周期和范围的修改仍由原有后端接口负责。启用后调度器会按周期执行；停用不会删除已经生成的报告。'),
    );
    if (state.schedulesLoading) {
      view.append(stateBox('正在读取调度…', demoMode ? '正在生成本页的随机演示调度。' : '调度配置与最近执行时间由服务端返回。', { loading: true }));
      return view;
    }
    if (state.schedulesError) {
      view.append(stateBox('调度列表暂时无法加载', state.schedulesError, { error: true, retry: () => loadSchedules() }));
      return view;
    }
    if (!state.schedules.length) {
      view.append(stateBox('暂无报告调度', '当前账号范围内没有可管理的调度任务。'));
      return view;
    }
    const list = node('div', { class: 'jj-sched-list' });
    for (const schedule of state.schedules) {
      const enabled = Number(schedule.status) === 1;
      const runnable = isScheduleRunnable(schedule);
      const toggle = button(enabled ? '停用调度' : '启用调度', {
        class: 'jj-btn jj-btn-small',
        dataset: { action: 'toggle-schedule', scheduleId: String(schedule.id) },
        onclick: () => toggleSchedule(schedule, toggle),
      });
      const run = button(runnable ? '立即执行' : '暂不支持立即执行', {
        class: `jj-btn jj-btn-small${runnable ? ' jj-btn-accent' : ''}`,
        disabled: runnable ? null : 'disabled',
        title: runnable ? '按当前周期与范围立即生成正式当前版本' : '后端目前仅支持全公司口径的员工日报汇总自动执行',
        dataset: { action: 'run-schedule', scheduleId: String(schedule.id) },
        onclick: () => runScheduleNow(schedule, run),
      });
      const actions = node('div', { class: 'jj-sched-actions' }, toggle, run);
      if (!runnable) actions.append(node('span', { class: 'jj-hint' }, '当前自动执行仅支持全公司口径的“员工日报汇总”。'));
      list.append(
        node(
          'article',
          { class: `jj-sched${enabled ? '' : ' is-off'}`, dataset: { scheduleId: String(schedule.id) } },
          node(
            'div',
            { class: 'jj-sched-head' },
            node('div', { class: 'jj-sched-title' }, node('h4', {}, scheduleTitle(schedule)), node('small', {}, `调度 #${schedule.id} · 更新于 ${formatWhen(schedule.update_time)}`)),
            node('div', { class: 'jj-badges' }, enabled ? node('span', { class: 'jj-badge jj-badge-formal' }, '已启用') : node('span', { class: 'jj-badge jj-badge-off' }, '已停用')),
          ),
          node(
            'dl',
            { class: 'jj-sched-grid' },
            node('div', {}, node('dt', {}, '报告类型'), node('dd', {}, typeLabel(schedule.report_type))),
            node('div', {}, node('dt', {}, '执行周期'), node('dd', {}, describeCron(schedule.schedule_cron), ' ', node('code', {}, cleanText(schedule.schedule_cron, 80) || '—'))),
            node('div', {}, node('dt', {}, '数据范围'), node('dd', {}, cleanText(schedule.department_scope, 80) || '全公司')),
            node('div', {}, node('dt', {}, '接收人'), node('dd', {}, recipientsLabel(schedule.recipients))),
            node('div', {}, node('dt', {}, '最近执行'), node('dd', {}, formatWhen(schedule.last_run_time))),
          ),
          actions,
        ),
      );
    }
    view.append(list);
    if (state.schedulesPages > 1) {
      view.append(
        node(
          'nav',
          { class: 'jj-pagination', 'aria-label': '调度分页' },
          button('← 上一页', {
            class: 'jj-btn jj-btn-small',
            disabled: state.schedulesPage <= 1 ? 'disabled' : null,
            onclick: () => {
              if (state.schedulesPage > 1) {
                state.schedulesPage -= 1;
                loadSchedules();
              }
            },
          }),
          node('span', {}, `${state.schedulesPage} / ${state.schedulesPages}`),
          button('下一页 →', {
            class: 'jj-btn jj-btn-small',
            disabled: state.schedulesPage >= state.schedulesPages ? 'disabled' : null,
            onclick: () => {
              if (state.schedulesPage < state.schedulesPages) {
                state.schedulesPage += 1;
                loadSchedules();
              }
            },
          }),
        ),
      );
    }
    return view;
  }

  async function loadSchedules({ background = false } = {}) {
    const seq = ++scheduleSeq;
    state.schedulesLoading = true;
    state.schedulesError = '';
    if (!background && state.view === 'schedules') paintContent();
    const query = new URLSearchParams({ page: String(state.schedulesPage), page_size: '20' });
    try {
      const data = await request(`/schedules?${query.toString()}`, { signal });
      if (seq !== scheduleSeq) return;
      state.schedules = Array.isArray(data?.items) ? data.items : [];
      state.schedulesTotal = Number(data?.total) || 0;
      state.schedulesPage = Number(data?.page) || state.schedulesPage;
      state.schedulesPages = Number(data?.pages) || 0;
    } catch (error) {
      if (error?.name === 'AbortError' || seq !== scheduleSeq) return;
      state.schedulesError = formatError(error);
      state.schedules = [];
      state.schedulesTotal = 0;
      state.schedulesPages = 0;
    } finally {
      if (seq === scheduleSeq) {
        state.schedulesLoading = false;
        if (state.view === 'schedules') paintContent();
      }
    }
  }

  async function toggleSchedule(schedule, trigger) {
    const enabled = Number(schedule.status) === 1;
    const nextStatus = enabled ? 0 : 1;
    const ok = await confirmAction({
      title: enabled ? '停用这条报告调度？' : '启用这条报告调度？',
      body: enabled
        ? (demoMode
          ? `将在当前浏览器会话中模拟停用“${scheduleTitle(schedule)}”；仅改变演示状态，不会操作真实调度或数据库。`
          : `停用后，“${scheduleTitle(schedule)}”将不再按周期自动执行；已经生成的报告不受影响，可随时重新启用。`)
        : (demoMode
          ? `将在当前浏览器会话中模拟启用“${scheduleTitle(schedule)}”；仅改变演示状态，不会创建真实任务或通知。`
          : `启用后，“${scheduleTitle(schedule)}”会按周期自动生成报告并通知接收人。本次修改会真实写入数据库。`),
      confirmLabel: enabled ? '二次确认：停用' : '二次确认：启用',
      tone: enabled ? 'accent' : 'primary',
    });
    if (!ok) return;
    await withBusy(trigger, enabled ? '正在停用…' : '正在启用…', async () => {
      try {
        const updated = await request(`/schedules/${schedule.id}`, { method: 'PATCH', body: { status: nextStatus }, signal });
        state.schedules = state.schedules.map((item) => item.id === schedule.id ? { ...item, ...(updated && typeof updated === 'object' ? updated : {}), status: nextStatus } : item);
        if (demoMode) setNotice(`演示调度 #${schedule.id} 已在本页模拟${nextStatus === 1 ? '启用' : '停用'}，未写入数据库。`, 'success');
        else setNotice(nextStatus === 1 ? `调度 #${schedule.id} 已启用。` : `调度 #${schedule.id} 已停用，已生成的报告不受影响。`, 'success');
        paintContent();
        loadSchedules({ background: true });
      } catch (error) {
        if (error?.name !== 'AbortError') setNotice(formatError(error), 'error');
      }
    });
  }

  async function runScheduleNow(schedule, trigger) {
    if (!isScheduleRunnable(schedule)) return;
    const ok = await confirmAction({
      title: '立即执行一次调度？',
      body: demoMode
        ? `将在当前浏览器会话中模拟立即执行“${scheduleTitle(schedule)}”，并生成一份随机演示报告。不会触发真实任务、通知或数据库写入。`
        : `将按“${scheduleTitle(schedule)}”的当前周期与全公司范围立即生成一份正式当前版本，并可能触发站内通知。本次操作会真实写入数据库，生成后请在报告列表核对结果。`,
      confirmLabel: '二次确认：立即执行',
      tone: 'accent',
      busyLabel: '确认立即执行',
    });
    if (!ok) return;
    await withBusy(trigger, '正在生成报告…', async () => {
      try {
        const created = await request(`/schedules/${schedule.id}/run`, { method: 'POST', signal });
        const newId = Number(created?.id);
        if (newId) {
          state.view = 'reports';
          state.selectedId = newId;
          state.detail = created;
          state.detailLoading = false;
          state.detailError = '';
          state.filter = 'all';
          state.page = 1;
          paintTabs();
          setNotice(demoMode ? `演示调度 #${schedule.id} 已在本页模拟执行，生成演示报告 #${newId}，未写入数据库。` : `调度 #${schedule.id} 已执行，生成正式报告 #${newId}。`, 'success');
          paintContent();
          loadReports({ background: true });
        } else {
          setNotice(demoMode ? `演示调度 #${schedule.id} 已在本页模拟执行，未写入数据库。` : `调度 #${schedule.id} 已执行完成，请到报告列表查看生成结果。`, 'success');
          state.view = 'reports';
          state.selectedId = null;
          state.page = 1;
          paintTabs();
          loadReports();
        }
      } catch (error) {
        if (error?.name !== 'AbortError') setNotice(formatError(error), 'error');
      }
    });
  }

  function switchView(view) {
    if (view === state.view && state.selectedId === null) return;
    if (state.aiRunning) {
      aiSeq += 1;
      aiRequestController?.abort();
      aiRequestController = null;
      clearAiElapsedTimer();
      state.aiRunning = false;
      state.aiElapsed = 0;
      state.aiFailure = null;
      setNotice(demoMode
        ? '已停止本次演示模拟，没有调用真实服务。'
        : '已停止等待 AI 草稿响应。服务端可能仍在继续处理，是否保存请以刷新“报告列表”后的结果为准。', 'info');
    }
    state.view = view;
    state.selectedId = null;
    state.detail = null;
    state.detailError = '';
    detailSeq += 1;
    paintTabs();
    if (view === 'schedules') loadSchedules();
    else if (view === 'reports') loadReports();
    else {
      state.reportsLoading = false;
      paintContent();
    }
  }

  reportsTab = button('报告列表', {
    class: 'jj-tab',
    id: 'jj-tab-reports',
    role: 'tab',
    'aria-selected': 'true',
    'aria-controls': 'jj-report-panel',
    dataset: { tab: 'reports' },
    onclick: () => switchView('reports'),
  });
  schedulesTab = canManage ? button('定时调度', {
    class: 'jj-tab',
    id: 'jj-tab-schedules',
    role: 'tab',
    'aria-selected': 'false',
    'aria-controls': 'jj-report-panel',
    dataset: { tab: 'schedules' },
    onclick: () => switchView('schedules'),
  }) : null;
  aiTab = canManage ? button('AI 草稿', {
    class: 'jj-tab',
    id: 'jj-tab-ai',
    role: 'tab',
    'aria-selected': 'false',
    'aria-controls': 'jj-report-panel',
    dataset: { tab: 'ai' },
    onclick: () => switchView('ai'),
  }) : null;
  noticeElement = node('div', { class: 'jj-notice', role: 'status', hidden: 'hidden', 'aria-live': 'polite' });
  contentElement = node('div', { id: 'jj-report-panel', role: 'tabpanel' });
  const switchDemoMode = (enabled) => {
    setDemoMode(enabled);
    window.location.reload();
  };
  const demoBanner = demoMode ? node(
    'div',
    { class: 'jj-demo-banner', role: 'status', dataset: { section: 'demo-banner' } },
    node('div', { class: 'jj-demo-copy' }, node('strong', {}, fullDemo ? '全量演示模式 · 随机模拟数据' : '答辩演示模式'), node('span', {}, fullDemo ? DEMO_NOTICE + ' 全量演示期间固定使用本地模拟，退出全量演示后恢复真实模式。' : DEMO_NOTICE)),
    node(
      'div',
      { class: 'jj-demo-actions' },
      button('换一批', { class: 'jj-btn jj-btn-small', dataset: { action: 'demo-reshuffle' }, onclick: () => { resetDemoSeed(); window.location.reload(); } }),
      fullDemo ? null : button('切换到真实数据', { class: 'jj-btn jj-btn-small', dataset: { action: 'demo-off' }, onclick: () => switchDemoMode(false) }),
    ),
  ) : null;
  const readOnlyNotice = !demoMode && !canManage ? node(
    'div',
    { class: 'jj-readonly-note', role: 'status', dataset: { section: 'readonly-note' } },
    node('strong', {}, '共享只读'),
    node('span', {}, '当前账号仅可查看按业务范围发布的正式当前报告与员工运营看板；不提供草稿、人员明细、生成、确认、导出或调度。'),
  ) : null;

  const shell = node(
    'div',
    { class: `jj-shell${demoMode ? ' is-demo' : ''}`, dataset: { integration: REPORT_UI_VERSION, demo: demoMode ? 'true' : 'false' } },
    node(
      'section',
      { class: 'jj-hero', 'aria-label': '报告与调度工作台' },
      node(
        'div',
        {},
        node('p', { class: 'jj-eyebrow' }, demoMode ? '答辩演示 · 随机数据' : 'M5 报告与看板'),
        node('h2', {}, canManage ? '报告与调度工作台' : '正式报告与洞察看板'),
        node('p', { class: 'jj-lead' }, demoMode
          ? '在现有工作台内浏览随机生成的报告与调度，体验确认、重跑和启停流程。所有操作仅在本页演示，不调用报告后端、不写入数据库。'
          : canManage
            ? '查看当前账号可见的报告，预览正文并在二次确认后执行关键操作。看板会直接复用工作台登录态。'
            : '查看当前账号获准阅读的正式当前报告与共享洞察看板。共享内容只提供聚合指标的只读查看，不展示人员明细，不开放管理操作。'),
      ),
      node(
        'div',
        { class: 'jj-hero-actions' },
        node('a', { class: 'jj-btn jj-btn-primary', href: '/api/junjie/ui/app/index.html', dataset: { action: 'open-dashboard' } }, '进入洞察看板 →'),
        button('刷新报告', { class: 'jj-btn', dataset: { action: 'refresh-reports' }, onclick: () => loadReports() }),
        ...(!demoMode ? [button('演示模式', { class: 'jj-btn jj-btn-small', dataset: { action: 'demo-on' }, title: '切换到随机演示数据，不写入数据库', onclick: () => switchDemoMode(true) })] : []),
      ),
    ),
    demoBanner,
    readOnlyNotice,
    noticeElement,
    node('nav', { class: 'jj-tabs', role: 'tablist', 'aria-label': '报告功能' }, ...[reportsTab, schedulesTab, aiTab].filter(Boolean)),
    contentElement,
  );
  root.replaceChildren(node('article', { class: 'jj-report-center' }, shell));
  noticeElement.id = 'jj-report-notice';
  paintTabs();
  paintContent();
  loadReports();

  return () => {
    aiSeq += 1;
    aiRequestController?.abort();
    aiRequestController = null;
    clearAiElapsedTimer();
    abortController.abort();
  };
}

export default reportCenter;
