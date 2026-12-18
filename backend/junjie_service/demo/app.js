/* M0-04 audit console — dependency-free front end. */

const API_BASE = "/api/junjie/audit";

const STATUS_META = {
  approved: { label: "通过", cls: "ok" },
  rejected: { label: "驳回", cls: "bad" },
  pending: { label: "待处理", cls: "warn" },
  bypassed: { label: "绕过", cls: "neutral" },
};

const ACTION_LABELS = {
  db_write: "写库",
  db_read: "读库",
  llm_audit: "模型审计",
  manual_override: "人工改判",
  high_risk: "高风险动作",
};

const state = {
  page: 1,
  pageSize: 20,
  pages: 1,
  total: 0,
  rows: [],
  filters: { module: "", action: "", status: "", operator_id: "", start_time: "", end_time: "" },
  loadingLogs: false,
  loadingCheck: false,
};

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (character) => {
    switch (character) {
      case "&": return "&amp;";
      case "<": return "&lt;";
      case ">": return "&gt;";
      case '"': return "&quot;";
      default: return "&#39;";
    }
  });
}

function badge(status) {
  const meta = STATUS_META[status] || { label: status || "未知", cls: "neutral" };
  return `<span class="badge ${meta.cls}">${esc(meta.label)}</span>`;
}

function toast(message, tone = "") {
  const container = $("#toast");
  if (!container) return;
  const item = document.createElement("div");
  item.className = `toast-item ${tone}`.trim();
  item.textContent = message;
  container.appendChild(item);
  while (container.children.length > 3) {
    container.removeChild(container.firstElementChild);
  }
  window.setTimeout(() => {
    if (item.parentNode) item.parentNode.removeChild(item);
  }, 3800);
}

async function api(path, options = {}) {
  const config = {
    ...options,
    cache: "no-store",
    headers: {
      Accept: "application/json",
      ...(options.body ? { "Content-Type": "application/json" } : {}),
      ...(options.headers || {}),
    },
  };
  let response;
  try {
    response = await fetch(path, config);
  } catch (error) {
    throw new Error("无法连接服务，请确认 uvicorn 已启动且端口正确");
  }
  let body = null;
  try {
    body = await response.json();
  } catch (error) {
    body = null;
  }
  if (!body || typeof body.code !== "number") {
    throw new Error(`服务响应异常（HTTP ${response.status}），不符合统一响应包装`);
  }
  return body;
}

function setKpis(values) {
  const mapping = {
    all: "#kpiAll",
    approved: "#kpiApproved",
    rejected: "#kpiRejected",
    pending: "#kpiPending",
    bypassed: "#kpiBypassed",
    override: "#kpiOverride",
  };
  Object.entries(mapping).forEach(([key, selector]) => {
    const node = $(selector);
    if (!node) return;
    const value = values[key];
    node.textContent = Number.isFinite(value) ? String(value) : "—";
  });
}

async function loadCounts() {
  const queries = {
    all: "page=1&page_size=1",
    approved: "status=approved&page=1&page_size=1",
    rejected: "status=rejected&page=1&page_size=1",
    pending: "status=pending&page=1&page_size=1",
    bypassed: "status=bypassed&page=1&page_size=1",
    override: "manual_override=true&page=1&page_size=1",
  };
  const entries = await Promise.all(
    Object.entries(queries).map(async ([key, query]) => {
      try {
        const body = await api(`${API_BASE}/logs?${query}`);
        if (body.code === 0 && body.data) return [key, body.data.total];
      } catch (error) {
        // Counts are a convenience; the table shows its own errors.
      }
      return [key, null];
    })
  );
  setKpis(Object.fromEntries(entries));
}

function readFilterForm() {
  const filters = {
    module: $("#filterModule").value,
    action: $("#filterAction").value,
    status: $("#filterStatus").value,
    operator_id: $("#filterOperator").value.trim(),
    start_time: $("#filterStart").value,
    end_time: $("#filterEnd").value,
  };
  if (filters.start_time && filters.end_time && filters.start_time > filters.end_time) {
    throw new Error("开始日期不能晚于结束日期");
  }
  return filters;
}

function filterQuery() {
  const params = new URLSearchParams();
  params.set("page", String(state.page));
  params.set("page_size", String(state.pageSize));
  if (state.filters.module) params.set("module", state.filters.module);
  if (state.filters.action) params.set("action", state.filters.action);
  if (state.filters.status) params.set("status", state.filters.status);
  if (state.filters.operator_id) params.set("operator_id", state.filters.operator_id);
  if (state.filters.start_time) params.set("start_time", state.filters.start_time);
  if (state.filters.end_time) params.set("end_time", state.filters.end_time);
  return params.toString();
}

function renderTableMessage(message, className = "table-empty") {
  $("#logRows").innerHTML = `<tr><td colspan="8"><div class="${className}">${esc(message)}</div></td></tr>`;
}

function renderRows() {
  const body = $("#logRows");
  if (!state.rows.length) {
    renderTableMessage("没有找到符合条件的审计记录，试试放宽筛选条件。");
    return;
  }
  body.innerHTML = state.rows.map((row) => {
    const status = row.audit_status || "pending";
    const action = row.action_type || "—";
    const target = row.target_table
      ? `${esc(row.target_table)}${row.target_id !== null && row.target_id !== undefined ? ` · #${esc(row.target_id)}` : ""}`
      : "—";
    const operator = row.operator_id
      ? `<div class="cell-main">${esc(row.operator_name || "未知用户")}</div><div class="cell-sub">#${esc(row.operator_id)}</div>`
      : '<div class="cell-main">系统</div><div class="cell-sub">未记录操作人</div>';
    const isMock = row.audit_model === "MOCK" || !!(row.audit && row.audit.mock);
    const modelCell = isMock
      ? '<span class="badge mock">MOCK</span><div class="cell-sub">审计降级</div>'
      : `<span class="mono">${esc(row.audit_model || "未记录")}</span><div class="cell-sub">主模型 ${esc(row.primary_model || "—")}</div>`;
    return `<tr>
      <td class="id-cell">#${esc(row.id)}</td>
      <td><span class="mono">${esc(row.create_time || "—")}</span></td>
      <td>${operator}</td>
      <td>
        <div class="cell-main">${esc(row.module_name || "—")}</div>
        <div class="cell-sub">${esc(action)} · ${esc(ACTION_LABELS[action] || "")}</div>
      </td>
      <td><span class="mono">${target}</span></td>
      <td>
        <div class="action-line">${badge(status)}${row.manual_override ? '<span class="badge override">人工改判</span>' : ""}</div>
        <div class="row-reason">${esc(row.audit_reason || "—")}</div>
      </td>
      <td>${modelCell}</td>
      <td><button class="btn ghost sm" type="button" data-detail="${esc(row.id)}">查看详情</button></td>
    </tr>`;
  }).join("");
}

function renderPagination() {
  const pages = Math.max(state.pages || 0, 1);
  $("#pageIndicator").textContent = `${state.page} / ${pages}`;
  $("#prevBtn").disabled = state.page <= 1 || !state.total;
  $("#nextBtn").disabled = state.page >= pages || !state.total;
  if (!state.total) {
    $("#pageInfo").textContent = "没有符合条件的记录";
  } else {
    const from = (state.page - 1) * state.pageSize + 1;
    const to = Math.min(state.page * state.pageSize, state.total);
    $("#pageInfo").textContent = `第 ${from}–${to} 条，共 ${state.total} 条`;
  }
  $("#logTotalLabel").textContent = `共 ${state.total} 条记录`;
}

async function loadLogs({ silent = false } = {}) {
  if (state.loadingLogs) return;
  state.loadingLogs = true;
  try {
    if (!silent) renderTableMessage("正在加载审计日志…", "table-loading");
    const body = await api(`${API_BASE}/logs?${filterQuery()}`);
    if (body.code !== 0 || !body.data) {
      throw new Error(body.message || "日志查询失败");
    }
    const data = body.data;
    state.rows = Array.isArray(data.items) ? data.items : [];
    state.total = Number(data.total) || 0;
    state.pages = Number(data.pages) || 0;
    state.page = Number(data.page) || 1;
    state.pageSize = Number(data.page_size) || state.pageSize;
    renderRows();
    renderPagination();
  } catch (error) {
    renderTableMessage(error.message || "日志查询失败");
    $("#pageInfo").textContent = "—";
    $("#pageIndicator").textContent = "—";
    $("#prevBtn").disabled = true;
    $("#nextBtn").disabled = true;
    if (!silent) toast(error.message || "日志查询失败", "error");
  } finally {
    state.loadingLogs = false;
  }
}

function addDays(base, days) {
  const date = new Date(base);
  date.setDate(date.getDate() + days);
  return date;
}

function sampleBody() {
  const operator = Number($("#checkOperator").value);
  const customer = $("#checkCustomer").value.trim();
  const session = $("#checkSession").value.trim();
  const context = { operator_id: operator };
  if (session) context.session_id = session;
  if (customer) context.customer_id = Number(customer);
  const refs = $("#checkRefs").value.split(/[,，\n]/).map((item) => item.trim()).filter(Boolean);
  const body = {
    module_name: $("#checkModule").value,
    action_type: $("#checkAction").value,
    operator_id: operator,
    target_table: $("#checkTarget").value.trim() || null,
    target_id: $("#checkTargetId").value.trim() ? Number($("#checkTargetId").value) : null,
    primary_model: $("#checkPrimaryModel").value.trim(),
    primary_output: $("#checkOutput").value,
    input_snapshot: $("#checkInput").value,
    references: refs,
    context,
    model_version: $("#checkModelVersion").value.trim() || undefined,
  };
  if ($("#checkConfirmed").checked) {
    body.human_confirmation = {
      confirmed: true,
      confirmed_by: operator,
      confirmed_at: new Date().toISOString(),
    };
  }
  return body;
}

function resultStatusTitle(code, data) {
  if (code === 0) return data.mock ? "MOCK 降级：契约放行" : "审计通过";
  if (data.audit_status === "rejected") return "审计未通过，已拦截写入";
  if (data.audit_status === "pending") return "待人工处理，未放行";
  return "审计完成";
}

function renderCheckResult(response) {
  const data = response.data || {};
  const code = response.code;
  const status = data.audit_status || "pending";
  const isMock = !!data.mock;
  const resultBody = $("#resultBody");
  const resultCode = $("#resultCode");
  resultCode.textContent = `code ${code}`;

  if (!data.audit_status) {
    resultBody.innerHTML = `<div class="result-head"><span class="badge bad">调用失败</span></div>
      <h3 class="result-title">未能完成审计</h3>
      <div class="result-error">${esc(response.message || "请求未被接受")}</div>`;
    return;
  }

  const violations = Array.isArray(data.violations) ? data.violations.filter(Boolean) : [];
  const fields = [
    ["audit_status", status],
    ["audit_log_id", data.audit_log_id ?? "—"],
    ["audit_model", data.audit_model || "未记录"],
    ["audit_source", data.audit_source || (isMock ? "MOCK" : "zenan_service")],
    ["model_version", data.audit_model_version || "—"],
    ["request_id", data.request_id || "—"],
    ["mock", isMock ? "true · 降级契约" : "false"],
  ];
  let html = `<div class="result-head">${badge(status)}${isMock ? '<span class="badge mock">MOCK 降级</span>' : ""}<span class="badge neutral">code ${esc(code)}</span></div>`;
  html += `<h3 class="result-title">${esc(resultStatusTitle(code, data))}</h3>`;
  html += `<dl class="kv-list">${fields.map(([key, value]) => `<div class="kv"><dt>${esc(key)}</dt><dd>${esc(value)}</dd></div>`).join("")}</dl>`;
  const reasonText = data.audit_reason || response.message || "—";
  html += `<div class="reason-box"><strong>审计原因</strong>${esc(reasonText)}</div>`;
  if (violations.length) {
    html += `<div class="reason-box"><strong>风险项</strong>${violations.map((item) => `<div>· ${esc(item)}</div>`).join("")}</div>`;
  }
  if (isMock) {
        html += `<div class="mock-note">本次没有获得外部审计结论（zenan 的 Dify 工作流 EX-01_审计审核 未成功执行或不可用）；响应按 <code>MOCK_BASE_SERVICES=true</code> 的降级契约返回 <code>approved + MOCK</code>，只验证写前留痕与接口契约，不代表真实内容审核通过。日志详情里的敏感字段已做脱敏。</div>`;
  } else if (status === "pending") {
    html += `<div class="mock-note">外部审计接口不可用且 MOCK 未开启；本次没有放行，日志保持 <code>pending</code>，可由审计员人工复核或改判。</div>`;
  }
  resultBody.innerHTML = html;
}

function renderCheckFailure(error) {
  $("#resultCode").textContent = "error";
  $("#resultBody").innerHTML = `<div class="result-head"><span class="badge bad">调用失败</span></div>
    <h3 class="result-title">未能完成审计</h3>
    <div class="result-error">${esc(error.message || "请求失败")}</div>`;
}

async function submitCheck(event) {
  event.preventDefault();
  if (state.loadingCheck) return;
  const operator = Number($("#checkOperator").value);
  const primaryModel = $("#checkPrimaryModel").value.trim();
  if (!Number.isInteger(operator) || operator < 1) {
    $("#resultCode").textContent = "error";
    renderCheckFailure(new Error("操作人 id 必须是大于等于 1 的整数"));
    toast("操作人 id 必须是大于等于 1 的整数", "error");
    return;
  }
  if (!primaryModel) {
    renderCheckFailure(new Error("主模型 primary_model 不能为空"));
    toast("主模型 primary_model 不能为空", "error");
    return;
  }
  const button = $("#checkSubmit");
  const idleText = button.textContent;
  button.disabled = true;
  button.textContent = "审计中…";
  state.loadingCheck = true;
  $("#resultCode").textContent = "调用中…";
  try {
    const body = sampleBody();
    const response = await api(`${API_BASE}/check`, {
      method: "POST",
      body: JSON.stringify(body),
    });
    renderCheckResult(response);
    const data = response.data || {};
    if (response.code === 0) {
      toast(`审计通过，已写入日志 #${data.audit_log_id}${data.mock ? "（MOCK 降级）" : ""}`, "ok");
    } else if (response.code === 4003) {
      toast(`审计未通过，日志 #${data.audit_log_id ?? "?"} 已记录`, "error");
    } else if (data.audit_status === "pending") {
      toast(`外部审计接口不可用，日志 #${data.audit_log_id ?? "?"} 保持 pending`, "error");
    } else {
      toast(response.message || "审计请求失败", "error");
    }
    if (data.audit_log_id) {
      state.page = 1;
      await Promise.all([loadLogs(), loadCounts()]);
    }
  } catch (error) {
    renderCheckFailure(error);
    toast(error.message || "审计请求失败", "error");
  } finally {
    state.loadingCheck = false;
    button.disabled = false;
    button.textContent = idleText;
  }
}

function detailCell(label, value) {
  return `<div class="detail-cell"><div class="detail-label">${esc(label)}</div><div class="detail-value">${esc(value)}</div></div>`;
}

function humanConfirmationText(value) {
  if (!value || typeof value !== "object") return "未记录";
  if (!value.confirmed) return "未确认";
  const who = value.confirmed_by ?? "—";
  const when = value.confirmed_at ?? "—";
  return `已确认 · 操作人 ${who} · ${when}`;
}

function openDetail(row) {
  if (!row) return;
  const dialog = $("#detailDialog");
  const metaParts = [
    `#${esc(row.id)}`,
    `操作人 ${esc(row.operator_name || "系统 / 未记录")}${row.operator_id ? ` (#${esc(row.operator_id)})` : ""}`,
    `创建于 ${esc(row.create_time || "—")}`,
  ];
  $("#dialogTitle").textContent = `审计记录 #${row.id}`;
  $("#dialogMeta").innerHTML = `${badge(row.audit_status)}${row.manual_override ? '<span class="badge override">人工改判</span>' : ""}<span>${metaParts.join(" · ")}</span>`;

  const audit = row.audit && typeof row.audit === "object" ? row.audit : {};
  const history = Array.isArray(row.payload_snapshot?.manual_override_history)
    ? row.payload_snapshot.manual_override_history
    : [];
  const reasons = [];
  if (audit.reason && audit.reason !== row.audit_reason) reasons.push(`原始 AI 结论：${audit.reason}`);
  if (row.audit_reason) reasons.push(row.audit_reason);

  const cells = [
    ["模块", row.module_name || "—"],
    ["动作", `${row.action_type || "—"}${ACTION_LABELS[row.action_type] ? ` · ${ACTION_LABELS[row.action_type]}` : ""}`],
    ["目标对象", row.target_table ? `${row.target_table}${row.target_id !== null && row.target_id !== undefined ? ` · #${row.target_id}` : ""}` : "—"],
    ["主模型", row.primary_model || "—"],
    ["审计模型", isMockRow(row) ? "MOCK（降级）" : (row.audit_model || "未记录")],
    ["审计来源", row.audit_source || (isMockRow(row) ? "MOCK" : "zenan_service")],
    ["模型版本", row.model_version || "—"],
    ["request_id", row.request_id || "—"],
    ["session_id", row.session_id || "—"],
    ["customer_id", row.customer_id !== null && row.customer_id !== undefined ? row.customer_id : "—"],
    ["人工确认", humanConfirmationText(row.human_confirmation)],
    ["primary_output", typeof row.output === "string" ? row.output : JSON.stringify(row.output ?? "—")],
    ["引用数量", Array.isArray(row.references) ? String(row.references.length) : "0"],
  ];

  const targetStatus = row.audit_status === "approved" ? "rejected" : "approved";
  const radioHtml = ["approved", "rejected"].map((value) => {
    const label = value === "approved" ? "通过 approved" : "驳回 rejected";
    return `<label class="radio-pill"><input type="radio" name="overrideTo" value="${value}" ${value === targetStatus ? "checked" : ""}> ${label}</label>`;
  }).join("");

  const historyHtml = history.length
    ? `<div class="section-label">人工改判历史</div><div class="timeline">${history.map((item) => {
        const from = STATUS_META[item.previous_status]?.label || item.previous_status || "—";
        const to = STATUS_META[item.new_status]?.label || item.new_status || "—";
        return `<div class="timeline-item"><b>${esc(from)} → ${esc(to)} · 操作人 ${esc(item.by ?? "—")}</b>${esc(item.at || "—")}<br>${esc(item.reason || "—")}</div>`;
      }).join("")}</div>`
    : "";

  const dialogBody = $("#dialogBody");
  dialogBody.innerHTML = `
    <div class="detail-grid">${cells.map(([label, value]) => detailCell(label, value)).join("")}</div>
    <div class="reason-box"><strong>审计原因 / 当前结论</strong>${reasons.length ? reasons.map((item) => esc(item)).join("<br>") : "—"}</div>
    ${historyHtml}
    <div class="section-label">留痕快照（落库已脱敏）</div>
    <pre class="json">${esc(JSON.stringify(row.payload_snapshot || {}, null, 2))}</pre>
    <div class="override-box">
      <h4>人工改判</h4>
      <p class="override-hint">改判会保留原始 AI 结论，不删除历史；提交后写入 <code>manual_override=1</code> 并记录原因。</p>
      <div class="override-grid">
        <div class="field">
          <label>改判为</label>
          <div class="radio-row">${radioHtml}</div>
        </div>
        <div class="field">
          <label for="overrideOperator">改判操作人 <span>operator_id</span></label>
          <input class="input" id="overrideOperator" type="number" min="1" value="${esc(row.operator_id || 2)}">
        </div>
        <div class="field reason">
          <label for="overrideReason">改判原因 <span>必填，最多 2000 字</span></label>
          <textarea class="input" id="overrideReason" rows="3" placeholder="例如：主模型输出包含未经确认的价格承诺，人工复核后改判。"></textarea>
        </div>
      </div>
      <div class="form-actions" style="margin-top:11px">
        <button class="btn primary sm" id="overrideSubmit" type="button">提交人工改判</button>
        <span class="inline-error" id="overrideError" role="alert"></span>
      </div>
    </div>`;

  $("#overrideSubmit", dialogBody).addEventListener("click", () => submitOverride(row.id));
  if (!dialog.open) dialog.showModal();
  dialogBody.scrollTop = 0;
}

function isMockRow(row) {
  return row.audit_model === "MOCK" || !!(row.audit && row.audit.mock);
}

async function submitOverride(id) {
  const errorNode = $("#overrideError");
  const selected = $('input[name="overrideTo"]:checked');
  const operator = Number($("#overrideOperator").value);
  const reason = $("#overrideReason").value.trim();
  errorNode.textContent = "";
  if (!selected) {
    errorNode.textContent = "请选择改判为通过或驳回";
    return;
  }
  if (!Number.isInteger(operator) || operator < 1) {
    errorNode.textContent = "改判操作人必须是大于等于 1 的整数";
    return;
  }
  if (!reason) {
    errorNode.textContent = "改判原因不能为空";
    return;
  }
  const button = $("#overrideSubmit");
  const idleText = button.textContent;
  button.disabled = true;
  button.textContent = "提交中…";
  try {
    const response = await api(`${API_BASE}/${encodeURIComponent(id)}/override`, {
      method: "POST",
      body: JSON.stringify({ audit_status: selected.value, reason, operator_id: operator }),
    });
    if (response.code !== 0 || !response.data) {
      errorNode.textContent = response.message || "改判失败";
      toast(response.message || "改判失败", "error");
      return;
    }
    const index = state.rows.findIndex((row) => Number(row.id) === Number(id));
    if (index >= 0) state.rows[index] = response.data;
    openDetail(response.data);
    toast(`已改判为${STATUS_META[selected.value]?.label || selected.value}，并记录 manual_override`, "ok");
    await Promise.all([loadLogs({ silent: true }), loadCounts()]);
  } catch (error) {
    errorNode.textContent = error.message || "改判失败";
    toast(error.message || "改判失败", "error");
  } finally {
    const currentButton = $("#overrideSubmit");
    if (currentButton) {
      currentButton.disabled = false;
      currentButton.textContent = idleText;
    }
  }
}

async function loadHealth() {
  const pill = $("#envPill");
  const notice = $("#envNotice");
  const text = $("#envNoticeText");
  try {
    const response = await fetch("/health", { cache: "no-store", headers: { Accept: "application/json" } });
    const body = await response.json();
    if (!body || typeof body.code !== "number") throw new Error("健康检查响应不符合统一包装");
    const data = body.data || {};
    if (body.code !== 0 || !data.database) {
      pill.className = "env-pill is-danger";
      pill.textContent = "服务异常";
      notice.className = "notice is-danger";
      text.innerHTML = `服务已启动但数据库不可用：<code>${esc(body.message || "健康检查失败")}</code>。请先检查 MySQL 连接配置。`;
      return;
    }
    if (data.external_audit_configured) {
      pill.className = "env-pill is-ok";
      pill.textContent = "服务在线 · 外部审计";
      if (data.mock_base_services) {
        notice.className = "notice";
        text.innerHTML = `服务与数据库正常。审计审核由 <strong>zenan 的 Dify 工作流 EX-01_审计审核</strong>负责，junjie 只调用外部接口 <code>${esc(data.external_audit_interface || "")}</code>。当前 <code>MOCK_BASE_SERVICES=true</code>：工作流未成功执行或调用失败时返回 <code>approved + MOCK</code> 并标记，不代表真实审核通过。`;
      } else {
        notice.className = "notice is-ok";
        text.innerHTML = `服务与数据库正常。审计审核由 <strong>zenan 的 Dify 工作流 EX-01_审计审核</strong>负责，junjie 只调用外部接口 <code>${esc(data.external_audit_interface || "")}</code>。<code>MOCK_BASE_SERVICES=false</code>：工作流未成功执行或调用失败时返回 <code>pending</code> 并拦截，不会放行。`;
      }
    } else if (data.mock_base_services) {
      pill.className = "env-pill";
      pill.textContent = "服务在线 · 待对接";
      notice.className = "notice";
      text.innerHTML = `外部审计接口未配置；当前 <code>MOCK_BASE_SERVICES=true</code>，<code>/audit/check</code> 会按降级契约返回 <code>approved + MOCK</code>。该结果只用于联调，不代表真实内容审核通过。`;
    } else {
      pill.className = "env-pill is-danger";
      pill.textContent = "服务在线 · 待配置";
      notice.className = "notice is-danger";
      text.innerHTML = `外部审计接口未配置且 <code>MOCK_BASE_SERVICES=false</code>，<code>/audit/check</code> 会返回 <code>pending</code> 并拦截，不会放行。`;
    }
  } catch (error) {
    pill.className = "env-pill is-danger";
    pill.textContent = "服务不可达";
    notice.className = "notice is-danger";
    text.textContent = "无法连接服务。请确认 uvicorn 已启动，并通过 http://127.0.0.1:8005/ 打开本页面。";
  }
}

function applyFilterState(filters) {
  $("#filterModule").value = filters.module;
  $("#filterAction").value = filters.action;
  $("#filterStatus").value = filters.status;
  $("#filterOperator").value = filters.operator_id;
  $("#filterStart").value = filters.start_time;
  $("#filterEnd").value = filters.end_time;
}

async function refreshAll(showToast = true) {
  await Promise.all([loadHealth(), loadCounts(), loadLogs()]);
  if (showToast) toast("数据已刷新", "ok");
}

function bindEvents() {
  $("#checkForm").addEventListener("submit", submitCheck);
  $("#checkReset").addEventListener("click", () => {
    $("#checkForm").reset();
    toast("已恢复示例数据");
  });

  $("#filterForm").addEventListener("submit", (event) => {
    event.preventDefault();
    try {
      state.filters = readFilterForm();
      state.page = 1;
      loadLogs();
      loadCounts();
    } catch (error) {
      toast(error.message, "error");
    }
  });

  $("#filterReset").addEventListener("click", () => {
    $("#filterForm").reset();
    state.filters = { module: "", action: "", status: "", operator_id: "", start_time: "", end_time: "" };
    state.page = 1;
    loadLogs();
    loadCounts();
  });

  $("#pageSizeSelect").addEventListener("change", (event) => {
    state.pageSize = Number(event.target.value) || 20;
    state.page = 1;
    loadLogs();
  });

  $("#prevBtn").addEventListener("click", () => {
    if (state.page > 1) {
      state.page -= 1;
      loadLogs();
    }
  });

  $("#nextBtn").addEventListener("click", () => {
    if (state.page < state.pages) {
      state.page += 1;
      loadLogs();
    }
  });

  $("#logRows").addEventListener("click", (event) => {
    const button = event.target.closest("[data-detail]");
    if (!button) return;
    const id = Number(button.getAttribute("data-detail"));
    const row = state.rows.find((item) => Number(item.id) === id);
    if (!row) {
      toast("未找到这条日志，请刷新后重试", "error");
      return;
    }
    openDetail(row);
  });

  const dialog = $("#detailDialog");
  $("#dialogClose").addEventListener("click", () => dialog.close());
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });
  $("#refreshBtn").addEventListener("click", () => refreshAll(true));
}

function init() {
  bindEvents();
  if (window.location.protocol === "file:") {
    $("#envPill").className = "env-pill is-danger";
    $("#envPill").textContent = "请通过 HTTP 打开";
    $("#envNotice").className = "notice is-danger";
    $("#envNoticeText").textContent = "这是接口演示页，不能直接双击打开；请启动服务后访问 http://127.0.0.1:8005/。";
    renderTableMessage("请通过服务地址 / 访问本页面。", "table-empty");
    return;
  }
  refreshAll(false);
}

document.addEventListener("DOMContentLoaded", init);
