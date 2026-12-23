// Presentation-only fixtures for the workbench. Nothing in this module touches a business API or database.
export const DEMO_KEY = 'junjie.workbench.fullDemo'
export const DEMO_TOKEN = 'local-presentation-only'

export function isFullDemo() {
  try { return localStorage.getItem(DEMO_KEY) === '1' } catch { return false }
}
export function enterFullDemo() {
  localStorage.setItem(DEMO_KEY, '1')
  sessionStorage.setItem('junjie.report.demoMode', '1')
  sessionStorage.setItem('junjie.org.demoMode', '1')
}
export function exitFullDemo() {
  localStorage.removeItem(DEMO_KEY)
  sessionStorage.removeItem('junjie.report.demoMode')
  sessionStorage.removeItem('junjie.org.demoMode')
}

export const DEMO_PROFILE = Object.freeze({
  user_id: 9001, real_name: '演示管理员', role_code: 'admin', user_type: 'staff', department: '演示管理中心',
  phone: '13800009001', visible_modules: ['enterprise', 'integration', 'assistant', 'manage', 'M1', 'M5'],
  visible_menus: ['assistant', 'integration'],
  capabilities: ['assistant.chat', 'integration.manage', 'leave.view', 'leave.approve', 'feedback.view', 'feedback.follow', 'feedback.escalated_follow', 'score.view', 'score.create', 'score.edit']
})

const clone = value => JSON.parse(JSON.stringify(value))
const localDate = (offset = 0) => {
  const parts = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit' }).formatToParts(new Date())
  const map = Object.fromEntries(parts.map(p => [p.type, p.value]))
  // Shift the calendar date in UTC, not 00:00 Shanghai time (which is still the previous UTC day).
  return new Date(Date.UTC(Number(map.year), Number(map.month) - 1, Number(map.day) + offset)).toISOString().slice(0, 10)
}
const now = () => new Date().toISOString()

let serial = 5200
const nextId = () => ++serial
let chatTurn = 0
const state = {
  todos: [
    { id: 6101, todo_type: 'leave_approval', title: '审批：【演示】陈同学 · 病假申请（12月24日）', due_time: `${localDate(0)}T10:00:00+08:00`, priority: 'high', status: 'pending', overdue: false, target_url: '/workbench/#manage/leave' },
    { id: 6102, todo_type: 'complaint_follow', title: '跟进：【演示】宿舍网络报修回访', due_time: `${localDate(-1)}T18:00:00+08:00`, priority: 'urgent', status: 'pending', overdue: true, target_url: '/workbench/#manage/feedback' },
    { id: 6103, todo_type: 'report_remind', title: '填写今天的员工日报（演示提醒）', due_time: `${localDate(0)}T18:00:00+08:00`, priority: 'medium', status: 'pending', overdue: false, target_url: '/workbench/#daily' },
    { id: 6104, todo_type: 'reception', title: '接待：【演示】新加坡项目家长到访', due_time: `${localDate(1)}T14:30:00+08:00`, priority: 'normal', status: 'in_progress', overdue: false, target_url: '/workbench/#assistant' }
  ],
  messages: [
    { id: 6201, title: '【演示】本周教研会议邀请', content: '本周五 14:30 在三楼会议室召开申请材料复盘会，请提前准备案例。', sent: `${localDate(-1)}T09:15:00+08:00`, read_time: null, target_url: '/workbench/#daily' },
    { id: 6202, title: '【演示】学生服务周报已更新', content: '11月服务周报已进入智能报告与看板，可在工作台查看模拟数据。', sent: `${localDate(-2)}T16:20:00+08:00`, read_time: null, target_url: '/workbench/#reports' },
    { id: 6203, title: '【演示】请假申请待审批', content: '陈同学因身体不适提交了 12 月 24 日的请假申请。', sent: `${localDate(-1)}T15:05:00+08:00`, read_time: `${localDate(-1)}T15:20:00+08:00`, target_url: '/workbench/#manage/leave' }
  ],
  connectors: [
    { connector_code: 'crm', connector_name: '客户管理（演示通道）', mode: 'mock', enabled: 1, last_health_status: 'healthy', last_health_check_at: now(), pending_count: 3, failed_count: 0, sim_behavior: 'success' },
    { connector_code: 'academic', connector_name: '教务系统（演示通道）', mode: 'mock', enabled: 1, last_health_status: 'healthy', last_health_check_at: now(), pending_count: 1, failed_count: 0, sim_behavior: 'success' },
    { connector_code: 'oa', connector_name: '办公审批（演示通道）', mode: 'mock', enabled: 1, last_health_status: 'degraded', last_health_check_at: now(), pending_count: 2, failed_count: 1, sim_behavior: 'timeout' },
    { connector_code: 'wechat_mp', connector_name: '微信公众号（演示通道）', mode: 'mock', enabled: 1, last_health_status: 'healthy', last_health_check_at: now(), pending_count: 0, failed_count: 0, sim_behavior: 'success' },
    { connector_code: 'sms_email', connector_name: '短信与邮件（演示通道）', mode: 'mock', enabled: 1, last_health_status: 'healthy', last_health_check_at: now(), pending_count: 0, failed_count: 0, sim_behavior: 'success' }
  ],
  logs: [
    { id: 8101, connector_code: 'crm', status: 'succeeded', retry_count: 0, reconcile_status: 'matched', update_time: now() },
    { id: 8102, connector_code: 'academic', status: 'succeeded', retry_count: 1, reconcile_status: 'matched', update_time: now() },
    { id: 8103, connector_code: 'oa', status: 'failed', retry_count: 2, reconcile_status: 'mismatch', update_time: now() },
    { id: 8104, connector_code: 'wechat_mp', status: 'succeeded', retry_count: 0, reconcile_status: 'matched', update_time: now() }
  ],
  leaves: [
    { id: 5011, student_name: '陈知夏（演示）', leave_type: 'sick', reason: '感冒发烧，需休息一天并复诊', start_time: `${localDate(1)}T08:00:00+08:00`, end_time: `${localDate(1)}T20:00:00+08:00`, status: 'pending', version: 1 },
    { id: 5010, student_name: '林一诺（演示）', leave_type: 'personal', reason: '家人来访，下午办理事务', start_time: `${localDate(2)}T13:30:00+08:00`, end_time: `${localDate(2)}T18:00:00+08:00`, status: 'pending', version: 1 },
    { id: 5008, student_name: '周予安（演示）', leave_type: 'emergency', reason: '家中临时紧急事项，已由家长确认', start_time: `${localDate(-1)}T09:00:00+08:00`, end_time: `${localDate(-1)}T16:00:00+08:00`, status: 'approved', approval_comment: '已与学生和家长核实，同意请假。', version: 2 }
  ],
  tickets: [
    { id: 5306, student_name: '陈知夏（演示）', title: '宿舍网络无法连接', content: '晚上回到宿舍后 Wi-Fi 一直显示已连接但无法打开网页。', status: 'pending', due_time: `${localDate(0)}T18:00:00+08:00`, escalated_level: 0, version: 1 },
    { id: 5305, student_name: '周予安（演示）', title: '课程时间调整咨询', content: '希望了解下周雅思写作课的调课安排。', status: 'processing', due_time: `${localDate(1)}T12:00:00+08:00`, escalated_level: 2, solution: '正在与教务确认调整后的班级和时间。', version: 2 },
    { id: 5302, student_name: '林一诺（演示）', title: '申请材料清单疑问', content: '成绩单翻译件是否需要学校盖章？', status: 'resolved', due_time: `${localDate(-2)}T17:00:00+08:00`, escalated_level: 0, solution: '已发送材料清单并说明盖章要求。', version: 3 }
  ],
  scores: [
    { id: 5411, student_name: '陈知夏（演示）', course_name: '雅思写作', semester: '2026 秋季（演示）', score: 86, remark: '模考二 · 任务回应进步明显', version: 2, student_id: 7011 },
    { id: 5410, student_name: '林一诺（演示）', course_name: '学术英语听力', semester: '2026 秋季（演示）', score: 91, remark: '模考三 · 细节信息抓取优秀', version: 1, student_id: 7012 },
    { id: 5408, student_name: '周予安（演示）', course_name: '留学申请文书', semester: '2026 秋季（演示）', score: 84, remark: '个人陈述第二稿', version: 1, student_id: 7013 }
  ],
  handoffs: [
    { id: 4201, status: 'pending', department: '人力行政部（演示）', assignee_position: '行政专员', requester_display_name: '演示管理员', assignee_display_name: '待领取', handoff_summary: '咨询新员工年假额度及首次申请流程', notification_status: 'sent', notification_attempts: 1, notification_log_id: 'DEMO-NOTIFY-4201', notification_error: null, version: 1, can_handle: true, can_retry_notification: false },
    { id: 4200, status: 'resolved', department: '人力行政部（演示）', assignee_position: '薪酬福利专员', requester_display_name: '演示管理员', assignee_display_name: '苏晚晴（演示）', handoff_summary: '咨询试用期考核材料由谁提交', notification_status: 'sent', notification_attempts: 1, notification_log_id: 'DEMO-NOTIFY-4200', notification_error: null, version: 2, resolution_note: '已说明由直属负责人在考核系统发起。', can_handle: true, can_retry_notification: false }
  ],
  qimei: new Map(),
  qimeiRoots: new Map(),
  reports: new Map(),
  observations: [],
  audits: [
    { id: 6109, module_name: 'M3-05', action_type: 'llm_audit', target_table: 'daily_management_ai_observation', target_id: 3302, original_audit_status: 'pending', effective_status: 'pending', primary_model: 'deepseek-v4-flash（演示声明）', audit_model: 'qwen3.7-flash（演示声明）', audit_reason: '【演示】等待独立审计员返回结论；待审记录不能由人工一键放行。', operator_id: 9001, create_time: `${localDate(0)}T09:18:00+08:00`, payload_snapshot: { demo: true, report_date: localDate(0), scope: '全公司（演示）', redacted: true }, reviews: [] },
    { id: 6108, module_name: 'M3-05', action_type: 'llm_audit', target_table: 'daily_management_ai_observation', target_id: 3301, original_audit_status: 'rejected', effective_status: 'rejected', primary_model: 'deepseek-v4-flash（演示声明）', audit_model: 'qwen3.7-flash（演示声明）', audit_reason: '【演示】摘要引用的一处进展缺少日报原文依据，独立审计未批准写入；原日报未改动。', operator_id: 9001, create_time: `${localDate(-1)}T19:32:00+08:00`, payload_snapshot: { demo: true, report_date: localDate(-1), scope: '留学规划中心（演示）', redacted: true }, reviews: [] },
    { id: 6107, module_name: 'M3-04', action_type: 'llm_audit', target_table: 'daily_report', target_id: 5204, original_audit_status: 'approved', effective_status: 'approved', primary_model: 'deepseek-v4-flash（演示声明）', audit_model: 'qwen3.7-flash（演示声明）', audit_reason: '【演示】结构与原文一致，仅整理本人填写的内容，独立审计明确通过。', operator_id: 9001, create_time: `${localDate(-2)}T17:48:00+08:00`, payload_snapshot: { demo: true, report_date: localDate(-2), structured: true, redacted: true }, reviews: [] },
    { id: 6106, module_name: 'M3-05', action_type: 'llm_audit', target_table: 'daily_management_ai_observation', target_id: 3301, original_audit_status: 'approved', effective_status: 'approved', primary_model: 'deepseek-v4-flash（演示声明）', audit_model: 'qwen3.7-flash（演示声明）', audit_reason: '【演示】管理观察仅归纳已提交原文，数字范围一致，独立审计明确通过。', operator_id: 9001, create_time: `${localDate(-3)}T19:35:00+08:00`, payload_snapshot: { demo: true, report_date: localDate(-3), scope: '学生服务中心（演示）', redacted: true }, reviews: [] },
    { id: 6105, module_name: 'M2-03', action_type: 'db_write', target_table: 'report_generation', target_id: 7004, original_audit_status: 'rejected', effective_status: 'rejected', primary_model: 'deepseek-v4-flash（演示声明）', audit_model: 'qwen3.7-flash（演示声明）', audit_reason: '【演示】报告中的一项数字缺少可追溯依据，写入前被拦截。', operator_id: 9001, create_time: `${localDate(-4)}T15:10:00+08:00`, payload_snapshot: { demo: true, report_title: '客户经营分析（演示）' }, reviews: [] }
  ]
}

function getQimeiItems(endpoint) {
  const canonical = { 'workspace/applications': 'applications', 'psych/alerts': 'alerts', 'workspace/guardians': 'admin/guardians' }[endpoint] || endpoint
  // GET 和变更接口可能使用不同的路径别名；同一个内存集合只能有一份。
  if (state.qimei.has(canonical)) return state.qimei.get(canonical)
  const catalogs = {
    applications: [
      { id: 9101, student_id: 801, student_name: '陈知夏（演示）', target_school: '新加坡国立大学', target_major: '商业分析', country: '新加坡', degree: '硕士', intake: '2027 Fall', stage: '文书打磨', progress_detail: '个人陈述第二稿已完成，推荐信已确认 1 封', next_action: '本周五前确认第二推荐人', deadline: localDate(5) },
      { id: 9102, student_id: 801, student_name: '陈知夏（演示）', target_school: '南洋理工大学', target_major: '市场营销', country: '新加坡', degree: '硕士', intake: '2027 Fall', stage: '选校确认', progress_detail: '已核对课程设置与录取要求', next_action: '与学生确认最终选校清单', deadline: localDate(8) },
      { id: 9103, student_id: 802, student_name: '林一诺（演示）', target_school: '悉尼大学', target_major: '教育学', country: '澳大利亚', degree: '硕士', intake: '2027 Spring', stage: '申请准备', progress_detail: '成绩单已整理，等待语言成绩补充', next_action: '提交雅思成绩单扫描件', deadline: localDate(3) }
    ],
    tasks: [
      { id: 9201, title: '确认新加坡国立大学推荐信提交人', task_type: '跟进', owner_name: '演示管理员', due_at: `${localDate(1)}T17:00:00+08:00`, status: 'todo', priority: 'high', description: '与学生确认推荐人及提交方式。' },
      { id: 9202, title: '复核陈知夏个人陈述第二稿', task_type: '文书审核', owner_name: '演示管理员', due_at: `${localDate(2)}T12:00:00+08:00`, status: 'in_progress', priority: 'medium', description: '核对项目经历与申请动机的逻辑衔接。' },
      { id: 9203, title: '发送行前材料清单', task_type: '学生服务', owner_name: '演示管理员', due_at: `${localDate(4)}T18:00:00+08:00`, status: 'todo', priority: 'normal', description: '包含体检、签证与住宿清单。' }
    ],
    'upsell/students': [
      { id: 9301, student_id: 801, student_name: '陈知夏（演示）', school: '新加坡国立大学', program: '商业分析', stage: '申请冲刺', next_action: '补充实习证明', deadline: localDate(3), risk: '推荐信尚未全部确认' },
      { id: 9302, student_id: 802, student_name: '林一诺（演示）', school: '悉尼大学', program: '教育学', stage: '语言备考', next_action: '完成雅思全真模考', deadline: localDate(6), risk: '写作单项需进一步提升' },
      { id: 9303, student_id: 803, student_name: '周予安（演示）', school: '香港中文大学', program: '信息管理', stage: '面试准备', next_action: '预约模拟面试', deadline: localDate(7), risk: null }
    ],
    'upsell/leads': [
      { id: 9351, student_id: 801, student_name: '陈知夏（演示）', status: 'interested', status_label: '有意向', reason: '对硕士申请全程规划感兴趣', stage: '需求确认', next_action: '安排一对一方案沟通' },
      { id: 9352, student_id: 802, student_name: '林一诺（演示）', status: 'contacted', status_label: '已联系', reason: '希望同时比较英国和澳洲方案', stage: '初步沟通', next_action: '发送选校对比表' }
    ],
    outreach: [
      { id: 9311, title: '【演示】11月老客户转介绍回访', channel: '企业微信', owner_name: '演示管理员', sent_count: 28, replied_count: 9, converted_count: 3, status: 'completed', updated_at: now() },
      { id: 9312, title: '【演示】2027 春季申请季意向调研', channel: '短信', owner_name: '演示管理员', sent_count: 46, replied_count: 14, converted_count: 4, status: 'in_progress', updated_at: now() }
    ],
    alerts: [
      { id: 9401, student_id: 801, student_name: '陈知夏（演示）', alert_type: 'material_overdue', trigger_reason: '实习证明距截止仅 3 天尚未上传', severity: 'high', status: 'open', created_at: now() },
      { id: 9402, student_id: 802, student_name: '林一诺（演示）', alert_type: 'language_deadline', trigger_reason: '雅思成绩距申请截止还有 14 天', severity: 'medium', status: 'handling', created_at: now() }
    ],
    'silence/list': [
      { student_id: 801, student_name: '陈知夏（演示）', student_no: 'DEMO2026001', stage: '申请准备', last_contact_date: localDate(-7), silent_days: 7, recommend_action: '确认实习证明补交时间', owner_name: '演示管理员' },
      { student_id: 802, student_name: '林一诺（演示）', student_no: 'DEMO2026002', stage: '语言备考', last_contact_date: localDate(-6), silent_days: 6, recommend_action: '回访语言学习进度', owner_name: '演示管理员' },
      { student_id: 803, student_name: '周予安（演示）', student_no: 'DEMO2026003', stage: '面试准备', last_contact_date: localDate(-4), silent_days: 4, recommend_action: '确认模拟面试时间', owner_name: '演示管理员' }
    ],
    'auth/staff': [
      { id: 9601, user_id: 9601, real_name: '苏晚晴（演示）', role_name: '质控专员', department_name: '质量控制组（演示）', status: 'active', phone: '138****0102' },
      { id: 9602, user_id: 9602, real_name: '周芷宁（演示）', role_name: '规划中心经理', department_name: '留学规划中心（演示）', status: 'active', phone: '138****0104' }
    ],
    'admin/guardians': [
      { id: 9701, student_id: 801, student_name: '陈知夏（演示）', guardian_name: '陈先生（演示）', relation: '父亲', phone: '139****8801', authorized_at: localDate(-30), visible_scopes: '申请进度、服务记录、费用账单', status: 'active' },
      { id: 9702, student_id: 802, student_name: '林一诺（演示）', guardian_name: '王女士（演示）', relation: '母亲', phone: '139****8802', authorized_at: localDate(-14), visible_scopes: '申请进度、行前通知', status: 'active' }
    ],
    'fees/services': [
      { id: 9801, service_name: '硕士申请全程规划（演示）', unit_price: 26800, description: '选校、文书指导与递交跟进', status: 'active' },
      { id: 9802, service_name: '雅思一对一冲刺（演示）', unit_price: 6800, description: '8 课时写作与口语专项', status: 'active' },
      { id: 9803, service_name: '行前指导服务（演示）', unit_price: 1980, description: '签证材料辅导与行前培训', status: 'active' }
    ],
    'fees/contracts': [
      { id: 9811, student_id: 801, contract_no: 'DEMO-HT-2026-001', student_name: '陈知夏（演示）', service_name: '硕士申请全程规划（演示）', total_amount: 26800, paid_amount: 20000, payment_status: 'partial', status: 'draft', signed_at: localDate(-35), revision: 1 },
      { id: 9812, student_id: 802, contract_no: 'DEMO-HT-2026-002', student_name: '林一诺（演示）', service_name: '雅思一对一冲刺（演示）', total_amount: 6800, paid_amount: 6800, payment_status: 'paid', status: 'pending_student', signed_at: localDate(-21), revision: 1 },
      { id: 9813, student_id: 803, contract_no: 'DEMO-HT-2026-003', student_name: '周予安（演示）', service_name: '硕士申请全程规划（演示）', total_amount: 26800, paid_amount: 10000, payment_status: 'partial', status: 'confirmed', signed_at: localDate(-17), revision: 1 }
    ],
    charges: [
      { id: 9821, student_name: '陈知夏（演示）', item_name: '申请服务首期款（演示）', amount: 20000, charge_type: '收款', status: 'confirmed', occurred_at: localDate(-34), note: '演示流水' },
      { id: 9822, student_name: '陈知夏（演示）', item_name: '申请服务尾款（演示）', amount: 6800, charge_type: '收款', status: 'pending', occurred_at: localDate(-1), note: '待确认' },
      { id: 9823, student_name: '林一诺（演示）', item_name: '雅思课程全款（演示）', amount: 6800, charge_type: '收款', status: 'confirmed', occurred_at: localDate(-20), note: '演示流水' }
    ],
    'psych/students': [
      { id: 9851, student_id: 803, student_name: '周予安（演示）', school: '香港中文大学', status: 'active', followup_status: 'regular', last_feedback: '近期睡眠规律，准备面试略有紧张', updated_at: now() },
      { id: 9852, student_id: 802, student_name: '林一诺（演示）', school: '悉尼大学', status: 'active', followup_status: 'attention', last_feedback: '语言考试前压力较大，已安排老师沟通', updated_at: now() },
      { id: 9853, student_id: 801, student_name: '陈知夏（演示）', school: '新加坡国立大学', status: 'active', followup_status: 'regular', last_feedback: '整体状态稳定', updated_at: now() }
    ]
  }
  // These richer fixtures follow the fields the留学档案 views actually display and edit.
  Object.assign(catalogs, {
    'upsell/students': [
      { id: 801, student_id: 801, name: '陈知夏（演示）', student_name: '陈知夏（演示）', school: '新加坡国立大学（目标）', program: '商业分析', stage: '申请准备', next_action: '补充实习证明', deadline: localDate(3), risk: '推荐信尚未全部确认' },
      { id: 802, student_id: 802, name: '林一诺（演示）', student_name: '林一诺（演示）', school: '悉尼大学（目标）', program: '教育学', stage: '语言备考', next_action: '完成雅思全真模考', deadline: localDate(6), risk: '写作单项需进一步提升' },
      { id: 803, student_id: 803, name: '周予安（演示）', student_name: '周予安（演示）', school: '香港中文大学（目标）', program: '信息管理', stage: '面试准备', next_action: '预约模拟面试', deadline: localDate(7), risk: null }
    ],
    'workspace/materials': [
      { id: 9121, student_id: 801, title: '本科成绩单（演示）', material_type: 'transcript', status: 'verified', verify_status: 'verified', verify_note: '中英文版本与盖章均清晰可用', submit_deadline: localDate(2), file_url: 'https://example.invalid/demo/transcript' },
      { id: 9122, student_id: 802, title: '雅思成绩单（演示）', material_type: 'language_score', status: 'issue', verify_status: 'issue', verify_note: '待补交最新一次考试成绩，当前分数已过期', submit_deadline: localDate(4) },
      { id: 9123, student_id: 803, title: '实习证明（演示）', material_type: 'certificate', status: 'verified', verify_status: 'verified', verify_note: '已核对实习时间和岗位信息', submit_deadline: localDate(1) }
    ],
    'doc-ai/competitiveness': [
      { id: 9141, student_id: 801, status: 'draft', academic_base: '本科工商管理，GPA 3.8/4.0', practice: '两段数据分析实习，参与用户增长项目', major_fit: '课程背景与商业分析项目匹配', highlights: '量化经历与跨专业动机清晰', weaknesses: '建议补充一项可视化作品', suggestions: '在个人陈述中突出数据驱动的决策案例', improvement_plan: '完成一个公开数据集分析并整理成作品集', evidence: '成绩单、实习证明、项目复盘（演示）', generated_at: now() },
      { id: 9142, student_id: 802, status: 'confirmed', academic_base: '教育学本科，GPA 3.6/4.0', practice: '教育机构助教经历', major_fit: '与教育学硕士方向高度匹配', strengths: '教学实践经验丰富', weaknesses: '研究经历较少', suggestions: '补充课程论文摘要', confirmed_by_student: true }
    ],
    'doc-ai/strategies': [
      { id: 9161, student_id: 801, status: 'draft', doc_type_label: '个人陈述', core_theme: '从数据分析实践走向商业决策', target_abilities: ['结构化表达', '自我反思', '职业规划'], content: '【演示策略】以一次用户增长分析项目为主线，说明申请动机、已有准备与学习目标。', avoid_duplication: '不重复简历中的课程罗列', basis: '成绩单、项目经历和沟通纪要' },
      { id: 9162, student_id: 801, status: 'confirmed', doc_type_label: '简历', core_theme: '量化经历与专业能力', target_abilities: ['成果量化', '技能归纳'], content: '【演示策略】突出数据分析工具、项目影响与团队协作。' }
    ],
    'doc-ai/documents': [
      { id: 9181, student_id: 801, title: '个人陈述 · 商业分析申请（演示）', doc_type: 'personal_statement', status: 'ai_draft', content: '【演示文书草稿】我对商业分析的兴趣源于一次真实的用户增长实践……', summary: '以数据分析项目为主线说明申请动机。', authenticity_confirmed: false, version_no: 1, created_at: now() },
      { id: 9182, student_id: 802, title: '个人简历 · 教育学申请（演示）', doc_type: 'resume', status: 'published', content: '【演示已发布文书】教育背景、教学实践与技能。', summary: '突出教学实践与研究兴趣。', authenticity_confirmed: true, version_no: 2, created_at: now() }
    ],
    'doc-ai/authenticity': [
      { id: 9191, student_id: 801, target_type: '个人陈述', consistency_status: 'issue', issues: ['项目持续时间与简历填写不一致'], source_evidence: '实习证明、项目复盘、简历', issue_detail: '请学生确认项目起止月份。', status: 'issue', confirmed_by_student: false },
      { id: 9192, student_id: 802, target_type: '个人简历', consistency_status: 'passed', issues: [], source_evidence: '成绩单、实习证明', status: 'passed', confirmed_by_student: true }
    ],
    'lifecycle/deliverables': [
      { id: 9211, student_id: 801, title: '个人陈述第二稿（演示）', stage: 'document_prep', status: 'pending', description: '按目标院校要求完成文书主体修改', acceptance_criteria: '学生确认内容真实，文书顾问复核语言', revision: 1 },
      { id: 9212, student_id: 802, title: '选校方案表（演示）', stage: 'application_prep', status: 'accepted', description: '覆盖冲刺、匹配、保底院校', acceptance_criteria: '学生和家长确认最终方案', revision: 2, delivered_at: now() }
    ],
    'lifecycle/offers': [
      { id: 9231, student_id: 801, school: '新加坡国立大学（演示）', program: '商业分析', result_type: 'offer', acceptance_deadline: localDate(12), status: 'pending', revision: 1, notes: '【演示录取】请核对接受截止日期。' },
      { id: 9232, student_id: 802, school: '悉尼大学（演示）', program: '教育学', result_type: 'conditional', acceptance_deadline: localDate(15), status: 'accepted', revision: 2, notes: '【演示】条件为补交语言成绩。' }
    ],
    'lifecycle/predeparture': [
      { id: 9251, student_id: 801, title: '预约学生体检（演示）', due_at: `${localDate(3)}T17:00:00+08:00`, status: 'pending', description: '携带护照与两寸照片到指定体检中心' },
      { id: 9252, student_id: 802, title: '准备签证资金证明（演示）', due_at: `${localDate(5)}T17:00:00+08:00`, status: 'in_progress', description: '按签证清单准备存款证明' }
    ],
    'workspace/team': [
      { id: 9271, student_id: 801, user_name: '周芷宁（演示）', team_role: '主顾问', department: '留学规划中心（演示）' },
      { id: 9272, student_id: 801, user_name: '沈知夏（演示）', team_role: '文书顾问', department: '申请与文书部（演示）' },
      { id: 9273, student_id: 801, user_name: '顾南乔（演示）', team_role: '申请顾问', department: '学生服务中心（演示）' }
    ],
    'workspace/communications': [
      { id: 9291, student_id: 801, title: '确认推荐人及提交方式', content: '学生确认其中一位推荐人可提交推荐信，第二位待明日确认。', channel: 'wechat', occurred_at: now(), ai_summary: '推荐人确认进度：1 位已确认，1 位待确认', create_time: now() },
      { id: 9292, student_id: 802, title: '雅思备考情况回访', content: '学生计划本周六参加全真模考，重点提升写作任务回应。', channel: 'phone', occurred_at: now(), ai_summary: '已记录备考计划与单项提升重点' }
    ],
    'workspace/email-auths': [
      { id: 9311, student_id: 801, email_account_masked: 'de*********@demo.example', authorization_status: 'authorized', authorization_scope: '申请院校邮件与录取通知', expires_at: localDate(90) }
    ],
    'workspace/email-digests': [
      { id: 9321, student_id: 801, subject: '【演示】Application portal account created', sender_masked: 'admissions***@demo.example', received_at: now(), summary: '学校已创建申请门户账号，需在七天内完成基本信息补充。', action_required: '联系学生确认门户登录' }
    ],
    'workspace/logs': [
      { id: 9331, student_id: 801, action: '创建任务', description: '【演示】分配任务：确认推荐信提交人', created_at: now() },
      { id: 9332, student_id: 801, action: '记录沟通', description: '【演示】新增家长沟通纪要', created_at: now() }
    ],
    'admin/handovers': [
      { id: 9341, student_id: 801, student_name: '陈知夏（演示）', source_type: 'risk_business', status: 'pending', handover_user_id: 9001, department: '留学规划中心（演示）', reason: '学生实习证明尚未收齐，需接手提醒', created_at: now() },
      { id: 9342, student_id: 802, student_name: '林一诺（演示）', source_type: 'psych_alert', status: 'accepted', handover_user_id: 9001, risk_label: '需持续关怀', reason: '考试前压力较大，已完成初步沟通并持续关注', created_at: now() }
    ],
    'admin/silence-recalls': [
      { id: 9360, event_id: 780, student_id: 801, student_name: '陈知夏（演示）', student_no: 'DEMO2026001', stage: 'manager', last_contact_date: localDate(-7), silent_days: 7, recommend_action: '确认实习证明补交时间', owner_name: '演示管理员' },
      { id: 9361, event_id: 781, student_id: 802, student_name: '林一诺（演示）', student_no: 'DEMO2026002', stage: 'manager', last_contact_date: localDate(-6), silent_days: 6, recommend_action: '回访语言学习进度', owner_name: '演示管理员' },
      { id: 9362, event_id: 782, student_id: 803, student_name: '周予安（演示）', student_no: 'DEMO2026003', stage: 'teacher', last_contact_date: localDate(-4), silent_days: 4, recommend_action: '确认模拟面试时间', owner_name: '演示管理员' }
    ],
    'risk/business-alerts': [
      { id: 9381, student_id: 801, student_name: '陈知夏（演示）', trigger_reason: '【演示】实习证明距申请截止不足 3 天', risk_label: '较高风险', status: 'open', created_at: now() },
      { id: 9382, student_id: 803, student_name: '周予安（演示）', trigger_reason: '【演示】两门课程模考成绩低于目标区间', risk_label: '需关注', status: 'following', created_at: now() }
    ],
    'progress/handovers': [
      { id: 9391, student_id: 801, from_user_id: 9001, from_user_name: '演示管理员', to_user_id: 9001, to_user_name: '演示管理员', status: 'pending', reason: '【演示】休假期间工作交接', plan_summary: '申请进度与家长沟通跟进', todos: ['回访林一诺的雅思备考', '确认推荐信提交人'], created_at: now() }
    ],
    'academic/deadlines': [
      { id: 9411, student_id: 801, title: '新加坡国立大学申请截止（演示）', deadline_type: 'application', deadline: `${localDate(5)}T23:59:00+08:00`, status: 'pending', description: '完成全部材料上传并核对推荐信状态', reminder_days: [7, 3, 1] },
      { id: 9412, student_id: 802, title: '雅思全真模考（演示）', deadline_type: 'exam', deadline: `${localDate(3)}T09:00:00+08:00`, status: 'pending', exam_name: '雅思', description: '重点检查写作任务回应与时间分配' }
    ],
    'academic/exam-applications': [
      { id: 9431, student_id: 801, exam_name: '雅思 Academic（演示）', exam_date: localDate(10), status: 'submitted', notes: '【演示】报名材料已核对，等待考位确认' },
      { id: 9432, student_id: 802, exam_name: 'PTE Academic（演示）', exam_date: localDate(14), status: 'processing', notes: '【演示】正在处理考位调整申请' }
    ],
    'academic/scores': [
      { id: 9441, student_id: 801, course_name: '雅思写作', score: 86, semester: '2026 秋季', exam_name: '模考二', status: 'published', updated_at: now() },
      { id: 9442, student_id: 802, course_name: '学术英语听力', score: 91, semester: '2026 秋季', exam_name: '模考三', status: 'published', updated_at: now() },
      { id: 9443, student_id: 803, course_name: '面试英语表达', score: 88, semester: '2026 秋季', exam_name: '阶段测评', status: 'published', updated_at: now() }
    ],
    'academic/custom-reminders': [
      { id: 9451, student_id: 801, title: '雅思模考成绩复盘（演示）', remind_at: `${localDate(2)}T16:00:00+08:00`, status: 'pending', repeat_rule: 'once', timezone: 'Asia/Shanghai' },
      { id: 9452, student_id: 802, title: '检查写作作业提交（演示）', remind_at: `${localDate(1)}T20:00:00+08:00`, status: 'pending', repeat_rule: 'once', timezone: 'Asia/Shanghai' }
    ],
    'fees/satisfaction': [
      { id: 9471, student_id: 801, survey_type: '申请规划服务', score: 5, comment: '【演示】规划老师沟通细致，方案清晰。', submitted_at: now() },
      { id: 9472, student_id: 802, survey_type: '语言培训服务', score: 4, comment: '【演示】课堂反馈及时，希望增加模考讲评。', submitted_at: now() }
    ],
    'admin/emotion-kb': [
      { id: 9511, code: 'DEMO-ANX-01', emotion_tag: '考前紧张', keywords: ['紧张', '焦虑', '考试', '压力'], suggested_response: '先肯定对方已经付出的努力，再邀请说一说最担心的具体环节；提供呼吸放松与模拟练习建议，不给出诊断。', status: 'active' },
      { id: 9512, code: 'DEMO-TIRED-02', emotion_tag: '疲倦', keywords: ['累', '疲惫', '没精神'], suggested_response: '先表达理解，建议补水、短暂休息和拆分任务；必要时提醒向负责人寻求支持。', status: 'active' }
    ],
    'admin/wellbeing-content': [
      { id: 9531, title: '今天也完成了一件小事', content_type: 'greeting', content: '【演示问候语】不必和别人比较进度，把注意力放回眼前的一小步。', status: 'published' },
      { id: 9532, title: '给自己五分钟', content_type: 'encouragement', content: '【演示鼓励语】暂时离开屏幕，喝口水，伸展肩膀，再继续。', status: 'published' }
    ],
    'admin/policies': [
      { id: 9551, country: '新加坡', title: '【演示】学生关怀支持指引', content: '本资料仅用于演示留学档案页面。遇到学生压力信号时，应先倾听并鼓励寻求专业支持；不用于自动诊断或绩效评价。', summary: '关怀沟通原则、转介流程与隐私保护（演示）', status: 'published' }
    ],
    'admin/videos': [
      { id: 9571, country: '通用', title: '【演示】三分钟呼吸放松', video_url: 'https://example.invalid/demo/video', description: '演示视频条目，仅用于展示，不加载真实媒体资源。', status: 'published' }
    ],
    'admin/knowledge-gaps': [
      { id: 9591, student_id: 801, question: '【演示】新加坡签证办理需要多长时间？', answer: '', status: 'pending', created_at: now() },
      { id: 9592, student_id: 802, question: '【演示】语言成绩最晚什么时候提交？', answer: '建议在申请截止前完成并送分，具体以院校通知为准（演示回答）。', status: 'answered', answered_at: now() }
    ],
    'life/countries': [
      { id: 9601, name: '新加坡', title: '新加坡留学生活概览（演示）', summary: '入境准备、住宿、交通与校园资源。', status: 'published' },
      { id: 9602, name: '澳大利亚', title: '澳大利亚留学生活概览（演示）', summary: '落地登记、住宿选择、公共交通与健康服务。', status: 'published' }
    ],
    'life/knowledge': [
      { id: 9611, country: '新加坡', title: '抵达新加坡后先完成的三件事（演示）', category: '落地准备', content: '先确认住宿与通讯，再按学校通知完成注册及体检。出行前核对护照、准证与学校文件，具体以官方要求为准。', tags: ['入境', '注册'], updated_at: now() },
      { id: 9612, country: '澳大利亚', title: '澳大利亚住宿与公共交通指南（演示）', category: '生活指南', content: '优先确认租约条款和到校交通，抵澳后及时办理本地账户与交通卡。', tags: ['住宿', '交通'], updated_at: now() }
    ],
    'lifecycle/resources': [
      { id: 9621, title: '学生境外安全手册（演示）', category: '安全指引', status: 'published', description: '夜间出行、财物保管与突发情况求助要点。', url: 'https://example.invalid/demo/safety' },
      { id: 9622, title: '行前文件核对清单（演示）', category: '行前准备', status: 'published', description: '护照、签证、录取通知、保险与紧急联系人检查表。', url: 'https://example.invalid/demo/checklist' }
    ],
    'life/policies': [
      { id: 9631, country: '新加坡', title: '【演示】学生境外关怀工作指引', category: '关怀制度', status: 'published', content: '倾听、记录并协助寻求合适的专业支持，不自动诊断或告知无关人员。' }
    ],
    'life/videos': [
      { id: 9641, country: '通用', title: '【演示】三分钟呼吸放松', category: '心理支持', status: 'published', description: '演示视频条目，仅展示目录，不加载真实媒体。', video_url: 'https://example.invalid/demo/video' },
      { id: 9642, country: '通用', title: '【演示】独自适应新环境', category: '生活适应', status: 'published', description: '从规律作息、建立支持圈开始熟悉新生活。', video_url: 'https://example.invalid/demo/video-2' }
    ]
  })
  // The guardian editor stores visible scopes as a list and the profile uses a separate detail envelope.
  catalogs['admin/guardians'] = (catalogs['admin/guardians'] || []).map((g, i) => ({ ...g, state: 'authorized', visible_scopes: i === 0 ? ['progress', 'documents', 'offers', 'fees'] : ['progress', 'predeparture'], can_confirm_documents: i === 0 }))
  catalogs['fees/services'] = (catalogs['fees/services'] || []).map((s, i) => ({ ...s, service_code: `DEMO-SVC-0${i + 1}`, name: s.service_name }))
  catalogs['fees/contracts'] = (catalogs['fees/contracts'] || []).map(c => ({ ...c, contains: '选校方案、文书指导与申请递交跟进（演示）', refund_terms: '按服务阶段及已履约比例结算（演示条款）' }))
  catalogs['upsell/leads'] = (catalogs['upsell/leads'] || []).map((r, i) => i === 0 ? { ...r, status: 'pending_push' } : r)
  const items = clone(catalogs[canonical] || [
    { id: 9901, title: '【演示】服务记录 01', name: '陈知夏（演示）', student_name: '陈知夏（演示）', status: 'active', status_label: '正常', description: '用于展示页面结构、筛选和交互的模拟记录。', content: '本页为全量演示数据，不代表真实学生或经营情况。', occurred_at: now(), update_time: now(), created_at: now() },
    { id: 9902, title: '【演示】服务记录 02', name: '林一诺（演示）', student_name: '林一诺（演示）', status: 'pending', status_label: '待处理', description: '可体验筛选、查看详情与提交模拟操作。', content: '操作仅保存在本页内存，不写入真实业务系统。', occurred_at: now(), update_time: now(), created_at: now() },
    { id: 9903, title: '【演示】服务记录 03', name: '周予安（演示）', student_name: '周予安（演示）', status: 'completed', status_label: '已完成', description: '刷新页面后恢复初始演示数据。', content: '所有名称均为演示名称。', occurred_at: now(), update_time: now(), created_at: now() }
  ])
  state.qimei.set(canonical, items)
  return items
}

function qimeiRoot(endpoint, studentId = 0) {
  if (endpoint === 'academic/scores') return {
    data_mode: 'demo', demo: true, notice: '演示成绩：由浏览器本地生成，不读取真实教务记录。',
    scores: getQimeiItems(endpoint).filter(x => !studentId || Number(x.student_id) === studentId)
  }
  if (endpoint === 'life/emergency') return {
    data_mode: 'demo', demo: true,
    resource: { id: 9651, name: '境外留学紧急联系（演示）', country: '新加坡', title: '境外留学紧急联系（演示）', description: '先确保人身安全，再联系学校、当地紧急服务或家人。' },
    emergency_numbers: [{ name: '当地报警求助（演示）', number: '999' }, { name: '急救与消防（演示）', number: '995' }, { name: '学校国际学生事务处（演示）', number: '1800-DEMO-000' }],
    disclaimer: '以上号码仅供界面演示，并非实时应急信息。真实出行请以学校及当地政府最新公布为准。', items: []
  }
  if (endpoint === 'psych/me/overview') return {
    data_mode: 'demo', demo: true, profile: { last_interaction_time: now() },
    suggestions: ['【演示】先深呼吸放松一下；把今天的任务拆成一小步，完成后给自己一点肯定。'],
    resources: [{ title: '三分钟呼吸放松（演示）', description: '跟随缓慢的呼吸节奏，短暂离开压力场景。' }],
    recent_records: [{ record_date: localDate(-1), self_report: '【演示自述】备考有点紧张，和老师聊过后轻松了一些。' }],
    notice: '演示关怀内容仅供页面展示，不构成专业诊断，也不会发送通知。', items: []
  }
  const profiles = {
    801: {
      lifecycle: { student_id: 801, student_name: '陈知夏（演示）', current_stage: 'application_prep', current_stage_label: '申请准备', stage_progress: 68, next_milestone: '提交个人陈述终稿', next_deadline: localDate(3), study_country: '新加坡', study_program: '商业分析' },
      detail: { id: 801, notice: '演示档案，仅供页面展示。', student: { id: 801, name: '陈知夏（演示）', real_name: '陈知夏（演示）', student_name: '陈知夏（演示）', student_no: 'DEMO2026001', school: '国内示范大学（演示）', major: '工商管理', gpa: '3.8 / 4.0', language_score: '雅思 7.0（演示）', stage: '申请准备', counselor_name: '演示管理员', guardian_names: '陈先生、陈女士（演示）', phone: '138****8001', target_country: '新加坡', target_major: '商业分析', service_status: '服务中', remark: '本页面所有档案内容均为演示数据。' } }
    },
    802: {
      lifecycle: { student_id: 802, student_name: '林一诺（演示）', current_stage: 'application_prep', current_stage_label: '语言备考', stage_progress: 46, next_milestone: '完成雅思全真模考', next_deadline: localDate(6), study_country: '澳大利亚', study_program: '教育学' },
      detail: { id: 802, notice: '演示档案，仅供页面展示。', student: { id: 802, name: '林一诺（演示）', real_name: '林一诺（演示）', student_name: '林一诺（演示）', student_no: 'DEMO2026002', school: '国内师范大学（演示）', major: '教育学', gpa: '3.6 / 4.0', language_score: '雅思 6.5（演示）', stage: '语言备考', counselor_name: '演示管理员', guardian_names: '王女士（演示）', phone: '138****8002', target_country: '澳大利亚', target_major: '教育学', service_status: '服务中', remark: '本页面所有档案内容均为演示数据。' } }
    },
    803: {
      lifecycle: { student_id: 803, student_name: '周予安（演示）', current_stage: 'application_prep', current_stage_label: '面试准备', stage_progress: 75, next_milestone: '参加模拟面试', next_deadline: localDate(7), study_country: '中国香港', study_program: '信息管理' },
      detail: { id: 803, notice: '演示档案，仅供页面展示。', student: { id: 803, name: '周予安（演示）', real_name: '周予安（演示）', student_name: '周予安（演示）', student_no: 'DEMO2026003', school: '国内理工大学（演示）', major: '信息管理与信息系统', gpa: '3.5 / 4.0', language_score: '雅思 7.0（演示）', stage: '面试准备', counselor_name: '演示管理员', guardian_names: '周先生（演示）', phone: '138****8003', target_country: '中国香港', target_major: '信息管理', service_status: '服务中', remark: '本页面所有档案内容均为演示数据。' } }
    }
  }
  const selected = profiles[Number(studentId)] || profiles[801]
  const root = {
    data_mode: 'demo', demo: true, notice: '演示数据：由浏览器本地生成，不查询真实数据库。',
    lifecycle: selected.lifecycle,
    detail: selected.detail,
    scores: [{ student_id: 801, course_name: '雅思写作', score: 86, semester: '2026 秋季', exam_name: '模考二', updated_at: now() }, { student_id: 802, course_name: '学术英语听力', score: 91, semester: '2026 秋季', exam_name: '模考三', updated_at: now() }, { student_id: 803, course_name: '面试英语表达', score: 88, semester: '2026 秋季', exam_name: '阶段测评', updated_at: now() }],
    records: [{ title: '选校方案确认', record_type: '沟通记录', content: '已确认新加坡三所目标院校及专业方向。', created_at: now() }, { title: '文书第二稿反馈', record_type: '文书审核', content: '建议补充数据分析项目中的个人贡献。', created_at: now() }],
    summary: { total_students: 3, active_students: 3, submitted_applications: 4, pending_tasks: 5, satisfaction: 96, collection_rate: 78 },
    items: [{ label: '本月新增报名', value: 12, unit: '人' }, { label: '申请递交完成率', value: 86, unit: '%' }, { label: '服务满意度', value: 96, unit: '%' }, { label: '待处理提醒', value: 4, unit: '条' }]
  }
  const override = state.qimeiRoots?.get(`${endpoint}:${selected.detail.id}`)
  if (override) Object.assign(root, clone(override))
  if (endpoint === 'workspace/archive') return { ...root, id: root.detail.id, student: root.detail.student, profile: root.detail.student }
  if (endpoint === 'fees/quality-metrics') return {
    ...root, task_on_time_rate: 0.93, material_issue_rate: 0.12, progress_update_timeliness: 0.9, avg_satisfaction: 4.7,
    delivery_completeness: 0.86, compliance_issue_rate: 0.04, complaint_response_minutes: 18,
    counts: { contracts: 2, charges: 3, documents_current: 2, offers_total: 2, materials_current: 3, deliverables_total: 2, authenticity_checks: 2 },
    tasks_due: 3, tasks_on_time: 3, tasks_total: 5, tasks_open: 3, tasks_overdue: 0, name: '陈知夏（演示）· 服务质量指标'
  }
  return root
}

function guideReply(query = '') {
  const q = String(query)
  let reply
  if (/试用期|转正/.test(q)) reply = { answer: '【演示资料】新员工试用期一般为三个月，到期前由直属负责人发起转正评估。具体时长以本人劳动合同为准；不确定个人情况时可请人力行政协助确认。', citations: ['演示《新员工入职指南》 · 试用期与转正'], handoff: true }
  else if (/报销|差旅/.test(q)) reply = { answer: '【演示资料】差旅费用应在行程结束后 5 个工作日内提交，附上审批单与合规票据；大额支出须事前审批。', citations: ['演示《费用报销指引》 · 差旅报销'] }
  else if (/请假|假期|年假/.test(q)) reply = { answer: '【演示资料】年假需至少提前 1 个工作日在工作台提交申请；病假可在返岗后补提证明。具体额度以人力行政发布的最新制度为准。', citations: ['演示《员工假期制度》 · 年假与病假'] }
  else reply = { answer: '【演示资料】入职第一周请完成三项材料提交并参加信息安全培训，再与直属负责人确认试用期目标。此回答来自演示制度库，不代表公司真实规定。', citations: ['演示《新员工入职指南》 · 第一周清单'] }
  const summary = '【演示】请协助确认新员工试用期评估与转正材料由哪个部门办理。'
  return {
    answer: reply.answer, citations: reply.citations, need_human_handoff: !!reply.handoff, handoff_summary: reply.handoff ? summary : '',
    handoff_offer: reply.handoff ? { available: true, requires_confirmation: true, recommended_summary: summary } : null
  }
}

function normalDailyText() {
  return '上午与陈知夏家长沟通新加坡院校申请材料，确认了推荐人安排和文书提交时间。下午完成两位学生的申请进度复核，并与文书老师同步修改意见。\n目前还有一份实习证明未收齐，需要学生服务部协助提醒。\n明日计划：回访林一诺的雅思备考情况，整理本周申请递交清单。'
}

function dailyRecord(day, status = 'submitted', offset = 0) {
  if (state.reports.has(day)) return state.reports.get(day)
  const raw = normalDailyText()
  const report = {
    id: nextId(), report_date: day, raw_text: raw, status,
    completed_today: raw.split('\n')[0], key_progress: [raw.split('\n')[0]], risks_text: raw.split('\n')[1], risks: raw.split('\n')[1], tomorrow_plan: raw.split('\n')[2], next_plan: raw.split('\n')[2],
    structured_sections: { completed_today: [raw.split('\n')[0]], key_progress: [raw.split('\n')[0]], issues_and_risks: [raw.split('\n')[1]], coordination_needed: ['请学生服务部协助提醒实习证明'], tomorrow_plan: [raw.split('\n')[2]] },
    update_time: `${day}T${offset ? '18:22' : '17:40'}:00+08:00`, updated_at: `${day}T${offset ? '18:22' : '17:40'}:00+08:00`, submitted_at: status === 'submitted' ? `${day}T18:22:00+08:00` : null, version: 1
  }
  state.reports.set(day, report)
  return report
}

const members = [
  { employee_id: 7101, real_name: '林可', department_name: '留学规划中心（演示）', department_id: 2, position_name: '高级规划顾问' },
  { employee_id: 7102, real_name: '苏禾', department_name: '留学规划中心（演示）', department_id: 2, position_name: '规划顾问' },
  { employee_id: 7103, real_name: '唐可', department_name: '申请与文书部（演示）', department_id: 3, position_name: '文书顾问' },
  { employee_id: 7104, real_name: '赵岚', department_name: '申请与文书部（演示）', department_id: 3, position_name: '高级文书顾问' },
  { employee_id: 7105, real_name: '季闻舟', department_name: '学生服务中心（演示）', department_id: 4, position_name: '班主任' },
  { employee_id: 7106, real_name: '温以宁', department_name: '学生服务中心（演示）', department_id: 4, position_name: '签证顾问' }
]

function ledgerRows(day) {
  const submitted = dailyRecord(localDate(-1))
  return members.map((m, i) => {
    const status = i < 3 ? 'submitted' : i === 3 ? 'draft' : 'missing'
    const timing = i === 0 ? 'on_time' : i === 1 ? 'late' : i === 2 ? 'on_time' : i === 5 && day < localDate(0) ? 'overdue' : 'pending'
    return { ...m, status, timing, submitted_at: status === 'submitted' ? `${day}T${i === 1 ? '09:10' : '17:45'}:00+08:00` : null, _sample: submitted, _index: i }
  })
}

function observation(day) {
  return {
    id: 3301, report_date: day, scope: { name: '全公司（演示）', type: 'company', id: null }, lifecycle_status: 'active', audit_log_id: 6106, primary_model: 'deepseek-v4-flash（演示声明）', audit_model: 'qwen3.7-flash（演示声明）', create_time: `${day}T19:35:00+08:00`,
    summary_report: { summary: '【演示管理观察】团队申请材料推进总体平稳。林可、苏禾已完成重点学生方案确认；部分成员仍需补齐实习证明材料。', highlights: ['3 份申请方案已完成客户确认', '文书二稿平均反馈周期较上周缩短'], risks: ['1 份实习证明尚未收齐，可能影响递交节奏'], coordination: ['建议学生服务部协助提醒学生补交证明材料'], follow_ups: ['周四前复核待递交清单并更新进度'] }
  }
}

function answerAssistant(query, body) {
  const q = String(query || '').trim()
  if (/^(确认执行|确认|确定|提交|是的|好的|同意)$/.test(q)) return { answer: '【演示】已模拟确认刚才的办理预览。这是一次页面演示，没有创建或修改任何真实业务记录。', intent: 'confirm', demo: true }
  if (/^(取消执行|取消|暂时不办|算了|不办了)$/.test(q)) return { answer: '【演示】已取消本次办理预览，不会写入任何数据。', intent: 'cancel', demo: true }
  if (/待审请假|查看请假|请假记录/.test(q)) {
    const pending = state.leaves.filter(x => x.status === 'pending').length
    return { answer: `【演示】当前模拟列表有 ${pending} 条待审批请假（陈知夏·病假、林一诺·事假）。请到“学生综管 → 请假审批”查看或模拟办理；这里只做查询，没有修改任何记录。`, intent: 'leave_query', demo: true }
  }
  if (/待处理工单|查看工单|工单列表|我的工单/.test(q)) {
    const open = state.tickets.filter(x => x.status === 'pending' || x.status === 'processing').length
    return { answer: `【演示】当前模拟列表有 ${open} 条待处理或处理中的工单，例如宿舍网络报修与选课咨询。请到“学生综管 → 工单跟进”查看；这里只做查询，没有修改任何记录。`, intent: 'ticket_query', demo: true }
  }
  if (/查询学生成绩|查看成绩|成绩查询/.test(q)) {
    return { answer: '【演示】当前模拟成绩列表有 3 条记录（陈知夏、林一诺、周予安），包含学术英语、留学申请写作等课程。请到“学生综管 → 成绩管理”查看；这里只做查询，未读取真实成绩。', intent: 'score_query', demo: true }
  }
  if (/请假|年假|休假|调休/.test(q) && !/制度|规定|政策|几天|额度/.test(q)) {
    return { answer: '【演示办理预览】员工年假申请：林可（演示），2026-12-29 至 2026-12-30，共 2 天；工作交接人：苏禾。请核对后回复“确认”或“取消”。', intent: 'leave_demo', pending_action: { type: 'leave_demo', stage: 'awaiting_confirm', title: '演示请假申请（尚未提交）', summary: '林可 · 年假 2 天', details: ['日期：2026-12-29 至 2026-12-30', '交接人：苏禾（演示）'], hint: '回复“确认”模拟提交，或回复“取消”放弃。', revision: 'demo-leave' }, demo: true }
  }
  if (/工单|转人工/.test(q)) {
    return { answer: '【演示办理预览】拟为你创建一条“设备报修”工单，并转交行政支持组。此操作尚未执行，请回复“确认”或“取消”。', intent: 'handoff_demo', pending_action: { type: 'handoff_demo', stage: 'awaiting_confirm', title: '演示工单与转人工（尚未提交）', summary: '设备报修 · 行政支持组', details: ['问题：办公区打印机无法连接', '优先级：普通'], hint: '回复“确认”模拟提交，或回复“取消”放弃。', revision: 'demo-handoff' }, demo: true }
  }
  if (/你好|嗨|早安|晚上好/.test(q)) return { answer: '你好！这里是全量演示助手。我可以陪你演示一段自然对话，也可以展示请假、工单和知识查询的模拟流程。', intent: 'chat', demo: true }
  if (/累|辛苦|疲惫|休息/.test(q)) return { answer: '辛苦了。先喝口水、活动一下肩颈，给自己几分钟缓一缓。今天的进度不用一次全部做完，挑最重要的一件先推进就好。', intent: 'chat', demo: true }
  if (/午饭|午餐|吃点什么|吃啥/.test(q)) return { answer: '午餐可以选一份有蔬菜、有优质蛋白的简餐，比如鸡胸肉杂粮饭配清炒时蔬；下午容易犯困的话，主食别吃得太撑。', intent: 'chat', demo: true }
  if (/还记得|刚才|之前说/.test(q)) {
    return { answer: chatTurn > 1 ? '记得呀，你刚才说今天忙着整理申请材料、和家长沟通，感觉有点累。现在有轻松一点吗？' : '你刚才还没有告诉我今天的情况呢，愿意说说吗？', intent: 'chat', demo: true }
  }
  if (/班车|食堂|福利|薪资|薪酬/.test(q)) return { answer: '这项信息在演示数据里没有可核实的依据，所以我不会编造答案。可以查看已发布的内部制度，或向人力行政部确认。', intent: 'chat', demo: true }
  if (/周报|发言|紧张|拖延/.test(q)) return { answer: '可以先写出最重要的一件事，再补上进展、卡点和下一步。发言前把要点压缩成三句话，会比逐字背诵更轻松。', intent: 'chat', demo: true }
  if (/请假|迟到|加班/.test(q)) return { answer: '这涉及具体制度，我会优先查已发布的资料。如没有依据，会明确说明查不到，并建议向人力行政确认。', intent: 'chat', demo: true }
  return { answer: '收到。当前是全量演示模式，我会用模拟回复展示企业助手的交互；涉及制度、实时业务数据或写入操作时，会明确标注这是演示结果。', intent: 'chat', demo: true }
}

const qimeiAliases = { 'workspace/applications': 'applications', 'workspace/tasks': 'tasks', 'psych/alerts': 'alerts', 'workspace/guardians': 'admin/guardians' }
const qimeiStudents = { 801: '陈知夏（演示）', 802: '林一诺（演示）', 803: '周予安（演示）' }
const qimeiActionStatus = {
  confirm: 'confirmed', verify: 'verified', 'ai-check': 'ai_checked', resolve: 'passed', review: 'reviewed',
  polish: 'ai_draft', publish: 'published', deliver: 'submitted', summary: 'summarized',
  push: 'pushed', 'false-positive': 'false_positive', feedback: 'contacted', accept: 'accepted', cancel: 'cancelled',
  close: 'closed', cover: 'completed', answer: 'answered', revoke: 'revoked'
}
function applyQimeiAction(endpoint, method, body) {
  const payload = body && typeof body === 'object' && !Array.isArray(body) ? body : {}
  if (method === 'PATCH') throw Object.assign(new Error('演示数据暂未覆盖这个入口；未访问真实后端。'), { status: 404 })
  // Resolve the collection from the same in-memory catalog the GET routes display.
  const parts = endpoint.split('/').filter(Boolean)
  let match = null
  for (let n = parts.length; n >= 1 && !match; n -= 1) {
    const base = parts.slice(0, n).join('/')
    const key = qimeiAliases[base] || base
    if (state.qimei.has(key)) match = { key, rest: parts.slice(n) }
  }
  if (!match) match = { key: qimeiAliases[endpoint] || endpoint, rest: [] }
  const { key, rest } = match
  const items = getQimeiItems(key)
  const generate = endpoint === 'doc-ai/documents/generate'
  const id = generate ? '' : rest[0] || ''
  const target = id ? items.find(x => [x?.id, x?.event_id, x?.student_id].some(v => v !== undefined && String(v) === id)) : null
  const action = (target ? rest.slice(1) : rest).join('/')
  if (id && !target) throw Object.assign(new Error('当前模拟列表中没有这条记录，请刷新后重试。'), { status: 404 })
  if (method === 'DELETE') {
    if (target) { const index = items.indexOf(target); if (index >= 0) items.splice(index, 1) }
    return { ok: true, deleted: true, data_mode: 'demo', message: '演示模式：已从当前页面内存移除记录，未写入真实系统。' }
  }
  if (target) {
    const updates = { ...payload }
    if (action === 'verify') updates.verify_status = payload.verify_status || 'verified'
    if (action === 'revoke') updates.state = 'revoked'
    if (action === 'scope') {
      if (Array.isArray(payload.visible_scopes)) updates.visible_scopes = payload.visible_scopes
      if ('can_confirm_documents' in payload) updates.can_confirm_documents = payload.can_confirm_documents
    }
    const next = qimeiActionStatus[action]
    if (next) {
      updates.status = payload.status || next
      if (action === 'push') updates.status_label = '已推送（演示）'
      if (action === 'confirm' || action === 'accept') updates.confirmed_at = now()
      if (action === 'summary') updates.summary = `【演示摘要】${target.title || '本次沟通'}：已记录主要沟通事项，待跟进事项以原文为准。`
    }
    Object.assign(target, updates, { updated_at: now() })
    if ('revision' in target) target.revision = Number(target.revision) + 1
    if ('version' in target) target.version = Number(target.version) + 1
    return { ...clone(target), data_mode: 'demo', message: '演示模式：操作已更新当前页面内存，未写入真实系统。' }
  }
  if (method === 'PUT' && endpoint === 'lifecycle/overview') {
    const previous = qimeiRoot('lifecycle/overview', Number(payload.student_id) || 801)
    const stageLabels = { application_prep: '申请准备', submitted: '已递交', under_review: '审核中', offer_received: '收到录取', visa_processing: '签证办理', enrolled: '已入学' }
    const rootKey = `lifecycle/overview:${Number(payload.student_id) || 801}`
    state.qimeiRoots.set(rootKey, { lifecycle: { ...previous.lifecycle, ...payload, current_stage_label: stageLabels[payload.current_stage] || previous.lifecycle.current_stage_label, updated_at: now() } })
    return { ...clone(state.qimeiRoots.get(rootKey).lifecycle), data_mode: 'demo', message: '演示模式：当前阶段已在本页模拟更新，未写入真实系统。' }
  }
  if (method === 'POST' || endpoint.endsWith('/generate')) {
    if (!['', 'generate'].includes(action)) return { ok: true, status: 'done', data_mode: 'demo', message: '演示模式：操作已在当前页面模拟，未写入真实系统。' }
    const sid = Number(payload.student_id) || 801
    const defaults = { tasks: 'todo', 'doc-ai/competitiveness': 'draft', 'doc-ai/strategies': 'draft', 'doc-ai/documents': 'ai_draft', 'lifecycle/deliverables': 'pending', 'fees/services': 'active', 'fees/contracts': 'draft', 'admin/guardians': 'authorized', 'workspace/communications': 'logged', 'admin/emotion-kb': 'active', 'admin/wellbeing-content': 'published', 'admin/policies': 'published', 'admin/videos': 'published', 'life/guides': 'published', 'life/countries': 'published', 'life/knowledge': 'published', 'life/policies': 'published', 'life/videos': 'published' }
    const created = {
      id: nextId(), student_id: sid, student_name: qimeiStudents[sid] || '演示学生（演示）',
      status: payload.status || defaults[key] || 'pending', created_at: now(), updated_at: now(),
      ...payload
    }
    if (key === 'fees/services' && payload.name && !payload.service_name) created.service_name = payload.name
    if (key === 'tasks') { created.owner_name = created.owner_name || '演示管理员'; created.title = created.title || '新分配的演示任务' }
    if (key === 'doc-ai/documents') { created.title = created.title || '新生成的演示文书'; created.content = created.content || '【演示文书草稿】此内容由浏览器本地生成，仅用于展示排版与交互，未调用任何模型。'; created.summary = '演示草稿，待审阅。' }
    if (key === 'doc-ai/strategies') { created.core_theme = created.core_theme || payload.title || '新制定的演示策略'; created.status = 'draft' }
    items.unshift(created)
    return { ...clone(created), data_mode: 'demo', message: '演示模式：已新增到当前页面内存，未写入真实系统。' }
  }
  return { ok: true, status: 'done', data_mode: 'demo', message: '演示模式：操作已在当前页面模拟，未写入真实系统。' }
}

export async function demoApi(path, { body, method = body !== undefined ? 'POST' : 'GET' } = {}) {
  const u = new URL(path, location.origin)
  const p = u.pathname, m = method.toUpperCase(), seg = p.split('/').filter(Boolean)
  try { if (m === 'POST' && p === '/api/junqin/integration/reconcile') { const matched = state.logs.filter(x => x.reconcile_status === 'matched').length; const mismatch = state.logs.filter(x => x.reconcile_status !== 'matched').length; return { matched, mismatch, requeued: 1 } } } catch {}
  if (p.startsWith('/api/junqin/auth/')) {
    if (p.endsWith('/logout')) return {}
    if (p.endsWith('/options')) return { quick_login_enabled: true, demo_identities: { workbench: [{ role_code: 'admin', label: '系统管理员（全量演示）', hint: '所有模块与模拟数据' }] } }
    return { ...DEMO_PROFILE, session_token: DEMO_TOKEN }
  }
  if (p.startsWith('/api/junjie/audit/logs')) {
    const detailMatch = p.match(/^\/api\/junjie\/audit\/logs\/(\d+)(\/review)?$/)
    const row = detailMatch ? state.audits.find(x => x.id === Number(detailMatch[1])) : null
    if (detailMatch && !row) throw Object.assign(new Error('演示审计记录不存在。'), { status: 404 })
    if (detailMatch && detailMatch[2] && m === 'POST') {
      if (!['approved', 'rejected'].includes(row.original_audit_status)) throw Object.assign(new Error('演示模式：待审记录不能由人工一键放行，也不会自动写入业务数据。'), { status: 409 })
      if (!['approved', 'rejected'].includes(body?.decision) || !String(body?.reason || '').trim()) throw Object.assign(new Error('请选择结论并填写复核依据。'), { status: 422 })
      const review = { id: nextId(), decision: body.decision, reason: String(body.reason).trim().slice(0, 500), reviewer_id: 9001, created_at: now() }
      row.reviews.push(review)
      row.effective_status = body.decision
      row.latest_review = review
      return { ok: true, review: clone(review), demo: true }
    }
    if (detailMatch) return clone(row)
    const status = u.searchParams.get('status') || ''
    const moduleName = (u.searchParams.get('module_name') || '').trim().toLowerCase()
    const filtered = state.audits.filter(x => (!status || x.effective_status === status) && (!moduleName || x.module_name.toLowerCase().includes(moduleName)))
    const page = Math.max(1, Number(u.searchParams.get('page')) || 1)
    const pageSize = Math.max(1, Math.min(100, Number(u.searchParams.get('page_size')) || 30))
    return { items: clone(filtered.slice((page - 1) * pageSize, page * pageSize)), total: filtered.length, page, page_size: pageSize, demo: true }
  }
  if (p === '/api/junqin/integration/health') return { connectors: clone(state.connectors) }
  if (p === '/api/junqin/integration/logs') return clone(state.logs)
  if (p === '/api/junqin/integration/reconcile') {
    const matched = state.logs.filter(x => x.reconcile_status === 'matched').length
    const mismatch = state.logs.filter(x => x.reconcile_status !== 'matched').length
    return { matched, mismatch, requeued: 0 }
  }
  if (p.includes('/api/junqin/integration/connectors/')) { const code = decodeURIComponent(seg.at(-1)); const c = state.connectors.find(x => x.connector_code === code); if (c) c.sim_behavior = body?.sim_behavior || 'success'; return { ok: true } }
  if (p === '/api/junqin/integration/sync') {
    const id = nextId(); const code = body?.connector_code || 'crm'
    state.logs.unshift({ id, connector_code: code, status: 'succeeded', retry_count: 0, reconcile_status: 'matched', update_time: now(), create_time: now() })
    const c = state.connectors.find(x => x.connector_code === code); if (c) { c.last_health_status = 'healthy'; c.last_health_check_at = now(); c.pending_count += 1 }
    return { id, status: 'succeeded', data_mode: 'demo' }
  }
  if (p === '/api/wenhao/todos/summary') return { open: state.todos.filter(x => x.status !== 'closed').length, overdue: state.todos.filter(x => x.overdue).length, unread: state.messages.filter(x => !x.read_time).length }
  if (p === '/api/wenhao/todos') return clone(state.todos)
  if (p === '/api/wenhao/messages') return clone(state.messages)
  if (p.startsWith('/api/wenhao/messages/') && p.endsWith('/read')) { const id = Number(seg.at(-2)); const x = state.messages.find(v => v.id === id); if (x) x.read_time = now(); return { ok: true } }
  if (p === '/api/zenan/leads') return { total: 3, items: clone([
    { id: 8801, customer_name: '顾清欢（演示）', contact_info: '138****8801', education_level: '本科 · 大三', intended_country: '新加坡', intended_major: '商业分析', source_channel: '官网咨询', follow_stage: 'qualified', status: 'qualified' },
    { id: 8802, customer_name: '陆明远（演示）', contact_info: '139****8802', education_level: '本科 · 大四', intended_country: '英国', intended_major: '计算机科学', source_channel: '朋友推荐', follow_stage: 'contacting', status: 'contacting' },
    { id: 8803, customer_name: '宋知遥（演示）', contact_info: '137****8803', education_level: '本科 · 已毕业', intended_country: '澳大利亚', intended_major: '教育学', source_channel: '线下宣讲会', follow_stage: 'new', status: 'new' }
  ]) }
  if (p === '/api/junjie/org/directory' || p === '/api/junjie/org/tree') return []
  if (p === '/api/junjie/org/assistant-query') return { answer: '【演示】可在“组织与报告”页查看模拟的演示组织；留学规划中心由周芷宁负责，学生服务中心由顾南乔负责。', data_mode: 'demo' }
  if (p === '/api/junjie/report/reports') return { total: 4, items: clone([
    { id: 7001, report_title: '留学规划中心 · 11月运营月报（演示）', department_scope: '留学规划中心（演示）', period_start: '2026-11-01', period_end: '2026-11-30', version_no: 2, status: 'formal' },
    { id: 7002, report_title: '学生服务 · 11月满意度分析（演示）', department_scope: '学生服务中心（演示）', period_start: '2026-11-01', period_end: '2026-11-30', version_no: 1, status: 'formal' },
    { id: 7003, report_title: '申请与文书部 · 服务质量周报（演示）', department_scope: '申请与文书部（演示）', period_start: '2026-11-17', period_end: '2026-11-23', version_no: 3, status: 'formal' },
    { id: 7004, report_title: '全公司 · 11月客户经营分析（演示）', department_scope: '全公司（演示）', period_start: '2026-11-01', period_end: '2026-11-30', version_no: 1, status: 'formal' }
  ]) }
  if (p === '/api/junjie/assistant/chat' || p.startsWith('/api/junjie/assistant/onboarding')) {
    if (p.endsWith('/handoffs') || p.includes('/handoffs/')) {
      if (m === 'GET') return { items: clone(state.handoffs), total: state.handoffs.length, data_mode: 'demo' }
      if ((m === 'POST' || m === 'PATCH') && (p.endsWith('/handoffs') || p.includes('/handoffs/'))) {
        const id = Number(p.match(/\/handoffs\/(\d+)(?:\/|$)/)?.[1] || 0) || null
        const item = state.handoffs.find(x => x.id === id)
        if (item) {
          if (p.endsWith('/notification/retry')) { item.notification_status = 'sent'; item.notification_attempts += 1; item.notification_error = null }
          else { if (body?.status) item.status = body.status; if (body?.resolution_note) item.resolution_note = body.resolution_note; item.version += 1 }
          return { handoff: clone(item), notice: '【演示】交接单已在当前页面模拟更新，未通知真实人员。', data_mode: 'demo' }
        }
        const created = { id: nextId(), status: 'pending', department: '人力行政部（演示）', assignee_position: '行政专员', requester_display_name: '演示管理员', assignee_display_name: '待领取', handoff_summary: body?.summary || '演示人工协助请求', notification_status: 'sent', notification_attempts: 1, notification_log_id: `DEMO-NOTIFY-${serial}`, notification_error: null, version: 1, can_handle: true, can_retry_notification: false }
        state.handoffs.unshift(created); return { handoff: clone(created), notice: '【演示】交接单已模拟创建，站内通知仅在本页显示，未发送给真实人员。', data_mode: 'demo' }
      }
    }
    if (m === 'POST') return { ...guideReply(body?.query || u.searchParams.get('query') || ''), data_mode: 'demo' }
  }
  if (p === '/api/junqin/dify/chat/reset') return { cleared: true, data_mode: 'demo' }
  if (p === '/api/junqin/dify/chat') {
    const q = String(body?.query || '')
    if (!/^(确认执行|确认|确定|提交|是的|好的|同意|取消执行|取消|暂时不办|算了|不办了)$/.test(q.trim())) chatTurn += 1
    const answer = answerAssistant(q, body || {})
    selectedPending = answer.pending_action || null
    if (answer.intent === 'confirm' || answer.intent === 'cancel') selectedPending = null
    return { source: 'dify_assistant', conversation_id: 'demo-conversation', visible_menus: DEMO_PROFILE.visible_menus, pending_action: selectedPending, followups: [], ...answer }
  }
  if (p === '/api/junqin/leave/requests') return clone(state.leaves.filter(x => !u.searchParams.get('status') || x.status === u.searchParams.get('status')))
  if (p.startsWith('/api/junqin/leave/requests/')) {
    const id = Number(seg[4]), item = state.leaves.find(x => x.id === id), action = seg.at(-1)
    if (!item) throw Object.assign(new Error('演示记录不存在，请刷新。'), { status: 404 })
    if (action === 'preview') { const after = { ...item, status: body.status, approval_comment: body.approval_comment || '' }; return { before: { status: item.status, approval_comment: item.approval_comment || '' }, after: { status: after.status, approval_comment: after.approval_comment }, preview_token: 'demo-preview', expires_in: 300 } }
    if (action === 'approve') { item.status = body.status; item.approval_comment = body.approval_comment || ''; item.version += 1; return { ...clone(item), demo: true } }
  }
  if (p === '/api/junqin/feedback/tickets') return clone(state.tickets)
  if (p.startsWith('/api/junqin/feedback/tickets/')) { const item = state.tickets.find(x => x.id === Number(seg[4])); if (item) { item.status = body?.status || item.status; if (body?.solution) item.solution = body.solution; item.version += 1; return { ...clone(item), demo: true } } throw Object.assign(new Error('演示工单不存在。'), { status: 404 }) }
  if (p === '/api/junqin/scores') { if (m === 'POST') { const row = { id: nextId(), student_id: Number(body?.student_id), student_name: state.students?.find(x => x.id === Number(body?.student_id))?.real_name || '演示学生', course_name: body?.course_name || '演示课程', semester: body?.semester || '2026 秋季（演示）', score: Number(body?.score || 0), remark: body?.remark || '', version: 1 }; state.scores.unshift(row); return clone(row) } return clone(state.scores) }
  if (p.startsWith('/api/junqin/scores/')) { const item = state.scores.find(x => x.id === Number(seg[3])); if (!item) throw Object.assign(new Error('演示成绩不存在。'), { status: 404 }); const before = { score: item.score, remark: item.remark }; const after = { score: Number(body?.score ?? item.score), remark: body?.remark ?? item.remark }; if (seg.at(-1) === 'preview') return { before, after, preview_token: 'demo-preview', expires_in: 300 }; if (m === 'PUT') { Object.assign(item, after, { version: item.version + 1 }); return { ...clone(item), demo: true }; } return clone(item) }
  if (p === '/api/junqin/students') return clone([{ id: 7011, real_name: '陈知夏（演示）', student_no: 'DEMO2026001' }, { id: 7012, real_name: '林一诺（演示）', student_no: 'DEMO2026002' }, { id: 7013, real_name: '周予安（演示）', student_no: 'DEMO2026003' }])
  if (p === '/api/junqin/workbench/students/enroll') {
    const isPreview = body?.preview_only === true
    if (isPreview) return { preview_only: true, issue_binding_code_only: !!body?.issue_binding_code_only, real_name: '陈知夏（演示）', user_id: body?.user_id || 8801, phone: body?.phone || '13800008801', ...Object.fromEntries(['student_no', 'school', 'major', 'grade', 'abroad_country'].filter(k => body?.[k]).map(k => [k, body[k]])) }
    return body?.issue_binding_code_only ? { binding_code: 'DEMO-8K2P-7M4Q', phone: body?.phone || '13800008801', expire_time: new Date(Date.now() + 86400000).toISOString() } : { real_name: '陈知夏（演示）', user_id: body?.user_id || 8801, demo: true }
  }
  if (p.startsWith('/api/qimei/')) {
    const endpoint = p.slice('/api/qimei/'.length)
    if (m === 'GET') {
      if (endpoint === 'workspace/tasks' || endpoint === 'psych/students') { const items = getQimeiItems(endpoint === 'workspace/tasks' ? 'tasks' : endpoint); return { items, total: items.length, data_mode: 'demo' } }
      if (['lifecycle/overview', 'workspace/profile', 'workspace/archive', 'fees/quality-metrics', 'academic/service-records', 'academic/scores', 'life/emergency', 'psych/me/overview'].includes(endpoint)) return qimeiRoot(endpoint, Number(u.searchParams.get('student_id')))
      let items = getQimeiItems(endpoint)
      const studentId = Number(u.searchParams.get('student_id'))
      if (studentId && items.some(x => x && x.student_id !== undefined)) items = items.filter(x => Number(x.student_id) === studentId)
      return { items, total: items.length, data_mode: 'demo' }
    }
    return applyQimeiAction(endpoint, m, body)
  }
  if (p.startsWith('/api/junjie/daily-reports/')) {
    const tail = p.slice('/api/junjie/daily-reports/'.length)
    if (tail === 'manage/scope') return { can_manage: true, is_admin: true, departments: [{ id: 1, name: '留学规划中心（演示）', member_count: 2 }, { id: 2, name: '申请与文书部（演示）', member_count: 2 }, { id: 3, name: '学生服务中心（演示）', member_count: 2 }], members: members.map(x => ({ employee_id: x.employee_id, real_name: x.real_name, department: x.department_name })) }
    if (tail === 'manage/ledger') { const day = u.searchParams.get('report_date') || localDate(0); let rows = ledgerRows(day); const dept = Number(u.searchParams.get('department_id')); const status = u.searchParams.get('status'); if (dept) rows = rows.filter((x, i) => [2,3,4][dept - 1] === undefined || x.department_id === [0,1,2,3,4][dept]); if (status) rows = rows.filter(x => x.status === status); const submitted = rows.filter(x => x.status === 'submitted').length; const draft = rows.filter(x => x.status === 'draft').length; const on_time = rows.filter(x => x.timing === 'on_time').length; const late = rows.filter(x => x.timing === 'late').length; return { scope_member_count: members.length, summary: { due: rows.length, submitted, unsubmitted: rows.length - submitted, draft, missing: rows.length - submitted - draft, submission_rate: rows.length ? Math.round(submitted / rows.length * 100) : 0, on_time, late, overdue: rows.filter(x => x.timing === 'overdue').length }, members: clone(rows.map(({ _sample, _index, ...x }) => x)) } }
    if (tail === 'manage/ai-summary' || tail === 'manage/ai-observations') {
      if (m === 'GET') return { items: [observation(u.searchParams.get('report_date') || localDate(0))], total: 1 }
      const report = observation(body?.report_date || localDate(0))
      if (tail === 'manage/ai-summary') return { summary_report: report.summary_report, ai_run: { provider: '演示模拟', workflow_run_id: 'demo-run-3301', model: '演示模型', model_note: '模拟返回，未调用上游', elapsed_time: 0.8, total_tokens: 0, persisted: false }, scope: { name: '全公司（演示）' }, date_range: report.report_date, notice: '演示模拟：本结果不会落库，仅用于展示。' }
      if (m === 'POST') { state.observations.unshift({ ...report, id: nextId() }); return { summary_report: report.summary_report, ai_run: { provider: '演示模拟', workflow_run_id: 'demo-run-save', model: '演示模型', model_note: '模拟返回，未调用上游', elapsed_time: 1.1, total_tokens: 0, persisted: true }, persisted_id: serial, scope: { name: '全公司（演示）' }, date_range: report.report_date, notice: '演示模式：仅在当前页面内存中保留，不写入数据库。' } }
    }
    if (tail.startsWith('manage/reports/')) { const id = Number(seg[5]); const day = seg[6]; const member = members.find(x => x.employee_id === id) || members[0]; const raw = normalDailyText(); return { ...member, report_date: day, timing: 'on_time', submitted_at: `${day}T17:52:00+08:00`, completed_today: raw.split('\n')[0], key_progress: '', risks: raw.split('\n')[1], tomorrow_plan: raw.split('\n')[2], demo: true } }
    if (tail === 'me/ai-draft') { const draft = { completed_today: ['完成陈知夏家长沟通，确认推荐人及文书提交时间', '复核两位学生申请进度并同步文书修改意见'], key_progress: ['新加坡院校申请材料确认', '申请进度复核完成'], issues_and_risks: ['实习证明尚未收齐，可能影响递交'], coordination_needed: ['请学生服务部协助提醒学生补交'], tomorrow_plan: ['回访林一诺的雅思备考情况', '整理本周申请递交清单'] }; return { draft, workflow_run_id: 'demo-draft-7101', demo: true } }
    if (tail === 'me/ai-analyze') return { analysis: { overall: '【演示分析】今天的记录覆盖客户沟通、材料复核和跨部门协作，内容具体，原文清晰。', completed: ['家长沟通与推荐人确认', '两位学生申请进度复核', '与文书老师同步修改意见'], risks_or_gaps: ['实习证明尚未收齐'], manager_brief: '【演示】申请材料推进有序，需协调学生服务部补齐证明。', suggestions: ['明确实习证明跟进负责人和截止时间', '将待递交材料整理为清单逐项核对'] }, workflow_run_id: 'demo-analysis-7102', persisted: false, formal: false, demo: true }
    if (tail === 'me/ai/stream/start') return { session_id: 'demo-voice-session', demo: true }
    if (tail === 'me/ai/stream/chunk') return { transcript: '上午与家长沟通申请材料并确认推荐人，下午复核了两位学生的申请进度。' }
    if (tail === 'me/ai/stream/finish') return { text: '【演示语音转写】上午与家长沟通申请材料并确认推荐人，下午复核了两位学生的申请进度。' }
    if (tail.startsWith('me/ai/stream/')) return { cancelled: true, demo: true }
    if (tail === 'me/ledger') {
      const dates = [localDate(0), localDate(-1), localDate(-2), localDate(-3), localDate(-4), localDate(-5), localDate(-6), localDate(-7), localDate(-8), localDate(-9)]
      const items = dates.map((date, i) => { const hasDraft = i === 0; const submitted = !hasDraft && i !== 7; const raw = normalDailyText(); return { date, status: hasDraft ? 'draft' : submitted ? 'submitted' : 'overdue', timing: hasDraft ? 'pending' : submitted ? (i === 3 ? 'late' : 'on_time') : 'overdue', completeness: { filled: 3, total: 3 }, submitted_at: submitted ? `${date}T17:${i === 3 ? '50' : '52'}:00+08:00` : null, report_id: hasDraft ? nextId() : submitted ? nextId() : null, completed_today: raw.split('\n')[0], key_progress: [], risks: raw.split('\n')[1], tomorrow_plan: raw.split('\n')[2] } })
      return { summary: { total_days: dates.length, submitted: items.filter(x => x.status === 'submitted').length, on_time: items.filter(x => x.timing === 'on_time').length, late: items.filter(x => x.timing === 'late').length, draft: 1, overdue: items.filter(x => x.status === 'overdue').length, today_pending: true }, items }
    }
    if (tail === 'me') {
      for (let offset = 0; offset < 5; offset += 1) {
        const day = localDate(-offset)
        if (!state.reports.has(day)) dailyRecord(day, offset === 0 ? 'draft' : 'submitted', offset)
      }
      const all = [...state.reports.values()].sort((a, b) => b.report_date.localeCompare(a.report_date))
      return { items: clone(all), total: all.length }
    }
    if (tail.startsWith('me/')) {
      const parts = tail.split('/'); const day = parts[1]; const action = parts[2]
      if (!action && m === 'GET') { const report = state.reports.get(day) || dailyRecord(day, day === localDate(0) ? 'draft' : 'submitted', 0); return { report: clone(report) } }
      if (!action && m === 'PUT') { const prior = state.reports.get(day); const report = Object.assign(prior ? clone(prior) : { id: nextId(), report_date: day, status: 'draft', version: 1, submitted_at: null }, body, { report_date: day, status: 'draft', update_time: now(), updated_at: now() }); report.version = (prior?.version || 0) + 1; state.reports.set(day, report); return { saved: true, report: clone(report), demo: true } }
      if (action === 'submit') { const prior = state.reports.get(day); const report = Object.assign(prior ? clone(prior) : { id: nextId(), report_date: day }, body, { report_date: day, status: 'submitted', submitted_at: now(), update_time: now(), updated_at: now() }); report.version = (prior?.version || 0) + 1; state.reports.set(day, report); return { submitted: true, report: clone(report), demo: true } }
      if (action === 'withdraw') { const prior = state.reports.get(day); if (!prior || prior.status !== 'submitted') throw Object.assign(new Error('仅今天已提交的日报可撤回。'), { status: 409 }); prior.status = 'draft'; prior.submitted_at = null; prior.update_time = now(); prior.version += 1; return { withdrawn: true, report: clone(prior), demo: true } }
    }
  }
  throw Object.assign(new Error('演示数据暂未覆盖这个入口；未访问真实后端。'), { status: 404 })
}
let selectedPending = null
