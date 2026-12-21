// 统一企业助手的轻量增强样式；来源始终由每轮实际处理结果决定。
const STYLE_ID = 'junjie-assistant-center-style'
const href = new URL('./assistant-center.css', import.meta.url).href
export function ensureAssistantStyle(doc = document) {
  if (!doc?.head || doc.getElementById(STYLE_ID)) return
  const link = doc.createElement('link'); link.id = STYLE_ID; link.rel = 'stylesheet'; link.href = href
  doc.head.append(link)
}
