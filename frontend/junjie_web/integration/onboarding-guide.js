// 企业助手里的「新人入职指引」：只托管在俊杰后端的问答结果，不在浏览器直连 Dify。
export const ONBOARDING_CHAT_PATH = '/api/junjie/assistant/onboarding/chat'
export const GUIDE_STYLE_VERSION = 'jj-m3-07.v1'

export const GUIDE_PROMPTS = [
  '新人第一天报到需要准备什么材料？',
  '新员工第一周要做什么？',
  '试用期如何转正？'
]

// 只在自由输入出现明确的新人／入职语境时路由，避免抢占请假、报销、工单等通用业务问法。
export function isOnboardingIntent(value) {
  if (typeof value !== 'string') return false
  const text = value.trim().replace(/\s+/g, ' ')
  if (!text) return false
  return /新人入职|入职指引|新员工(入职|报到|手册|培训)|新人报到|新人第一周|新员工第一周|入职(流程|手续|材料|准备|培训|体检)|公司新人指南|报到.{0,8}(准备|材料|流程)|试用期.{0,8}(转正|考核|流程)|转正.{0,8}(流程|材料|申请)/.test(text)
}

// 不信任上游形状：只接收四类展示字段，失败时抛出，不生成一个看似正常的回答。
export function validateOnboardingResult(result) {
  if (!result || typeof result !== 'object' || Array.isArray(result)) throw new Error('未收到有效的入职指引回答。')
  if (typeof result.answer !== 'string' || !result.answer.trim()) throw new Error('入职指引未返回有效正文。')
  if (!Array.isArray(result.citations) || result.citations.some(item => typeof item !== 'string' || !item.trim())) {
    throw new Error('入职指引未返回有效的引用来源。')
  }
  if (typeof result.need_human_handoff !== 'boolean') throw new Error('入职指引未返回有效的转人工建议状态。')
  if (typeof result.handoff_summary !== 'string') throw new Error('入职指引未返回有效的转人工摘要。')
  return {
    answer: result.answer,
    citations: [...new Set(result.citations.map(item => item.trim()))],
    need_human_handoff: result.need_human_handoff,
    handoff_summary: result.handoff_summary
  }
}

export function guideFailureMessage(error) {
  if (error?.status === 403) return '当前账号无权使用新人入职指引服务。'
  if (error?.status === 503) return '新人入职指引服务尚未配置或暂不可用，请联系管理员。'
  if (error?.status === 502) return '入职指引回答未通过服务端校验或上游暂不可用，本次没有展示回答，请稍后重试或联系人工。'
  if (error?.status === 422) return '请缩短问题后重试（最多 1000 字）。'
  if (typeof error?.message === 'string' && error.message) return error.message
  return '暂未取得新人入职指引回答，请稍后重试或联系人工。'
}

export function ensureGuideStyle(documentRef = globalThis.document) {
  if (!documentRef?.head) return
  if (documentRef.querySelector('link[data-jj-onboarding-style]')) return
  const link = documentRef.createElement('link')
  link.rel = 'stylesheet'
  link.href = `/api/junjie/ui/integration/onboarding-guide.css?v=${encodeURIComponent(GUIDE_STYLE_VERSION)}`
  link.dataset.jjOnboardingStyle = GUIDE_STYLE_VERSION
  documentRef.head.append(link)
}
