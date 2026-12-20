/* 紫南 · 留学顾问工作台（最小演示前端）
 * 直接调用真实后端接口，统一响应 {code, message, data}。
 * 网关挂载路径 /zenan_web/ 时，API 相对同源 /api/zenan/...；
 * 也可用 ?api=http://127.0.0.1:8002 指定后端地址。
 */
(function () {
  "use strict";

  var params = new URLSearchParams(location.search);
  var API_ROOT = (params.get("api") || "").replace(/\/+$/, "");

  var OPERATORS = [
    { id: 1, role: "admin", label: "1 · 系统管理员（admin）" },
    { id: 2, role: "employee", label: "2 · 张经理（employee）" },
    { id: 4, role: "employee", label: "4 · 陈顾问（employee）" },
    { id: 8, role: "employee", label: "8 · 冯经理（employee）" },
  ];

  var STATUS_LABELS = {
    new: "新线索",
    contacting: "跟进中",
    qualified: "已确认意向",
    signed: "已签约",
    lost: "已流失",
  };

  var state = {
    operator: loadOperator(),
    tab: "leads",
    leads: { items: [], total: 0, offset: 0, limit: 20 },
    currentLeadId: null,
    currentLead: null,
    currentPreview: null,
    importJobId: null,
    pollTimer: null,
    ops: [],
  };

  function loadOperator() {
    try {
      var saved = JSON.parse(localStorage.getItem("zenan_operator") || "null");
      if (saved && saved.id && saved.role) return saved;
    } catch (e) { /* ignore */ }
    return OPERATORS[0];
  }

  function saveOperator(op) {
    state.operator = op;
    try { localStorage.setItem("zenan_operator", JSON.stringify(op)); } catch (e) { /* ignore */ }
  }

  function $(id) { return document.getElementById(id); }

  function esc(value) {
    if (value === null || value === undefined) return "";
    return String(value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function toast(msg, isError) {
    var el = $("toast");
    el.textContent = msg;
    el.className = "toast" + (isError ? " error" : "");
    el.hidden = false;
    clearTimeout(el._timer);
    el._timer = setTimeout(function () { el.hidden = true; }, 3600);
  }

  function api(method, path, body, isForm) {
    var url = API_ROOT + path;
    var options = { method: method, headers: {} };
    if (body !== undefined && body !== null) {
      if (isForm) {
        options.body = body;
      } else {
        options.headers["Content-Type"] = "application/json";
        options.body = JSON.stringify(body);
      }
    }
    return fetch(url, options)
      .then(function (resp) {
        return resp.json().catch(function () {
          return { code: resp.status, message: "HTTP " + resp.status, data: null };
        });
      })
      .then(function (payload) {
        if (!payload || payload.code !== 0) {
          var err = new Error((payload && payload.message) || "请求失败");
          err.payload = payload;
          throw err;
        }
        return payload.data;
      });
  }

  function operatorQuery() {
    return "operator_id=" + encodeURIComponent(state.operator.id) +
      "&operator_role=" + encodeURIComponent(state.operator.role);
  }

  /* ---------------- 导航 ---------------- */
  function switchTab(tab) {
    state.tab = tab;
    document.querySelectorAll(".tab").forEach(function (btn) {
      btn.classList.toggle("active", btn.dataset.tab === tab);
    });
    ["leads", "import", "ops"].forEach(function (name) {
      $("view-" + name).hidden = name !== tab;
    });
    if (tab === "ops") renderOps();
  }

  /* ---------------- 线索列表 ---------------- */
  function loadLeads() {
    var q = ["limit=20", "offset=" + state.leads.offset, operatorQuery()];
    var name = $("leadName").value.trim();
    var phone = $("leadPhone").value.trim();
    var status = $("leadStatus").value;
    if (name) q.push("name=" + encodeURIComponent(name));
    if (phone) q.push("phone=" + encodeURIComponent(phone));
    if (status) q.push("status=" + encodeURIComponent(status));

    api("GET", "/api/zenan/leads?" + q.join("&"))
      .then(function (data) {
        state.leads.items = data.items || [];
        state.leads.total = data.total || 0;
        renderLeads();
      })
      .catch(function (err) { toast(err.message, true); });
  }

  function renderLeads() {
    var tbody = $("leadTableBody");
    if (!state.leads.items.length) {
      tbody.innerHTML = '<tr><td colspan="7" class="empty">没有符合条件的线索</td></tr>';
    } else {
      tbody.innerHTML = state.leads.items.map(function (lead) {
        return "<tr>" +
          "<td>" + esc(lead.id) + "</td>" +
          "<td>" + esc(lead.customer_name) + "</td>" +
          "<td>" + esc(lead.contact_info) + "</td>" +
          "<td>" + esc(lead.intended_country || "-") + "</td>" +
          '<td><span class="badge ' + esc(lead.status) + '">' +
            esc(lead.status_label || STATUS_LABELS[lead.status] || lead.status) + "</span></td>" +
          "<td>" + esc(lead.owner_name || lead.owner_employee_id) + "</td>" +
          '<td><button class="btn ghost" data-view-lead="' + esc(lead.id) + '">查看</button></td>' +
          "</tr>";
      }).join("");
    }
    $("leadSummary").textContent = "共 " + state.leads.total + " 条，当前第 " +
      (Math.floor(state.leads.offset / state.leads.limit) + 1) + " 页（每页 " + state.leads.limit + " 条）";
    var pager = $("leadPager");
    var hasPrev = state.leads.offset > 0;
    var hasNext = state.leads.offset + state.leads.limit < state.leads.total;
    pager.innerHTML = "";
    var prev = document.createElement("button");
    prev.className = "btn ghost";
    prev.textContent = "上一页";
    prev.disabled = !hasPrev;
    prev.onclick = function () {
      state.leads.offset = Math.max(0, state.leads.offset - state.leads.limit);
      loadLeads();
    };
    var next = document.createElement("button");
    next.className = "btn ghost";
    next.textContent = "下一页";
    next.disabled = !hasNext;
    next.onclick = function () {
      state.leads.offset += state.leads.limit;
      loadLeads();
    };
    pager.appendChild(prev);
    pager.appendChild(next);
  }

  function openLead(leadId) {
    state.currentLeadId = leadId;
    state.currentPreview = null;
    $("confirmCardHost").innerHTML = "";
    $("recBox").innerHTML = '<div class="muted small">点击「查看适配产品」加载推荐结果。</div>';
    $("leadDetail").hidden = false;
    api("GET", "/api/zenan/leads/" + encodeURIComponent(leadId) + "?" + operatorQuery())
      .then(function (data) {
        state.currentLead = data;
        renderLeadDetail(data);
      })
      .catch(function (err) {
        toast(err.message, true);
        $("leadDetail").hidden = true;
      });
  }

  function renderLeadDetail(data) {
    $("detailTitle").textContent = "线索详情 · #" + data.id + " " + (data.customer_name || "");
    var fields = [
      ["姓名", data.customer_name],
      ["联系方式（已脱敏）", data.contact_info],
      ["状态", (data.status_label || STATUS_LABELS[data.status] || data.status)],
      ["性别", data.gender],
      ["年龄", data.age],
      ["学历", data.education_level],
      ["意向国家", data.intended_country],
      ["意向专业", data.intended_major],
      ["来源渠道", data.source_channel],
      ["跟进人", data.owner_name || data.owner_employee_id],
      ["最近联系", data.last_contact_time],
      ["创建时间", data.create_time],
      ["备注", data.remark],
    ];
    $("detailBasic").innerHTML = fields.map(function (pair) {
      var val = pair[1];
      if (val === null || val === undefined || val === "") val = "-";
      return '<div><div class="k">' + esc(pair[0]) + '</div><div class="v">' + esc(val) + "</div></div>";
    }).join("");
  }

  /* ---------------- 适配产品 ---------------- */
  function loadRecommendation() {
    if (!state.currentLeadId) return;
    var view = $("recView").value;
    $("recBox").innerHTML = '<div class="muted small">加载中…</div>';
    var path = "/api/zenan/leads/" + encodeURIComponent(state.currentLeadId) +
      "/recommendation?" + operatorQuery() +
      "&view=" + encodeURIComponent(view) + "&top_n=3";
    api("GET", path)
      .then(function (data) {
        var rec = data.recommendation || {};
        var items = rec.recommendations || [];
        var html = '<div class="muted small">画像来源：' + esc(data.profile_source || "-") +
          (data.subject ? "（" + esc(data.subject.subject_type) + " #" + esc(data.subject.subject_id) + "）" : "（线索字段直接推演）") +
          " · 视角：" + esc(rec.view || view) + " · 生成时间：" + esc(rec.generated_at || "-") + "</div>";
        if (!items.length) {
          html += '<div class="empty">暂无适配产品（可补充学历/年龄/预算等字段后重试）</div>';
        } else {
          html += items.map(function (item) {
            var reasons = (item.reasons || []).map(function (r) { return "<li>" + esc(r) + "</li>"; }).join("");
            var tracks = (item.recommended_tracks || []).map(function (t) {
              return '<span class="badge">' + esc(t.name || t.track_id) + "</span>";
            }).join(" ");
            return '<div class="rec-card">' +
              "<h4>" + esc(item.product_line) + (item.country ? " · " + esc(item.country) : "") + "</h4>" +
              "<div>" + esc(item.eligibility_label || item.eligibility || "") +
                (item.confidence !== undefined && item.confidence !== null ? " · 置信度 " + esc(item.confidence) : "") + "</div>" +
              (tracks ? '<div style="margin-top:6px">推荐通道：' + tracks + "</div>" : "") +
              (reasons ? "<ul>" + reasons + "</ul>" : "") +
              "</div>";
          }).join("");
        }
        var others = rec.other_products || [];
        if (others.length) {
          html += '<div class="muted small">其他候选：' + others.map(function (o) {
            return esc(o.product_line) + "（" + esc(o.eligibility_label || o.eligibility || "-") + "）";
          }).join("、") + "</div>";
        }
        if (rec.next_questions && rec.next_questions.length) {
          html += '<div class="muted small">建议追问：' + rec.next_questions.map(esc).join("；") + "</div>";
        }
        $("recBox").innerHTML = html;
      })
      .catch(function (err) {
        $("recBox").innerHTML = '<div class="empty">加载失败：' + esc(err.message) + "</div>";
      });
  }

  /* ---------------- 状态更新：预案 → 确认卡片 ---------------- */
  function buildStatusPreview() {
    if (!state.currentLeadId) return;
    var target = $("statusTarget").value;
    var reason = $("statusReason").value.trim();
    var lostReason = $("lostReason").value.trim();
    var params = { lead_id: state.currentLeadId, target_status: target, reason: reason };
    if (target === "lost") params.lost_reason = lostReason;

    var body = {
      action_id: "crm.lead.update_status",
      params: params,
      conversation_id: "demo-" + Date.now(),
      turn_id: "turn-" + Date.now(),
      operator_id: state.operator.id,
      operator_role: state.operator.role,
      reason: reason,
      user_message: "在演示前端更新线索状态为 " + target,
      primary_model: "qwen-plus",
    };
    api("POST", "/api/zenan/write-ops/preview", body)
      .then(function (data) {
        state.currentPreview = data;
        renderConfirmCard(data);
      })
      .catch(function (err) {
        if (err.payload && err.payload.data) {
          state.currentPreview = err.payload.data;
          renderConfirmCard(err.payload.data, err.message);
        } else {
          toast(err.message, true);
        }
      });
  }

  function renderConfirmCard(data, notice) {
    var host = $("confirmCardHost");
    if (!data) { host.innerHTML = ""; return; }
    var changes = (data.changes || []).map(function (c) {
      var field = c.field || c.key || "?";
      return '<div class="k">' + esc(field) + '</div><div>' +
        esc(c.before) + " → " + esc(c.after) + "</div>";
    }).join("");
    var html = '<div class="confirm-card">' +
      "<h4>确认卡片：" + esc(data.title || data.action_id) + "</h4>" +
      '<div class="kv">' +
      '<div class="k">请求 ID</div><div>' + esc(data.request_id) + "</div>" +
      '<div class="k">操作人</div><div>' + esc(data.operator_id) + "（" + esc(data.operator_role) + "）</div>" +
      '<div class="k">风险等级</div><div>' + esc(data.risk_level || "-") + "</div>" +
      '<div class="k">审计状态</div><div>' + esc(data.audit_status || "-") +
        (data.audit_reason ? "（" + esc(data.audit_reason) + "）" : "") + "</div>" +
      '<div class="k">操作状态</div><div>' + esc(data.status || "-") + "</div>" +
      '<div class="k">摘要</div><div>' + esc(data.summary || "-") + "</div>" +
      (changes ? '<div class="k">变更</div><div>' + changes + "</div>" : "") +
      "</div>";
    if (notice) {
      html += '<div class="muted small" style="margin-top:8px;color:var(--orange)">提示：' + esc(notice) + "</div>";
    }
    if (data.status === "pending_confirm" && data.confirm_token) {
      html += '<div class="row">' +
        '<button class="btn primary" id="confirmExecuteBtn">确认执行</button>' +
        '<button class="btn ghost" id="confirmCancelBtn">取消</button>' +
        "</div>";
    } else if (data.status === "pending_audit" || data.status === "pending") {
      html += '<div class="muted small" style="margin-top:8px;color:var(--orange)">该预案未通过自动审计或需人工复核，未写库；可在「操作记录」查看或补充原因后重新生成。</div>';
    } else if (data.status === "executed") {
      html += '<div class="muted small" style="margin-top:8px;color:var(--green)">已执行并写库。</div>';
    }
    html += "</div>";
    host.innerHTML = html;

    var confirmBtn = $("confirmExecuteBtn");
    if (confirmBtn) confirmBtn.onclick = function () { confirmPreview(); };
    var cancelBtn = $("confirmCancelBtn");
    if (cancelBtn) cancelBtn.onclick = function () { cancelPreview(); };
  }

  function confirmPreview() {
    var p = state.currentPreview;
    if (!p || !p.request_id || !p.confirm_token) return;
    var body = {
      request_id: p.request_id,
      confirm_token: p.confirm_token,
      confirm_turn_id: "turn-confirm-" + Date.now(),
      conversation_id: p.conversation_id || "demo",
      operator_id: state.operator.id,
      operator_role: state.operator.role,
      user_confirmation: "确认执行",
    };
    api("POST", "/api/zenan/write-ops/confirm", body)
      .then(function (data) {
        state.currentPreview = data;
        renderConfirmCard(data);
        toast("执行成功：" + (data.status || ""));
        recordOp(data, "confirm");
        if (state.currentLeadId) openLead(state.currentLeadId);
      })
      .catch(function (err) {
        if (err.payload && err.payload.data) {
          state.currentPreview = err.payload.data;
          renderConfirmCard(err.payload.data, err.message);
          recordOp(err.payload.data, "confirm-failed");
        }
        toast(err.message, true);
      });
  }

  function cancelPreview() {
    var p = state.currentPreview;
    if (!p || !p.request_id) return;
    var body = {
      request_id: p.request_id,
      conversation_id: p.conversation_id || "demo",
      turn_id: "turn-cancel-" + Date.now(),
      operator_id: state.operator.id,
      operator_role: state.operator.role,
      reason: "演示前端取消",
    };
    api("POST", "/api/zenan/write-ops/cancel", body)
      .then(function (data) {
        state.currentPreview = data;
        renderConfirmCard(data);
        toast("已取消");
        recordOp(data, "cancel");
      })
      .catch(function (err) { toast(err.message, true); });
  }

  function recordOp(data, kind) {
    state.ops.unshift({
      kind: kind,
      title: data.title || data.action_id || "写操作",
      request_id: data.request_id,
      status: data.status,
      audit_status: data.audit_status,
      audit_reason: data.audit_reason,
      target_table: data.target_table,
      target_id: data.target_id,
      time: new Date().toLocaleString(),
    });
    if (state.ops.length > 50) state.ops.length = 50;
  }

  function renderOps() {
    var host = $("opsList");
    if (!state.ops.length) {
      host.innerHTML = '<div class="empty">本次会话还没有写操作记录。</div>';
      return;
    }
    host.innerHTML = state.ops.map(function (op) {
      return '<div class="job-card"><div class="job-head"><strong>' + esc(op.title) +
        '</strong><span class="muted small">' + esc(op.time) + "</span></div>" +
        '<div class="muted small">request_id: ' + esc(op.request_id) +
        " · 状态: " + esc(op.status) +
        " · 审计: " + esc(op.audit_status || "-") +
        (op.audit_reason ? "（" + esc(op.audit_reason) + "）" : "") +
        " · 目标: " + esc(op.target_table || "-") + " #" + esc(op.target_id || "-") +
        "</div></div>";
    }).join("");
  }

  /* ---------------- 批量导入 ---------------- */
  function uploadImport() {
    var fileInput = $("importFile");
    if (!fileInput.files || !fileInput.files.length) {
      toast("请先选择 .xlsx / .csv 文件", true);
      return;
    }
    var form = new FormData();
    form.append("file", fileInput.files[0]);
    form.append("run_async", "true");
    form.append("created_by", String(state.operator.id));
    form.append("created_role", state.operator.role);
    form.append("link_lead", $("importLinkLead").checked ? "true" : "false");
    form.append("allow_duplicate", $("importAllowDup").checked ? "true" : "false");
    var owner = $("importOwnerId").value.trim();
    if (owner) form.append("owner_employee_id", owner);

    $("importBtn").disabled = true;
    $("importHint").textContent = "上传中…";
    api("POST", "/api/zenan/batch/jobs/excel", form, true)
      .then(function (data) {
        state.importJobId = data.job_id;
        renderImportJob(data);
        $("importHint").textContent = "已创建任务 #" + data.job_id;
        startPolling(data.job_id);
      })
      .catch(function (err) {
        $("importHint").textContent = "上传失败：" + err.message;
        toast(err.message, true);
      })
      .finally(function () { $("importBtn").disabled = false; });
  }

  function startPolling(jobId) {
    if (state.pollTimer) clearInterval(state.pollTimer);
    state.pollTimer = setInterval(function () {
      api("GET", "/api/zenan/batch/jobs/" + encodeURIComponent(jobId))
        .then(function (data) {
          renderImportJob(data);
          if (data.status === "success" || data.status === "failed" ||
              data.status === "partial_success" || data.status === "cancelled") {
            clearInterval(state.pollTimer);
            state.pollTimer = null;
            $("importHint").textContent = "任务已结束：" + data.status;
          }
        })
        .catch(function (err) {
          clearInterval(state.pollTimer);
          state.pollTimer = null;
          toast(err.message, true);
        });
    }, 1500);
  }

  function renderImportJob(data) {
    var items = data.items || [];
    var linked = 0, pending = 0, failed = 0;
    var rows = items.map(function (item) {
      var result = item.result || {};
      var lead = result.lead || {};
      if (lead.created) linked += 1;
      else if (lead.status === "pending_audit") pending += 1;
      else if (lead.status === "rejected" || lead.status === "failed") failed += 1;
      var fields = result.fields || {};
      var leadCell = "-";
      if (lead.created) {
        leadCell = '<button class="btn ghost" data-view-lead="' + esc(lead.lead_id) + '">线索 #' + esc(lead.lead_id) + "</button>";
      } else if (lead.status) {
        leadCell = esc(lead.status) + (lead.message ? "（" + esc(lead.message) + "）" : "");
      }
      return "<tr>" +
        "<td>" + esc(item.item_index + 1) + "</td>" +
        "<td>" + esc(fields.name || fields.customer_name || "-") + "</td>" +
        "<td>" + esc(fields.phone || fields.contact_info || "-") + "</td>" +
        "<td>" + esc(item.status) + (item.error_message ? "（" + esc(item.error_message) + "）" : "") + "</td>" +
        "<td>" + leadCell + "</td>" +
        "</tr>";
    }).join("");

    var html = '<div class="job-card">' +
      '<div class="job-head"><strong>任务 #' + esc(data.job_id) + " · " + esc(data.job_type) +
      '</strong><span class="badge">' + esc(data.status) + "</span></div>" +
      '<div class="progress"><div style="width:' + Number(data.progress_percent || 0) + '%"></div></div>' +
      '<div class="muted small">进度 ' + esc(data.processed) + "/" + esc(data.total) +
      " · 成功 " + esc(data.succeeded) + " · 失败 " + esc(data.failed) +
      " · link_lead=" + esc((data.params || {}).link_lead === true) +
      " · 已建线索 " + linked + " · 待审计 " + pending + " · 线索失败 " + failed + "</div>" +
      '<div class="row" style="margin-top:8px">' +
      '<button class="btn ghost" id="refreshJobBtn">刷新</button>' +
      '<button class="btn primary" id="jobToLeadsBtn"' + (data.status === "pending" || data.status === "running" ? " disabled" : "") + ">把已抽取条目转为线索</button>" +
      "</div>";
    if (items.length) {
      html += '<table class="table"><thead><tr><th>#</th><th>姓名</th><th>手机号</th><th>抽取状态</th><th>线索结果</th></tr></thead><tbody>' + rows + "</tbody></table>";
    }
    html += "</div>";
    $("importResult").innerHTML = html;

    $("refreshJobBtn").onclick = function () {
      api("GET", "/api/zenan/batch/jobs/" + encodeURIComponent(data.job_id))
        .then(renderImportJob)
        .catch(function (err) { toast(err.message, true); });
    };
    $("jobToLeadsBtn").onclick = function () {
      api("POST", "/api/zenan/batch/jobs/" + encodeURIComponent(data.job_id) + "/to-leads", {
        operator_id: state.operator.id,
        operator_role: state.operator.role,
        allow_duplicate: $("importAllowDup").checked,
        owner_employee_id: $("importOwnerId").value.trim() ? Number($("importOwnerId").value.trim()) : null,
      })
        .then(function (result) {
          toast("转线索完成：新建 " + result.linked + "，跳过 " + result.skipped + "，失败 " + result.failed);
          api("GET", "/api/zenan/batch/jobs/" + encodeURIComponent(data.job_id))
            .then(renderImportJob);
        })
        .catch(function (err) { toast(err.message, true); });
    };
  }

  /* ---------------- 事件绑定 ---------------- */
  function init() {
    // 操作人下拉
    var select = $("operatorSelect");
    select.innerHTML = OPERATORS.map(function (op) {
      return '<option value="' + op.id + ":" + op.role + '">' + esc(op.label) + "</option>";
    }).join("");
    select.value = state.operator.id + ":" + state.operator.role;
    select.onchange = function () {
      var parts = select.value.split(":");
      saveOperator({ id: Number(parts[0]), role: parts[1] });
      state.leads.offset = 0;
      loadLeads();
      $("leadDetail").hidden = true;
      state.currentLeadId = null;
    };

    $("apiHint").textContent = API_ROOT ? "后端：" + API_ROOT : "后端：同源 /api/zenan";

    document.querySelectorAll(".tab").forEach(function (btn) {
      btn.onclick = function () { switchTab(btn.dataset.tab); };
    });

    $("leadSearchBtn").onclick = function () {
      state.leads.offset = 0;
      loadLeads();
    };
    $("leadResetBtn").onclick = function () {
      $("leadName").value = "";
      $("leadPhone").value = "";
      $("leadStatus").value = "";
      state.leads.offset = 0;
      loadLeads();
    };
    $("leadTableBody").addEventListener("click", function (event) {
      var btn = event.target.closest("[data-view-lead]");
      if (btn) openLead(btn.dataset.viewLead);
    });
    $("importResult").addEventListener("click", function (event) {
      var btn = event.target.closest("[data-view-lead]");
      if (btn) {
        switchTab("leads");
        openLead(btn.dataset.viewLead);
      }
    });
    $("detailCloseBtn").onclick = function () {
      $("leadDetail").hidden = true;
      state.currentLeadId = null;
      state.currentLead = null;
    };
    $("recBtn").onclick = loadRecommendation;
    $("statusTarget").onchange = function () {
      $("lostReasonWrap").hidden = $("statusTarget").value !== "lost";
    };
    $("statusPreviewBtn").onclick = buildStatusPreview;
    $("importBtn").onclick = uploadImport;
    $("opsRefreshBtn").onclick = renderOps;

    loadLeads();
  }

  document.addEventListener("DOMContentLoaded", init);
})();
