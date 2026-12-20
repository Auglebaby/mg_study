/**
 * 智能报告与看板：工作台的非侵入式扩展。
 *
 * 默认使用浏览器内随机生成的答辩演示数据；切到真实数据后只使用
 * /api/junjie/report/* 接口与工作台现有的
 * sessionStorage 会话。不把令牌放进 URL、DOM、日志或 localStorage。
 * 报告正文仅在禁用脚本的 iframe 中展示；所有服务端文本都以 textContent 写入。
 */

import { DEMO_NOTICE, createDemoReportStore, isDemoMode, resetDemoSeed, setDemoMode } from './demo-data.js';

const API_ROOT = '/api/junjie/report';
const INTEGRATION_ROOT = '/api/junjie/ui/integration';
const WORKBENCH_SESSION_KEY = 'workbench:session';
const REPORT_UI_VERSION = 'junjie.m5-06.ui.v1';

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

const STAGE_LABELS = Object.freeze({
  formal: '正式版 · 当前',
  formal_history: '正式版 · 历史',
  draft: '预览草稿',
  failed: '生成失败',
  generating: '生成中',
});

export class RequestError extends Error {
  constructor(message, { status = 0, code = null } = {}) {
    super(message);
    this.name = 'RequestError';
    this.status = status;
    this.code = code;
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
  return new RequestError(message, { status, code: payload?.code ?? null });
}

export function formatError(error) {
  if (error instanceof RequestError) return error.message;
  return '操作未完成，请稍后重试。';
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
    throw new RequestError(cleanText(error?.message || '演示操作未完成，请重试。', 180), { status: 409 });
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
  link.href = `${INTEGRATION_ROOT}/report-center.css`;
  link.dataset.junjieReportCenter = REPORT_UI_VERSION;
  document.head.append(link);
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
  const demoMode = isDemoMode();
  const demoStore = demoMode ? createDemoReportStore() : null;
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
  let noticeId = 0;

  const state = {
    view: 'reports',
    filter: 'all',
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

  function stamp(stage) {
    const known = ['formal', 'formal_history', 'draft', 'failed', 'generating'].includes(stage);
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
    schedulesTab.setAttribute('aria-selected', String(state.view === 'schedules'));
  }

  function paintContent() {
    if (signal.aborted) return;
    contentElement.setAttribute('aria-labelledby', state.view === 'reports' ? 'jj-tab-reports' : 'jj-tab-schedules');
    if (state.view === 'schedules') contentElement.replaceChildren(renderSchedules());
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
    for (const option of REPORT_FILTERS) {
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
          node('td', { dataset: { label: '状态' } }, stamp(stage)),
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
    const permissions = detail.permissions || {};
    const version = Number(detail.is_formal) === 1 && detail.version_no ? `正式 v${detail.version_no}` : '草稿 · 未分配正式版本';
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
          node('div', { class: 'jj-badges' }, stamp(stage), Number(detail.is_formal) === 1 && Number(detail.is_current) !== 1 ? node('span', { class: 'jj-badge jj-badge-neutral' }, '历史版本') : null),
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
    if (!actions.childNodes.length) {
      if (stage === 'formal') view.append(node('p', { class: 'jj-note' }, '当前报告已归档，此账号可查看；确认、重跑和导出入口由服务端权限决定。'));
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
    state.view = view;
    state.selectedId = null;
    state.detail = null;
    state.detailError = '';
    detailSeq += 1;
    paintTabs();
    if (view === 'schedules') loadSchedules();
    else loadReports();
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
  schedulesTab = button('定时调度', {
    class: 'jj-tab',
    id: 'jj-tab-schedules',
    role: 'tab',
    'aria-selected': 'false',
    'aria-controls': 'jj-report-panel',
    dataset: { tab: 'schedules' },
    onclick: () => switchView('schedules'),
  });
  noticeElement = node('div', { class: 'jj-notice', role: 'status', hidden: 'hidden', 'aria-live': 'polite' });
  contentElement = node('div', { id: 'jj-report-panel', role: 'tabpanel' });
  const switchDemoMode = (enabled) => {
    setDemoMode(enabled);
    window.location.reload();
  };
  const demoBanner = demoMode ? node(
    'div',
    { class: 'jj-demo-banner', role: 'status', dataset: { section: 'demo-banner' } },
    node('div', { class: 'jj-demo-copy' }, node('strong', {}, '答辩演示模式'), node('span', {}, DEMO_NOTICE)),
    node(
      'div',
      { class: 'jj-demo-actions' },
      button('换一批', { class: 'jj-btn jj-btn-small', dataset: { action: 'demo-reshuffle' }, onclick: () => { resetDemoSeed(); window.location.reload(); } }),
      button('切换到真实数据', { class: 'jj-btn jj-btn-small', dataset: { action: 'demo-off' }, onclick: () => switchDemoMode(false) }),
    ),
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
        node('h2', {}, '报告与调度工作台'),
        node('p', { class: 'jj-lead' }, demoMode
          ? '在现有工作台内浏览随机生成的报告与调度，体验确认、重跑和启停流程。所有操作仅在本页演示，不调用报告后端、不写入数据库。'
          : '查看当前账号可见的报告，预览正文并在二次确认后执行关键操作。看板会直接复用工作台登录态。'),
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
    noticeElement,
    node('nav', { class: 'jj-tabs', role: 'tablist', 'aria-label': '报告功能' }, reportsTab, schedulesTab),
    contentElement,
  );
  root.replaceChildren(node('article', { class: 'jj-report-center' }, shell));
  noticeElement.id = 'jj-report-notice';
  paintTabs();
  paintContent();
  loadReports();

  return () => abortController.abort();
}

export default reportCenter;
