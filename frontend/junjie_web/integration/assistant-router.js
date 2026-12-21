// 企业助手的确定性客户端路由；只决定调用哪个已鉴权后端，不是权限边界。
import { isOnboardingIntent } from './onboarding-guide.js?v=20261221-policy-route'

const FOLLOW_UP = /^(请)?(确认|确定|确认执行|确定提交|同意|好的|可以|是|取消|不用了|算了|修改|更改|调整)(一下|操作|提交|执行|吧|的)?$/
const ORG_INTENT = /(组织|部门|团队|负责人|主管|领导|上级|下属|汇报|成员|同事|在哪个部门|属于哪个部门|联系方式|员工岗位|人员名单|谁负责|负责哪些|管哪些|管理哪些|哪些人|有哪些人|有什么职责|部门职责|组织架构|公司结构)/

export function routeAssistantIntent(query, { pending } = {}) {
  const text = String(query ?? '').trim().replace(/\s+/g, ' ')
  if (pending) {
    if (FOLLOW_UP.test(text)) return { target: 'general', reason: 'pending-follow-up' }
    return { target: 'blocked', reason: 'pending-action-first' }
  }
  if (isOnboardingIntent(text)) return { target: 'onboarding', reason: 'onboarding-intent' }
  if (ORG_INTENT.test(text)) return { target: 'org', reason: 'organization-intent' }
  return { target: 'general', reason: 'default-general' }
}
