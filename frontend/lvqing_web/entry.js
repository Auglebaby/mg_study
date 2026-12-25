/* 可选的跨端入口适配器：宿主只需引入脚本并标记自己的入口元素。 */
(function () {
  "use strict";

  var channels = ["web", "h5", "wecom", "wechat_official_account", "mini_program"];

  function entryUrl(mode, channel) {
    if (mode !== "visitor" && mode !== "staff") return "";
    if (!channels.includes(channel)) return "";
    var query = new URLSearchParams({ channel: channel });
    if (mode === "staff") query.set("view", "staff");
    return "/api/lvqing/web/?" + query.toString();
  }

  document.addEventListener("click", function (event) {
    var target = event.target.closest("[data-lvqing-entry]");
    if (!target) return;
    var url = entryUrl(target.dataset.lvqingEntry, target.dataset.lvqingChannel || "web");
    if (!url) return;
    event.preventDefault();
    window.location.assign(url);
  });

  window.LvqingEntry = { url: entryUrl };
})();
