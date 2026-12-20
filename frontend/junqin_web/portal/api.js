// 仅学生本人可用的齐镁接口。请求方法与路径一起匹配，查询参数不参与路由。
const studentRoutes = {
  GET: /^\/api\/qimei\/(?:academic\/deadlines|progress|chat\/(?:language|popular-questions|sessions(?:\/\d+\/messages)?|memories|handovers))$/,
  POST: /^\/api\/qimei\/chat\/(?:messages|feedback|memories\/\d+\/(?:confirm|correct|reject))$/,
  DELETE: /^\/api\/qimei\/chat\/memories(?:\/\d+)?$/
}

function publicReason(path, method, status, message) {
  const leave = method === 'POST' && path.startsWith('/api/junqin/leave/') && [403, 503].includes(status)
  if (!leave && !path.startsWith('/api/qimei/chat/')) return ''
  // 仅保留短中文业务提示，排除字段名、凭证、联系方式及异常栈。
  if (typeof message !== 'string' || !/^[\p{Script=Han}，。、！？（） ]{1,96}$/u.test(message) ||
      /密钥|令牌|口令|密码|绑定码|验证码|凭证|堆栈|跟踪|预警|风险等级/.test(message)) return ''
  return message
}

export async function api(path, { body, token, signal, method = body === undefined ? 'GET' : 'POST' } = {}) {
  const url = new URL(path, location.origin)
  if (!['http:', 'https:'].includes(url.protocol) || url.origin !== location.origin ||
      url.username || url.password || !Object.hasOwn(studentRoutes, method) ||
      (body !== undefined && method !== 'POST') ||
      !(/^\/api\/(junqin|lvqing)\//.test(url.pathname) || studentRoutes[method].test(url.pathname))) {
    throw new Error('接口地址无效')
  }

  const headers = { Accept: 'application/json', 'X-Session-Token': token ?? '' }
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  const response = await fetch(url, {
    method, headers, signal, redirect: 'error',
    cache: 'no-store', body: JSON.stringify(body)
  })
  const payload = await response.json().catch(() => null)
  signal?.throwIfAborted()
  if (!response.ok || payload?.code !== 0) {
    const reason = publicReason(url.pathname, method, response.status, payload?.message)
    const code = Number.isSafeInteger(payload?.code) ? payload.code : undefined
    throw Object.assign(new Error('请求未完成'), { status: response.status, code, reason })
  }
  return payload.data
}
