// 凭证和学生会话 ID 仅限本标签页。客服只持久化脱敏问答。
const chatRoles = ['visitor', 'prospect']
const chatTTL = 24 * 60 * 60 * 1000
export const sessionToken = () => sessionStorage.getItem('portal:session')
export const setSession = token => sessionStorage.setItem('portal:session', token)
export const readLocal = key => JSON.parse(localStorage.getItem('portal:' + key))
export const saveLocal = (key, value) => localStorage.setItem('portal:' + key, JSON.stringify(value))

export function clearChat(role) {
  if (role === 'prospect') sessionStorage.removeItem('portal:prospectUpdatedAt')
  sessionStorage.removeItem('portal:' + role)
  sessionStorage.removeItem('portal:chat:' + role)
  if (chatRoles.includes(role)) localStorage.removeItem('portal:chat:' + role)
}

export function clearSession() {
  sessionStorage.removeItem('portal:session')
  for (const role of [...chatRoles, 'student']) clearChat(role)
}

export function safeText(value) {
  const text = String(value ?? '').replace(/<think\b[^>]*>[\s\S]*?(?:<\/think\s*>|$)|<\/think\s*>/gi, '').trim()
  const privateFields = /dimension[_ ]?scores?|composite_score|psych_alert|risk_level|心理.{0,6}(风险|预警|危机)|风险等级|触发词|负向标签|session_token|binding_code|password/i
  const credentials = /(?:绑定码|密码|验证码)\s*(?:[:：=是为]\s*\S|[a-z0-9_-]{3,})/i
  if (privateFields.test(text) || credentials.test(text)) {
    return '涉及隐私的信息已隐藏'
  }
  return text.replace(/[\w.+%-]+@[\w.-]+/g, '***@***')
    .replace(/\b\d{17}[\dXx]\b/g, '********')
    .replace(/\+\d{1,3}(?:[ ().-]*\d){7,14}/g, '***')
    .replace(/(?:\+?86[ -]?)?1[3-9]\d[ -]?\d{4}[ -]?\d{4}/g, number => {
      const digits = number.replace(/\D/g, '').slice(-11)
      return digits.slice(0, 3) + '****' + digits.slice(-4)
    })
    .replace(/\b0\d{2,3}[- ]?\d{7,8}\b/g, '***')
}

export function customerTurn(query, answer, signup) {
  // 报名时用户可能只发姓名。历史和后续客服上下文只保留脱敏回执。
  return { query: signup ? '活动报名' : safeText(query), answer: safeText(answer) }
}

function recent(history) {
  return history.slice(-10).map(({ query, answer }) => ({
    query: safeText(query), answer: safeText(answer)
  }))
}

export function readChat(role) {
  try {
    if (role === 'student') {
      const data = JSON.parse(sessionStorage.getItem('portal:student'))
      return { history: [], conversation_id: data?.conversation_id || '' }
    }
    if (!chatRoles.includes(role)) return { history: [] }
    const data = readLocal('chat:' + role)
    const age = Date.now() - data?.updatedAt
    if (Number.isFinite(data?.updatedAt) && age >= 0 && age < chatTTL &&
        Array.isArray(data.history) && data.history.every(turn =>
          typeof turn?.query === 'string' && typeof turn?.answer === 'string')) {
      // 同源的两个标签页可登录不同潜客，仅恢复当前会话写过的那份记录。
      if (role === 'prospect' && sessionStorage.getItem('portal:prospectUpdatedAt') !== String(data.updatedAt)) {
        return { history: [] }
      }
      return { history: recent(data.history), ...(data.pending_action && { pending_action: data.pending_action }) }
    }
  } catch {
    // 损坏的记录与过期记录统一清理。
  }
  clearChat(role)
  return { history: [] }
}

export function saveChat(role, { history, conversation_id, pending_action }) {
  if (role === 'student') {
    sessionStorage.setItem('portal:student', JSON.stringify({ conversation_id }))
  } else if (chatRoles.includes(role)) {
    const updatedAt = Date.now()
    saveLocal('chat:' + role, { history: recent(history), updatedAt, pending_action })
    if (role === 'prospect') sessionStorage.setItem('portal:prospectUpdatedAt', String(updatedAt))
  }
}
