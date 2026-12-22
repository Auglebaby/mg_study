import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'

const read = relative => readFileSync(new URL(relative, import.meta.url), 'utf8')

describe('企业助手自然对话前端契约', () => {
  it('寒暄入口、来源标签和清空后的旧会话隔离保持一致', () => {
    const modules = read('../../junqin_web/workbench/modules.js')
    expect(modules).toContain("'你好，今天有点累'")
    expect(modules).toContain("dify_assistant: ['企业对话助手 · AI 自然回复'")
    expect(modules).toContain("local_fallback: ['AI 暂不可用 · 本地说明'")
    expect(modules).toContain("'/api/junqin/dify/chat/reset'")
    expect(modules).toContain('chat.conversation = result.conversation_id || null')
    expect(modules).toContain("notice.textContent = resetFailed ? '已清空本页显示；未能确认服务端清理，接下来会使用新会话。' : '已清空本页会话和服务端短期上下文。'")
  })

  it('浏览器入口和俊杰工作台加载同一版自然对话脚本', () => {
    const version = '20261222-audit-ledger-v6'
    const html = read('../../junqin_web/workbench/index.html')
    const app = read('../../junqin_web/workbench/app.js')
    expect(html).toContain(`./app.js?v=${version}`)
    expect(app).toContain(`./modules.js?v=${version}`)
  })
})
