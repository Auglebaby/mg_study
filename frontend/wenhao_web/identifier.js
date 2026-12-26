"use strict";
// 公网 HTTP 下 randomUUID 可能不可用。访客凭据与消息去重键均使用系统随机源。
function wenhaoId() {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  const hex = Array.from(bytes, x => x.toString(16).padStart(2, "0")).join("");
  return hex.replace(/^(........)(....)(....)(....)/, "$1-$2-$3-$4-");
}
