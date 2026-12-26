"use strict";
let selected = "",
  revision = 0;
const fromPortal = new URLSearchParams(location.search).get("from") === "portal";
let draft = "";
let reference = "";
let faqId;
const outcomes = { yes: "已解决", partial: "部分解决", no: "未解决" };
async function init() {
  token = sessionStorage.getItem(fromPortal ? "portal:session" : "customerToken") || "";
  if (!token) guest = localStorage.qualityVisitor ||= wenhaoId();
  if (fromPortal) {
    const raw = sessionStorage.getItem("portal:consultation-draft");
    sessionStorage.removeItem("portal:consultation-draft");
    if (raw) {
      let item;
      try {
        item = JSON.parse(raw) || {};
      } catch {
        item = {};
      }
      if (Number.isSafeInteger(item.id) && item.id > 0) faqId = item.id;
      draft = String(item.question || "").slice(0, 512);
      reference = String(item.answer || "").slice(0, 3800);
    }
  }
  demo = (await api("quality/context")).demo;
  root.innerHTML =
    '<main class="chat"><header>' +
    brand(fromPortal ? "镁学 · 留学咨询" : "留学咨询") +
    (demo ? '<span class="demo">模拟客服</span>' : "") +
    '<span class="spacer"></span><button id="login">' +
    (fromPortal ? "返回官网" : token ? "退出账号" : "登录") +
    '</button></header><div class="row bar"><select aria-label="历史会话" id="sessions"></select><button id="new">新咨询</button></div><div class="scroll" id="chat"></div><div id="composer"></div></main>';
  $("#login").onclick = () => {
    if (fromPortal) return location.assign("/portal/#faq");
    if (token) {
      sessionStorage.removeItem("customerToken");
      location.reload();
      return;
    }
    dialog(
      "同步本人会话",
      '<label>平台会话令牌<input type="password" required name="token" autocomplete="off"></label><p>登录后只展示账号下的会话。匿名记录仍保留在当前浏览器的访客身份下。</p>',
      async (f) => {
        token = f.token.trim();
        try {
          await api("chat-sessions");
          sessionStorage.customerToken = token;
          location.reload();
        } catch (e) {
          token = "";
          throw e;
        }
      },
      "登录",
    );
  };
  $("#new").onclick = () =>
    dialog(
      "新咨询",
      (draft ? "<p><strong>" + esc(draft) + "</strong></p><p>官网答复 · " +
        esc(reference) + "</p><p>开始咨询后可编辑问题，点击发送才会提交问题。</p>" : "") +
      '<label>如何称呼你？<input name="name" maxlength="48" required value="访客"></label><p>本次咨询将用于客服与质量复核，请勿填写敏感信息。</p>',
      async (f) => {
        const c = await api("chat-sessions", {
          channel:
            new URLSearchParams(location.search).get("channel") === "wechat"
              ? "wechat"
              : innerWidth < 760
                ? "h5"
                : "pc",
          name: f.name,
        });
        modal.close();
        await historyList(c.id);
        const input = $("#composer textarea");
        if (input && draft && selected === c.id) {
          input.value = draft.slice(0, 4000);
          if (faqId) {
            input.dataset.faq = faqId;
            input.dataset.question = input.value;
          }
          input.focus();
          draft = "";
        }
      },
      "开始咨询",
    );
  $("#sessions").onchange = (e) => read(e.target.value);
  await historyList();
  if (draft) $("#new").click();
}
async function historyList(id) {
  const list = await api("chat-sessions");
  $("#sessions").innerHTML = list.length
    ? options(
        Object.fromEntries(
          list.map((c) => [
            c.id,
            when(c.time) + " · " + statusName[c.status] + " · " + c.name,
          ]),
        ),
        id,
      )
    : "<option>暂无咨询</option>";
  if (list.length) await read(id || list[0].id);
  else
    $("#chat").innerHTML =
      '<div class="empty"><h2>今天想了解什么？</h2><p>点击「新咨询」开始对话</p></div>';
}
async function read(id, poll = false) {
  selected = id;
  const seq = ++revision,
    c = await api("chat-sessions/" + id);
  if (seq !== revision) return;
  const log = $("#chat");
  const key = id + "-" + c.messages.length + "-" + c.status + "-" + c.stars;
  if (poll && key === log.dataset.key) return;
  log.dataset.key = key;
  log.innerHTML =
    c.messages
      .map(
        (m) =>
          '<section class="msg ' +
          (m.role === "user" ? "assistant" : "user") +
          '"><small>' +
          { user: "我", human: "人工客服", assistant: "智能客服" }[m.role] +
          "　" +
          m.time.slice(11) +
          '</small><div class="bubble">' +
          esc(m.content) +
          "</div>" +
          (m.citation ? "<small>" + esc(m.citation) + "</small>" : "") +
          "</section>",
      )
      .join("") ||
    '<p class="empty">' +
      (demo
        ? "试着问「服务费用」「签证材料」或「能保证录取吗？」"
        : "请发送你的留学问题") +
      "</p>";
  log.scrollTop = log.scrollHeight;
  if (poll && c.status === "active") return;
  if (c.status === "active") {
    $("#composer").innerHTML =
      '<form><textarea rows="2" placeholder="输入咨询内容" aria-label="咨询内容" required maxlength="4000"></textarea><div class="actions"><button type="button" class="plain" id="close">结束咨询</button><button type="button" id="handoff">转人工</button><button class="primary">发送</button></div></form>';
    $("#handoff").onclick = () => {
      if (!confirm("确认将本次会话转交人工客服？")) return;
      const input = $("#composer textarea");
      const message = input.value.trim();
      if (message.length > 3994) return toast("请先发送当前问题，再转人工。");
      input.value = message ? message + "；请转人工" : "请转人工";
      $("#composer form").requestSubmit($("#composer .primary"));
    };
    $("#close").onclick = () =>
      preview(
        "chat-sessions/" + id + "/close",
        {},
        "结束本次咨询后将无法继续发送消息",
        () => historyList(id),
      );
    $("#composer form").onsubmit = async (e) => {
      e.preventDefault();
      const input = $("textarea"),
        b = e.submitter || $("#composer .primary");
      b.disabled = true;
      try {
        const content = input.value.trim();
        if (!content) return;
        if (input.dataset.last !== content) {
          input.dataset.event = wenhaoId();
          input.dataset.last = content;
        }
        const query = content === input.dataset.question
          ? "?portal_faq_id=" + input.dataset.faq : "";
        await api("chat-sessions/" + id + "/messages" + query, {
          content,
          event_id: input.dataset.event,
        });
        if (selected === id) await read(id);
      } finally {
        b.disabled = false;
      }
    };
  } else {
    $("#composer").innerHTML =
      '<div class="actions">' +
      (c.stars
        ? "感谢评价　" + "★".repeat(c.stars)
        : '<button id="rate" class="primary">评价本次咨询</button>') +
      "</div>";
    if (!c.stars)
      $("#rate").onclick = () =>
        dialog(
          "本次咨询体验如何？",
          '<label>满意度<select name="stars">' +
            options({ 1: "★", 2: "★★", 3: "★★★", 4: "★★★★", 5: "★★★★★" }, 5) +
            '</select></label><label>问题是否解决？<select name="resolved">' +
            options(outcomes) +
            '</select></label><label>反馈（选填）<textarea name="feedback" maxlength="500"></textarea></label>',
          (f) =>
            preview(
              "chat-sessions/" + id + "/ratings",
              { ...f, stars: +f.stars },
              f.stars + " 星 · " + outcomes[f.resolved] + "\n" + f.feedback,
              () => read(id),
            ),
          "预览并提交",
        );
  }
}
init().catch(() => {
  root.innerHTML = '<main class="chat"><section class="empty"><h2>咨询暂时不可用</h2>' +
    '<p>请检查浏览器存储权限或返回官网重新登录。</p>' +
    '<button class="primary">重新加载</button> <a href="/portal/">返回官网</a></section></main>';
  $("main button").onclick = () => location.reload();
});
setInterval(() => {
  if (selected && !document.hidden && $("#close") && !modal.open)
    read(selected, true);
}, 5000);
