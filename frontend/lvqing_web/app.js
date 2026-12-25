/* 官网客服前端：调用 /api/lvqing/chat/message，展示回复、引用来源与推荐项目。 */
(function () {
  "use strict";

  var API_BASE = "/api/lvqing";
  var params = new URLSearchParams(window.location.search);
  var staffView = params.get("view") === "staff";
  var channel = ["web", "h5", "wecom", "wechat_official_account", "mini_program"].includes(params.get("channel"))
    ? params.get("channel") : "web";
  var STORAGE_KEY = staffView ? "lvqing_staff_chat_session" : "lvqing_chat_session";
  var SESSION_TTL_MS = 24 * 60 * 60 * 1000;
  var storage = staffView ? sessionStorage : localStorage;
  var staffToken = "";
  var staffReady = false;
  var WELCOME =
    "您好，我是粤教服务的 AI 留学顾问吕青。可以问我留学政策、项目推荐、活动报名或常见问题。";

  var $messages = document.getElementById("messages");
  var $composer = document.getElementById("composer");
  var $input = document.getElementById("input");
  var $send = document.getElementById("send");
  var $quick = document.getElementById("quickReplies");
  var $newChat = document.getElementById("newChat");
  var $modeLink = document.getElementById("modeLink");
  var $staffTab = document.getElementById("staffTab");
  var $featureNav = document.querySelector(".feature-nav");
  var $featurePanel = document.getElementById("featurePanel");
  var activePanel = "";

  var sessionId = "";
  var busy = false;

  try {
    var storedSession = JSON.parse(storage.getItem(STORAGE_KEY) || "null");
    if (storedSession && typeof storedSession.id === "string" &&
        Date.now() - storedSession.updatedAt < SESSION_TTL_MS &&
        Date.now() >= storedSession.updatedAt) {
      sessionId = storedSession.id;
    } else {
      storage.removeItem(STORAGE_KEY);
    }
  } catch (e) {
    sessionId = "";
  }

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }

  function scrollToBottom() {
    $messages.scrollTop = $messages.scrollHeight;
  }

  function addBubble(role, text) {
    var wrap = el("div", "msg " + role);
    wrap.appendChild(el("div", "bubble", text));
    $messages.appendChild(wrap);
    scrollToBottom();
    return wrap;
  }

  function addSystem(text) {
    var wrap = el("div", "msg assistant");
    var bubble = el("div", "bubble", text);
    bubble.style.background = "#fff7e6";
    bubble.style.borderColor = "#ffe2b3";
    bubble.style.color = "#8a5a00";
    wrap.appendChild(bubble);
    $messages.appendChild(wrap);
    scrollToBottom();
  }

  function addTyping() {
    var wrap = el("div", "msg assistant typing");
    wrap.appendChild(el("div", "bubble", "正在思考…"));
    $messages.appendChild(wrap);
    scrollToBottom();
    return wrap;
  }

  function formatPrice(price) {
    if (price === null || price === undefined || price === "") return "";
    var n = Number(price);
    if (!Number.isFinite(n)) return String(price);
    return "¥" + n.toLocaleString("zh-CN");
  }

  function renderCitations(citations) {
    if (!citations || !citations.length) return null;
    var details = el("details", "citations");
    details.appendChild(el("summary", "", "参考来源（" + citations.length + "）"));
    var list = el("ul");
    citations.forEach(function (c) {
      var title = c.title || c.source_file || "知识库资料";
      var extra = [];
      if (c.version) extra.push("版本 " + c.version);
      if (c.effective_date) extra.push("生效 " + c.effective_date);
      var line = title + (extra.length ? "（" + extra.join("，") + "）" : "");
      list.appendChild(el("li", "", line));
    });
    details.appendChild(list);
    return details;
  }

  function renderRecommendations(recs) {
    if (!recs || !recs.length) return null;
    var box = el("div", "recs");
    recs.forEach(function (rec) {
      var card = el("div", "rec");
      card.appendChild(el("h3", "", rec.project_name || "项目推荐"));

      var meta = [];
      if (rec.category) meta.push(rec.category);
      if (rec.duration) meta.push("学制 " + rec.duration);
      var price = formatPrice(rec.price);
      if (price) meta.push("参考费用 " + price);
      if (meta.length) card.appendChild(el("div", "meta", meta.join(" · ")));

      if (rec.description) card.appendChild(el("p", "", rec.description));

      if (rec.reasons && rec.reasons.length) {
        var reasons = el("p", "", "匹配点：" + rec.reasons.join("；"));
        reasons.style.color = "#2f6bff";
        card.appendChild(reasons);
      }
      if (rec.risks && rec.risks.length) {
        var risk = el("p", "feature-error", "请核对：" + rec.risks.join("；"));
        card.appendChild(risk);
      }

      if (rec.tags && rec.tags.length) {
        var tags = el("div", "tags");
        rec.tags.forEach(function (t) {
          tags.appendChild(el("span", "tag", String(t)));
        });
        card.appendChild(tags);
      }
      box.appendChild(card);
    });
    return box;
  }

  function renderReply(data) {
    var wrap = addBubble("assistant", data.reply || "（没有返回内容）");
    var extra = el("div", "msg-extra");

    var citations = renderCitations(data.citations);
    if (citations) extra.appendChild(citations);

    var recs = renderRecommendations(data.recommendations);
    if (recs) extra.appendChild(recs);

    if (data.handoff && data.handoff.ticket_id) {
      var handoff = el("div", "handoff-card");
      handoff.appendChild(el("strong", "", "人工工单 " + data.handoff.ticket_id));
      handoff.appendChild(el("p", "", data.handoff.status === "waiting" ? "顾问上线后联系" : "正在等待顾问接入"));
      if (data.handoff.lead_preview_status === "pending_confirmation") {
        handoff.appendChild(el("p", "", "员工请核对上方线索预览，再回复“确认提交线索”或“取消提交线索”。"));
      }
      extra.appendChild(handoff);
    }

    if (data.pending_intents && data.pending_intents.length) {
      var pending = el("p", "meta", "待继续：" + data.pending_intents.map(function (item) { return item.label; }).join("、"));
      extra.appendChild(pending);
    }

    if (extra.childNodes.length) {
      wrap.appendChild(extra);
      scrollToBottom();
    }
  }

  function setBusy(value) {
    busy = value;
    $send.disabled = value;
    $input.disabled = false;
    $send.textContent = value ? "发送中" : "发送";
  }

  function autoGrow() {
    $input.style.height = "auto";
    $input.style.height = Math.min($input.scrollHeight, 120) + "px";
  }

  async function send(rawText) {
    if (busy) return;
    if (staffView && !staffReady) {
      addSystem("请先在同一浏览器标签页登录员工工作台，再返回员工入口。");
      return;
    }
    var message = String(rawText === undefined ? $input.value : rawText).trim();
    if (!message) return;

    setBusy(true);
    addBubble("user", message);
    $input.value = "";
    autoGrow();

    var typing = addTyping();
    try {
      var headers = { "Content-Type": "application/json" };
      if (staffReady) headers["X-Session-Token"] = staffToken;
      var res = await fetch(API_BASE + "/chat/message", {
        method: "POST",
        headers: headers,
        body: JSON.stringify({
          session_id: sessionId || null,
          message: message,
          channel: channel,
        }),
      });
      var body = await res.json();
      typing.remove();
      if (!res.ok || body.code !== 0) {
        addSystem(body.message || "服务暂时不可用，请稍后重试。");
      } else {
        var data = body.data || {};
        if (data.session_id) {
          sessionId = data.session_id;
          try {
            storage.setItem(STORAGE_KEY, JSON.stringify({ id: sessionId, updatedAt: Date.now() }));
          } catch (e) {
            /* 隐私模式下 localStorage 不可用时忽略 */
          }
        }
        renderReply(data);
      }
    } catch (err) {
      typing.remove();
      addSystem("网络异常，请确认客服服务已启动后重试。");
    } finally {
      setBusy(false);
      $input.focus();
    }
  }

  async function resetChat() {
    if (busy) return;
    if (sessionId) {
      try {
        await fetch(API_BASE + "/chat/session/" + encodeURIComponent(sessionId), {
          method: "DELETE",
        });
      } catch (e) {
        /* 忽略关闭失败，本地重置即可 */
      }
    }
    sessionId = "";
    try {
      storage.removeItem(STORAGE_KEY);
    } catch (e) {
      /* ignore */
    }
    $messages.innerHTML = "";
    addBubble("assistant", WELCOME);
  }

  async function restoreHistory() {
    addBubble("assistant", WELCOME);
    if (!sessionId) return;
    try {
      var res = await fetch(
        API_BASE + "/chat/history/" + encodeURIComponent(sessionId) + "?limit=20"
      );
      var body = await res.json();
      if (res.ok && body.code === 0 && body.data && body.data.messages) {
        var cutoff = Date.now() - SESSION_TTL_MS;
        body.data.messages.forEach(function (msg) {
          var timestamp = msg.create_time ? new Date(msg.create_time.replace(" ", "T") + "+08:00").getTime() : 0;
          if (!timestamp || timestamp < cutoff) return;
          if (msg.role === "user" || msg.role === "assistant") {
            addBubble(msg.role, msg.content || "");
          }
        });
      }
    } catch (e) {
      /* 恢复失败不影响新对话 */
    }
  }

  async function fetchData(path, options) {
    var res = await fetch(API_BASE + path, options || {});
    var body = await res.json();
    if (!res.ok || body.code !== 0) throw new Error(body.message || "接口暂时不可用");
    return body.data || {};
  }

  function panel(title, hint) {
    $featurePanel.replaceChildren(el("h2", "", title), el("p", "", hint));
    var list = el("div", "feature-list");
    $featurePanel.appendChild(list);
    return list;
  }

  function item(list, title, details, action, label) {
    var card = el("div", "feature-item");
    card.appendChild(el("strong", "", title));
    card.appendChild(el("small", "", details));
    if (action) {
      var button = el("button", "", label || "咨询这项");
      button.type = "button";
      button.addEventListener("click", action);
      card.appendChild(button);
    }
    list.appendChild(card);
  }

  async function showPanel(name) {
    activePanel = activePanel === name ? "" : name;
    $featurePanel.hidden = !activePanel;
    $featureNav.querySelectorAll("button").forEach(function (button) {
      button.setAttribute("aria-pressed", String(button.dataset.panel === activePanel));
    });
    if (!activePanel) return;
    var current = activePanel;
    if (name === "projects") {
      var list = panel("找项目", "填写条件后查看在招项目。费用和适合程度以项目详情及顾问确认结果为准。");
      var form = el("form");
      var country = el("input"); country.placeholder = "意向国家，如新加坡"; country.setAttribute("aria-label", "意向国家");
      var education = el("input"); education.placeholder = "当前学历，如本科"; education.setAttribute("aria-label", "当前学历");
      var budget = el("input"); budget.type = "number"; budget.min = "0"; budget.placeholder = "预算上限（元）"; budget.setAttribute("aria-label", "预算上限，单位元");
      var submit = el("button", "", "查看推荐"); submit.type = "submit";
      form.append(country, education, budget, submit);
      $featurePanel.insertBefore(form, list);
      form.addEventListener("submit", async function (event) {
        event.preventDefault();
        list.replaceChildren(el("p", "", "正在查询…"));
        var query = { country: country.value.trim(), education: education.value.trim() };
        if (budget.value) query.budget_max = Number(budget.value);
        try {
          var data = await fetchData("/recommend", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(query) });
          if (activePanel !== current) return;
          list.replaceChildren();
          if (data.need_more_info) item(list, "还需补充条件", (data.missing || []).join("、"));
          else if (!data.recommendations || !data.recommendations.length) item(list, "暂无匹配项目", "请调整条件或联系顾问。");
          else list.appendChild(renderRecommendations(data.recommendations));
        } catch (error) { list.replaceChildren(el("p", "feature-error", error.message)); }
      });
    } else if (name === "events") {
      var eventList = panel("近期活动", "查看当前场次。点击后进入对话核对活动信息，咨询不等于报名。");
      try {
        var events = await fetchData("/events");
        if (activePanel !== current) return;
        eventList.replaceChildren();
        if (!events.events || !events.events.length) item(eventList, "暂无活动", "请稍后查看。");
        (events.events || []).forEach(function (event) {
          item(eventList, event.event_name, [event.start_time, event.location, "余位 " + event.remaining].filter(Boolean).join(" · "), function () {
            send("请介绍“" + event.event_name + "”的活动时间、地点和报名方式");
            $featurePanel.hidden = true;
            activePanel = "";
          }, "咨询活动");
        });
      } catch (error) { eventList.replaceChildren(el("p", "feature-error", error.message)); }
    } else if (name === "human") {
      var humanList = panel("转人工", "客服可先记录工单，人工在线时间以当前服务状态为准。");
      try {
        var status = await fetchData("/handoff/status");
        if (activePanel !== current) return;
        humanList.replaceChildren();
        item(humanList, status.is_online ? "人工当前在线" : "人工当前离线", status.hours + (status.next_online_time ? " · 下次上线 " + status.next_online_time : ""), function () { send("我要转人工"); }, "生成转人工工单");
      } catch (error) { humanList.replaceChildren(el("p", "feature-error", error.message)); }
    } else if (name === "staff") {
      var staffList = panel("员工运行状态", "仅供已验证员工查看服务概况。线索提交仍需在对话中核对预览并确认。");
      if (!staffReady) { item(staffList, "未连接员工会话", "请在同一标签页登录工作台后返回。", function () { location.href = "/workbench/"; }, "打开工作台"); return; }
      try {
        var results = await Promise.all([fetchData("/monitor/metrics"), fetchData("/knowledge/stats"), fetchData("/llm/models/health")]);
        if (activePanel !== current) return;
        staffList.replaceChildren();
        item(staffList, "接口请求", "总数 " + (results[0].requests?.total ?? "—") + " · 成功率 " + (results[0].requests?.success_rate ?? "—"));
        item(staffList, "知识库", "可用切片 " + (results[1].usable_chunks ?? "—") + " · 缺失向量 " + (results[1].missing_embedding ?? "—"));
        item(staffList, "模型配置", "健康记录已返回；主备模型真实切换以 Dify 工作流运行记录为准。");
      } catch (error) { staffList.replaceChildren(el("p", "feature-error", error.message)); }
    }
  }

  $composer.addEventListener("submit", function (event) {
    event.preventDefault();
    send();
  });

  $input.addEventListener("keydown", function (event) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      send();
    }
  });

  $input.addEventListener("input", autoGrow);

  if ($quick) {
    $quick.addEventListener("click", function (event) {
      var btn = event.target.closest("button");
      if (btn) send(btn.textContent);
    });
  }

  if ($newChat) {
    $newChat.addEventListener("click", resetChat);
  }
  $featureNav.addEventListener("click", function (event) {
    var button = event.target.closest("button[data-panel]");
    if (button) showPanel(button.dataset.panel);
  });
  if (staffView) {
    $modeLink.textContent = "访客入口";
    $modeLink.href = "?" + new URLSearchParams({ channel: channel }).toString();
    $staffTab.hidden = false;
    try { staffToken = sessionStorage.getItem("workbench:session") || ""; } catch (e) { staffToken = ""; }
    if (staffToken) {
      fetch(API_BASE + "/chat/staff-context", { headers: { "X-Session-Token": staffToken }, cache: "no-store" })
        .then(function (res) { return res.json().then(function (body) { return res.ok && body.code === 0; }); })
        .then(function (valid) {
          staffReady = valid;
          if (valid) restoreHistory();
          else {
            sessionId = "";
            try { storage.removeItem(STORAGE_KEY); } catch (e) { /* ignore */ }
            addBubble("assistant", WELCOME);
            addSystem("员工会话已失效，请从工作台重新登录。");
          }
        })
        .catch(function () {
          sessionId = "";
          addBubble("assistant", WELCOME);
          addSystem("暂时无法验证员工会话，请稍后重试。");
        });
    } else {
      sessionId = "";
      try { storage.removeItem(STORAGE_KEY); } catch (e) { /* ignore */ }
      addBubble("assistant", WELCOME);
      addSystem("员工入口需要工作台会话。请在同一标签页登录工作台后再打开此页。");
    }
  } else {
    $modeLink.href = "?" + new URLSearchParams({ view: "staff", channel: channel }).toString();
    restoreHistory();
  }
})();
