import { mask } from './ui.js'
import { sessionSignal, sessionToken } from './storage.js'
import { demoApi, isFullDemo } from './demo-api.mjs?v=20261223-full-demo-v6'

function failure(path, method, status, payload) {
  const write = method !== 'GET'
  const business = /^\/api\/junqin\/(leave|feedback|scores)\//.test(path)
  const difyChat = path === '/api/junqin/dify/chat'
  const junqin = path.startsWith('/api/junqin/')
  const exposed = (status === 409 && junqin) || (write && business && [403, 503].includes(status)) || (difyChat && [403, 409, 422, 503].includes(status))
  const rawReason = String(payload?.message || '')
  const reason = exposed && /^[\p{Script=Han}「」：:#0-9，。、！？（） ]{1,96}$/u.test(rawReason) &&
    !/密钥|令牌|口令|密码|绑定码|验证码|凭证|堆栈|跟踪|预警|风险等级/.test(rawReason) ? rawReason : ''
  let message = ({
    400: '请核对填写的信息后重试。',
    401: '登录状态已失效，请重新登录。',
    403: '当前账号无法办理，请核对身份或联系负责人。',
    404: '没有找到该记录，请刷新列表。',
    409: '记录已变更或预览已失效，请刷新后重新核对。',
    422: '请检查必填项、格式和取值范围。'
  })[status] || (write ? '未能确认操作结果，请先核实记录。' : '服务暂不可用，请稍后重试。')
  if (reason) message = reason
  else if (write && business && [403, 503].includes(status)) message = '操作未获放行。请核对审批内容与审计服务状态。'
  else if (write && /^\/api\/junjie\/(daily-reports|assistant|audit)\//.test(path) && [403, 404, 422, 503].includes(status)) {
    const reason = String(payload?.message || '')
    const safe = reason && !/[<>{}]|token|secret|stack|sql|密钥|令牌|口令|密码|凭证|api[_ -]?key/i.test(reason) ? mask(reason).slice(0, 160) : ''
    // A quiet recording is an input problem, not a permission/audit failure.
    message = status === 422 ? (safe || message) : '操作未获放行。' + (safe || '请核对审批内容与审计服务状态。')
  }
  return Object.assign(new Error(message), { status, code: payload?.code, data: payload?.data, payload })
}

export async function api(path, {
  body, method = body !== undefined ? 'POST' : 'GET', signal = sessionSignal(), token = sessionToken()
} = {}) {
  const url = new URL(path, location.origin)
  if (!['GET', 'POST', 'PUT', 'PATCH', 'DELETE'].includes(method) ||
      (method === 'GET' && body !== undefined) || url.username || url.password ||
      url.origin !== location.origin || !/^\/api\/(junqin|wenhao|zenan|junjie|qimei)\//.test(url.pathname)) {
    throw new Error('接口地址无效。')
  }
  // Full-demo requests are served by the local fixture module only. They never
  // receive a session header or fall back to a real backend when data is missing.
  if (isFullDemo()) {
    signal?.throwIfAborted()
    const data = await demoApi(url.pathname + url.search, { body, method })
    signal?.throwIfAborted()
    return data
  }
  const headers = { Accept: 'application/json' }
  if (token) headers['X-Session-Token'] = token
  const isForm = typeof FormData !== 'undefined' && body instanceof FormData
  const isBinary = body instanceof ArrayBuffer || ArrayBuffer.isView(body)
  if (body !== undefined && !isForm && !isBinary) headers['Content-Type'] = 'application/json'
  if (isBinary) headers['Content-Type'] = 'application/octet-stream'
  const longRunning = /\/(chat|ai-draft|ai-analyze)$/.test(path) || /\/ai\/(transcribe|stream)(\/|$)/.test(path) || path.includes('/ai-observations') || path.includes('ai-summary')
  let response, payload
  try {
    response = await fetch(url, {
      method, headers, body: body === undefined || isForm || isBinary ? body : JSON.stringify(body), cache: 'no-store', redirect: 'error',
      signal: AbortSignal.any([signal, AbortSignal.timeout(longRunning ? 120000 : 30000)])
    })
    payload = await response.json().catch(() => null)
  } catch {
    signal.throwIfAborted()
    throw failure(path, method, 0)
  }
  signal.throwIfAborted()
  if (!response.ok || payload?.code !== 0) throw failure(path, method, response.status, payload)
  return payload.data
}

export async function blobApi(path, {
  body, method = body !== undefined ? 'POST' : 'GET', signal = sessionSignal(), token = sessionToken()
} = {}) {
  const url = new URL(path, location.origin)
  if (!['GET', 'POST'].includes(method) || url.origin !== location.origin || !/^\/api\/zenan\//.test(url.pathname)) {
    throw new Error('接口地址无效。')
  }
  if (isFullDemo()) throw new Error('演示模式不提供真实文件下载。')
  const headers = { Accept: 'application/json' }
  if (token) headers['X-Session-Token'] = token
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  let response
  try {
    response = await fetch(url, {
      method, headers, body: body === undefined ? undefined : JSON.stringify(body), cache: 'no-store', redirect: 'error',
      signal: AbortSignal.any([signal, AbortSignal.timeout(30000)])
    })
  } catch {
    signal.throwIfAborted()
    throw failure(path, method, 0)
  }
  signal.throwIfAborted()
  if (!response.ok) {
    const payload = await response.json().catch(() => null)
    throw failure(path, method, response.status, payload)
  }
  const blob = await response.blob()
  const match = /filename\*?=(?:UTF-8''|"?)([^";\r\n]+)/i.exec(response.headers.get('Content-Disposition') || '')
  return { blob, filename: match ? decodeURIComponent(match[1]) : '' }
}
