// 会话凭证与客服历史分开。只有位置和关怀时间可跨标签页。
export const sessionToken = () => sessionStorage.getItem('portal:session')
export const setSession = token => sessionStorage.setItem('portal:session', token)
export const readLocal = key => JSON.parse(localStorage.getItem('portal:' + key))
export const saveLocal = (key, value) => localStorage.setItem('portal:' + key, JSON.stringify(value))

export function clearSession() {
  for (const key of ['session', 'visitor', 'prospect', 'student']) {
    sessionStorage.removeItem('portal:' + key)
  }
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

export function readChat(role) {
  const data = JSON.parse(sessionStorage.getItem('portal:' + role))
  return { history: data?.history ?? [], conversation_id: data?.conversation_id ?? '' }
}

export function saveChat(role, { history, conversation_id }) {
  const data = { conversation_id }
  if (role !== 'student') {
    data.history = history.slice(-10).map(({ query, answer }) => ({
      query: safeText(query), answer: safeText(answer)
    }))
  }
  sessionStorage.setItem('portal:' + role, JSON.stringify(data))
}
