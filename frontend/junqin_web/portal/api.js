export async function api(path, { body, token, signal } = {}) {
  const url = new URL(path, location.origin)
  if (!['http:', 'https:'].includes(url.protocol) || url.origin !== location.origin ||
      !(/^\/api\/(junqin|lvqing)\//.test(url.pathname) ||
        (!body && ['/api/qimei/academic/deadlines', '/api/qimei/progress'].includes(url.pathname)))) {
    throw new Error('接口地址无效')
  }

  const headers = { Accept: 'application/json' }
  if (token) headers['X-Session-Token'] = token
  if (body) headers['Content-Type'] = 'application/json'
  const response = await fetch(url, {
    method: body ? 'POST' : 'GET', headers, signal, redirect: 'error',
    cache: 'no-store', body: JSON.stringify(body)
  })
  const payload = await response.json().catch(() => null)
  signal?.throwIfAborted()
  if (!response.ok || payload?.code !== 0) {
    const reason = body && url.pathname.startsWith('/api/junqin/leave/') &&
      [403, 503].includes(response.status) && typeof payload?.message === 'string'
      ? payload.message : ''
    throw Object.assign(new Error('请求未完成'), { status: response.status, code: payload?.code, reason })
  }
  return payload.data
}
