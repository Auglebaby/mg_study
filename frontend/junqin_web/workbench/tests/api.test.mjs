import test from 'node:test'
import assert from 'node:assert/strict'
import { api } from '../api.js'

test('workbench exposes short safe write business reasons', async t => {
  globalThis.location = { origin: 'https://example.test' }
  let status = 403
  let message = '「请假 #12：请核对病假材料」'
  t.mock.method(globalThis, 'fetch', async () =>
    Response.json({ code: 4001, message }, { status }))

  await assert.rejects(api('/api/junqin/leave/requests/12/approve', { body: {} }),
    error => error.status === 403 && error.message === message)

  message = '请求失败 https://private.invalid'
  status = 503
  await assert.rejects(api('/api/junqin/leave/requests/12/approve', { body: {} }),
    error => error.status === 503 && !error.message.includes('private.invalid'))
})
