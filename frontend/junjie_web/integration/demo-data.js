/**
 * 智能报告工作台的答辩演示数据。
 *
 * 所有数值都在浏览器内由随机种子生成，不读取业务表，也不会调用任何写接口。
 * 演示模式与真实模式的切换只影响俊杰前端的取数入口；真实接口与数据库结构不变。
 */

export const DEMO_MODE_KEY = 'junjie.report.demoMode';
export const DEMO_SEED_KEY = 'junjie.report.demoSeed';
export const DEMO_NOTICE = '答辩演示模式：当前数据由前端随机生成，不代表真实经营情况；所有操作只影响本页演示数据，不写入数据库。';

const SCHEMA_METRICS = 'junjie.m5-08.metrics.v1';
const SCHEMA_DASHBOARD = 'junjie.m5-08.dashboard.v1';
const DEMO_STAMP = '答辩演示数据';
const REPORT_LABELS = Object.freeze({
  daily_summary: '员工日报汇总',
  weekly_summary: '员工周报汇总',
  customer_ops: '客户经营分析',
  complaint_weekly: '投诉服务质效周报',
  psych_weekly: '学生心理关怀周报',
});

function storage() {
  try {
    return typeof window !== 'undefined' ? window.sessionStorage : null;
  } catch {
    return null;
  }
}

export function isDemoMode() {
  if (typeof window === 'undefined') return false;
  try {
    // 真实数据是默认值；只有用户明确在当前标签页点开演示模式才生成随机数据。
    return window.sessionStorage.getItem(DEMO_MODE_KEY) === '1'
      || window.localStorage.getItem('junjie.workbench.fullDemo') === '1';
  } catch {
    return false;
  }
}

/** 工作台的全量演示固定使用本地模拟；只有用户显式退出后才恢复真实模式。 */
export function isWorkbenchFullDemo() {
  if (typeof window === 'undefined') return false;
  try {
    return window.localStorage.getItem('junjie.workbench.fullDemo') === '1';
  } catch {
    return false;
  }
}

export function setDemoMode(enabled) {
  const target = storage();
  if (!target) return;
  target.setItem(DEMO_MODE_KEY, enabled ? '1' : '0');
}

function defaultSeed() {
  const target = storage();
  try {
    const saved = Number(target?.getItem(DEMO_SEED_KEY));
    if (Number.isFinite(saved) && saved > 0) return saved >>> 0;
    let next = 20261220;
    if (typeof crypto !== 'undefined' && typeof crypto.getRandomValues === 'function') {
      const buffer = new Uint32Array(1);
      crypto.getRandomValues(buffer);
      next = buffer[0] || next;
    }
    target?.setItem(DEMO_SEED_KEY, String(next));
    return next >>> 0;
  } catch {
    return 20261220;
  }
}

export function resetDemoSeed() {
  try {
    storage()?.removeItem(DEMO_SEED_KEY);
  } catch {
    // 会话存储不可用时下次仍使用默认种子。
  }
}

function hashSeed(text) {
  let hash = 2166136261;
  for (let index = 0; index < text.length; index += 1) {
    hash ^= text.charCodeAt(index);
    hash = Math.imul(hash, 16777619);
  }
  return hash >>> 0;
}

function randomFrom(seed) {
  let value = seed >>> 0;
  return () => {
    value += 0x6d2b79f5;
    let next = value;
    next = Math.imul(next ^ (next >>> 15), next | 1);
    next ^= next + Math.imul(next ^ (next >>> 7), next | 61);
    return ((next ^ (next >>> 14)) >>> 0) / 4294967296;
  };
}

function rounded(value, digits = 0) {
  const factor = 10 ** digits;
  return Math.round(value * factor) / factor;
}

function clamp(value, min, max) {
  return Math.min(max, Math.max(min, value));
}

const SOURCES = Object.freeze({
  customer_ops: ['crm_lead', 'crm_follow_up', 'student_profile'],
  weekly_summary: ['employee_daily_report', 'sys_user'],
  complaint_weekly: ['complaint', 'complaint_feedback'],
  psych_weekly: ['student_psych_record', 'student_psych_alert', 'student_psych_profile'],
  daily_summary: ['employee_daily_report', 'sys_user'],
});

// [指标键, 中文名称, 单位]
const METRIC_ROWS = Object.freeze({
  customer_ops: [
    ['customer_total_leads', '新增线索总数', '条'],
    ['customer_previous_leads', '上月新增线索数', '条'],
    ['customer_new_leads_mom_rate', '新增线索环比', '%'],
    ['customer_intent_leads', '新增有效意向线索', '条'],
    ['customer_signed_leads', '本月新增已签约线索', '条'],
    ['customer_lost_leads', '本月新增已流失线索', '条'],
    ['customer_lead_conversion_rate', '新增线索签约转化率', '%'],
    ['customer_churn_rate', '新增线索流失率', '%'],
    ['customer_avg_conversion_days', '平均签约转化时长', '天'],
    ['customer_follow_up_count', '本月跟进记录数', '次'],
    ['customer_potential_profile_count', '本月新增潜客画像数', '份'],
    ['customer_high_intent_profile_count', '本月新增高意向画像数', '份'],
  ],
  weekly_summary: [
    ['weekly_due_count', '周应交日报数', '人次'],
    ['weekly_submitted_count', '周已提交日报数', '人次'],
    ['weekly_unsubmitted_count', '周未提交日报数', '人次'],
    ['weekly_submission_rate', '周提交率', '%'],
    ['weekly_supplement_count', '周补交日报数', '人次'],
    ['weekly_reporting_employee_count', '周有日报员工数', '人'],
    ['weekly_risk_item_count', '周日报有效风险条数', '条'],
    ['weekly_previous_submitted_count', '上周已提交日报数', '人次'],
    ['weekly_previous_submission_rate', '上周提交率', '%'],
    ['weekly_submission_rate_wow', '周提交率环比变化', '百分点'],
  ],
  complaint_weekly: [
    ['complaint_total', '本周投诉量', '件'],
    ['complaint_previous_total', '上周投诉量', '件'],
    ['complaint_mom_change_rate', '投诉量环比', '%'],
    ['complaint_pending_count', '本周待处理投诉', '件'],
    ['complaint_processing_count', '本周处理中投诉', '件'],
    ['complaint_resolved_count', '本周已解决投诉', '件'],
    ['complaint_closed_count', '本周已关闭投诉', '件'],
    ['complaint_avg_resolution_hours', '平均处理时长', '小时'],
    ['complaint_median_resolution_hours', '处理时长中位数', '小时'],
    ['complaint_satisfaction_avg', '平均满意度', '分'],
    ['complaint_overdue_open_count', '期末超时未决投诉', '件'],
    ['complaint_open_count', '期末未决投诉存量', '件'],
    ['complaint_overdue_open_rate', '期末未决投诉超时率', '%'],
  ],
  psych_weekly: [
    ['psych_checkin_count', '周情绪打卡记录数', '条'],
    ['psych_checkin_student_count', '周打卡去重学生数', '人'],
    ['psych_avg_emotion_score', '本周平均情绪评分', '分'],
    ['psych_previous_avg_emotion_score', '上周平均情绪评分', '分'],
    ['psych_low_mood_tag_count', '周焦虑/低落/疲惫标签记录数', '条'],
    ['psych_alert_count', '周新增预警数', '条'],
    ['psych_open_alert_count', '周新增未闭环预警数', '条'],
    ['psych_high_alert_count', '周新增高风险预警数', '条'],
    ['psych_high_open_alert_count', '周新增高风险未闭环预警数', '条'],
    ['psych_high_risk_profile_count', '当前高风险画像人数', '人'],
  ],
});

function widget(id, title, key, chart, description) {
  return { widget_id: id, title, metric_key: key, chart_type: chart, description };
}

const DASHBOARD_SPECS = Object.freeze([
  {
    id: 9,
    report_type: 'customer_ops',
    title: '全域客户经营月报',
    schedule_name: '全域客户经营月报',
    description: '从线索获取到签约转化，按月审视全域客户经营质量与跟进投入。',
    widgets: [
      widget('mom-growth', '线索环比增速', 'customer_new_leads_mom_rate', 'number', '新增线索总数相对上月的变化。'),
      widget('intent-leads', '有效意向线索', 'customer_intent_leads', 'number', '处于 new / contacting / qualified 阶段的线索。'),
      widget('signed-leads', '本月新增签约', 'customer_signed_leads', 'number', '本月新增且当前已签约的线索。'),
      widget('lost-leads', '本月新增流失', 'customer_lost_leads', 'number', '本月新增且当前已流失的线索。'),
      widget('leads-trend', '新增线索走势', 'customer_total_leads', 'line', '按自然月观察线索获取节奏。'),
      widget('conversion-ring', '线索签约转化率', 'customer_lead_conversion_rate', 'pie', '签约线索数 / 本月新增线索总数。'),
      widget('followup-bars', '跟进投入走势', 'customer_follow_up_count', 'bar', '按自然月统计的跟进记录次数。'),
      widget('cycle-table', '平均签约转化时长', 'customer_avg_conversion_days', 'table', '从首次跟进到完成签约的平均天数。'),
    ],
  },
  {
    id: 10,
    report_type: 'weekly_summary',
    title: '员工日报周度运营',
    schedule_name: '员工日报周度运营',
    description: '聚焦提交率、补交与风险信号，让团队每周的进展与阻力清晰可见。',
    widgets: [
      widget('submitted', '本周已提交', 'weekly_submitted_count', 'number', '本周应交在职员工已提交的日报人次。'),
      widget('unsubmitted', '本周未提交', 'weekly_unsubmitted_count', 'number', '应交人次减去已提交人次。'),
      widget('risk-items', '有效风险条目', 'weekly_risk_item_count', 'number', '剔除占位词后的有效风险记录条数。'),
      widget('reporters', '有日报员工', 'weekly_reporting_employee_count', 'number', '本周至少提交一篇日报的在职员工数。'),
      widget('submission-trend', '周提交率走势', 'weekly_submission_rate', 'line', '周已提交人次 / 周应交人次。'),
      widget('supplement-bars', '周补交日报', 'weekly_supplement_count', 'bar', '提交时间晚于日报所属日期的已提交日报。'),
      widget('wow-table', '提交率周环比', 'weekly_submission_rate_wow', 'table', '本周提交率与上周提交率之差，单位为百分点。'),
    ],
  },
  {
    id: 11,
    report_type: 'complaint_weekly',
    title: '投诉服务质效周报',
    schedule_name: '投诉服务质效周报',
    description: '追踪投诉增量、处理时效与未决风险，用同一套服务口径推动闭环改进。',
    widgets: [
      widget('total', '本周投诉量', 'complaint_total', 'number', '按创建时间归属自然周的投诉工单。'),
      widget('mom', '投诉量环比', 'complaint_mom_change_rate', 'number', '相对紧邻上一周的变化百分比。'),
      widget('avg-hours', '平均处理时长', 'complaint_avg_resolution_hours', 'number', '已解决与已关闭投诉的处理平均小时数。'),
      widget('satisfaction', '平均满意度', 'complaint_satisfaction_avg', 'number', '仅统计非空的满意度评分。'),
      widget('open-trend', '未决存量走势', 'complaint_open_count', 'line', '截至每周结束仍处于待处理或处理中的投诉存量。'),
      widget('overdue-ring', '未决投诉超时率', 'complaint_overdue_open_rate', 'pie', '期末未决且创建已超过 72 小时的占比。'),
      widget('median-bars', '处理时长中位数', 'complaint_median_resolution_hours', 'bar', '已解决或已关闭投诉的处理时长中位数。'),
      widget('closed-table', '本周已关闭投诉', 'complaint_closed_count', 'table', '本周内新增且当前已关闭的投诉。'),
    ],
  },
  {
    id: 12,
    report_type: 'psych_weekly',
    title: '学生心理关怀周报',
    schedule_name: '学生心理关怀周报',
    description: '聚合观察情绪、压力与支持信号；仅作关怀参考，不构成临床诊断，不展示个体名单。',
    widgets: [
      widget('checkins', '本周情绪打卡', 'psych_checkin_count', 'number', '本周内产生的情绪记录条数。'),
      widget('avg-score', '平均情绪评分', 'psych_avg_emotion_score', 'number', '本周打卡记录的情绪评分均值。'),
      widget('low-mood', '低情绪标签记录', 'psych_low_mood_tag_count', 'number', '焦虑、低落或疲惫标签的打卡记录数。'),
      widget('high-open', '高风险未闭环预警', 'psych_high_open_alert_count', 'number', '本周新增、高风险且尚未闭环的预警数。'),
      widget('students-trend', '周打卡学生走势', 'psych_checkin_student_count', 'line', '本周有情绪记录的去重学生数。'),
      widget('alert-bars', '周新增预警走势', 'psych_alert_count', 'bar', '按自然周统计的新增心理预警条数。'),
      widget('profile-table', '当前高风险画像人数', 'psych_high_risk_profile_count', 'table', '当前画像快照人数，仅作群体趋势参考。'),
    ],
  },
]);

const ALL_METRICS = Object.freeze(
  Object.entries(METRIC_ROWS).flatMap(([type, rows]) =>
    rows.map(([key, label, unit]) => ({ report_type: type, metric_key: key, label, unit })),
  ),
);

function registrySpec(metric) {
  return {
    ...metric,
    description: `${metric.label}的答辩演示字段，由前端按随机种子生成，不查询业务数据库。`,
    formula: `演示口径：${metric.label}（前端随机生成）`,
    source_tables: SOURCES[metric.report_type],
    params: ['report_date'],
    value_mode: metric.metric_key === 'complaint_median_resolution_hours' ? 'median' : 'scalar',
    sql_template: `-- ${DEMO_STAMP}：不执行 SQL\n-- 前端按报告类型、观察日与随机种子生成 ${metric.metric_key}`,
  };
}

function generateValues(type, seed, date) {
  const random = randomFrom(hashSeed(`${seed}|${type}|${date}`));
  const between = (min, max) => random() * (max - min) + min;
  const int = (min, max) => Math.floor(between(min, max + 1));

  if (type === 'customer_ops') {
    const total = int(146, 268);
    const previous = int(118, 230);
    const intent = Math.round(total * between(0.38, 0.58));
    const signed = Math.max(6, Math.round(total * between(0.085, 0.16)));
    const lost = Math.max(4, Math.round(total * between(0.055, 0.12)));
    const potential = Math.round(total * between(0.52, 0.78));
    return {
      customer_total_leads: total,
      customer_previous_leads: previous,
      customer_new_leads_mom_rate: rounded(((total - previous) / previous) * 100, 2),
      customer_intent_leads: intent,
      customer_signed_leads: signed,
      customer_lost_leads: lost,
      customer_lead_conversion_rate: rounded((signed / total) * 100, 2),
      customer_churn_rate: rounded((lost / total) * 100, 2),
      customer_avg_conversion_days: rounded(between(26, 54), 2),
      customer_follow_up_count: Math.round(total * between(1.9, 3.1)),
      customer_potential_profile_count: potential,
      customer_high_intent_profile_count: Math.round(potential * between(0.28, 0.46)),
    };
  }
  if (type === 'weekly_summary') {
    const due = int(136, 248);
    const submitted = Math.round(due * between(0.83, 0.965));
    const rate = rounded((submitted / due) * 100, 2);
    const previousRate = rounded(between(80, 94), 2);
    const previousDue = int(132, 242);
    return {
      weekly_due_count: due,
      weekly_submitted_count: submitted,
      weekly_unsubmitted_count: due - submitted,
      weekly_submission_rate: rate,
      weekly_supplement_count: int(3, 18),
      weekly_reporting_employee_count: Math.round((due / 5) * between(0.88, 0.99)),
      weekly_risk_item_count: int(8, 32),
      weekly_previous_submitted_count: Math.round((previousDue * previousRate) / 100),
      weekly_previous_submission_rate: previousRate,
      weekly_submission_rate_wow: rounded(rate - previousRate, 2),
    };
  }
  if (type === 'complaint_weekly') {
    const total = int(16, 48);
    const previous = int(14, 44);
    const resolved = Math.round(total * between(0.42, 0.62));
    const closed = Math.round(total * between(0.14, 0.28));
    const rest = Math.max(0, total - resolved - closed);
    const processing = Math.round(rest * between(0.45, 0.75));
    const pending = Math.max(0, rest - processing);
    const open = processing + pending + int(3, 12);
    const overdue = clamp(Math.round(open * between(0.10, 0.35)), 0, open);
    const average = rounded(between(13, 38), 1);
    return {
      complaint_total: total,
      complaint_previous_total: previous,
      complaint_mom_change_rate: rounded(((total - previous) / previous) * 100, 2),
      complaint_pending_count: pending,
      complaint_processing_count: processing,
      complaint_resolved_count: resolved,
      complaint_closed_count: closed,
      complaint_avg_resolution_hours: average,
      complaint_median_resolution_hours: rounded(average * between(0.68, 0.9), 1),
      complaint_satisfaction_avg: rounded(between(4.1, 4.9), 2),
      complaint_overdue_open_count: overdue,
      complaint_open_count: open,
      complaint_overdue_open_rate: rounded((overdue / open) * 100, 2),
    };
  }
  if (type === 'psych_weekly') {
    const checkins = int(24, 86);
    const average = rounded(between(61, 83), 1);
    const alerts = int(2, 11);
    const high = Math.min(alerts, Math.max(1, Math.round(alerts * between(0.2, 0.5))));
    return {
      psych_checkin_count: checkins,
      psych_checkin_student_count: Math.round(checkins * between(0.55, 0.9)),
      psych_avg_emotion_score: average,
      psych_previous_avg_emotion_score: rounded(clamp(average + between(-5.5, 4.8), 55, 86), 1),
      psych_low_mood_tag_count: Math.round(checkins * between(0.18, 0.42)),
      psych_alert_count: alerts,
      psych_open_alert_count: Math.round(alerts * between(0.35, 0.8)),
      psych_high_alert_count: high,
      psych_high_open_alert_count: Math.min(high, Math.max(0, Math.round(high * between(0.35, 0.8)))),
      psych_high_risk_profile_count: int(5, 16),
    };
  }
  if (type === 'daily_summary') {
    const due = int(48, 72);
    const submitted = Math.round(due * between(0.86, 0.97));
    return {
      daily_due_count: due,
      daily_submitted_count: submitted,
      daily_submission_rate: rounded((submitted / due) * 100, 2),
      daily_risk_item_count: int(2, 11),
      daily_supplement_count: int(1, 7),
    };
  }
  return {};
}

function parseDate(value) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(value || ''));
  if (!match) return new Date(Date.UTC(2026, 10, 18));
  return new Date(Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3])));
}

function isoDate(date) {
  return date.toISOString().slice(0, 10);
}

function addDays(date, days) {
  const next = new Date(date.getTime());
  next.setUTCDate(next.getUTCDate() + days);
  return next;
}

function periodFor(type, reportDate) {
  const date = parseDate(reportDate);
  const value = isoDate(date);
  if (type === 'customer_ops') {
    const year = date.getUTCFullYear();
    const month = date.getUTCMonth();
    const start = new Date(Date.UTC(year, month, 1));
    const end = new Date(Date.UTC(year, month + 1, 0));
    const prevStart = new Date(Date.UTC(year, month - 1, 1));
    const prevEnd = new Date(Date.UTC(year, month, 0));
    return {
      report_type: type,
      report_date: value,
      window_type: 'natural_month',
      start_date: isoDate(start),
      end_date: isoDate(end),
      start_at: `${isoDate(start)} 00:00:00`,
      end_at: `${isoDate(addDays(end, 1))} 00:00:00`,
      prev_start_date: isoDate(prevStart),
      prev_end_date: isoDate(prevEnd),
      comparison: { start_at: `${isoDate(prevStart)} 00:00:00`, end_at: `${isoDate(addDays(prevEnd, 1))} 00:00:00` },
    };
  }
  const mondayOffset = (date.getUTCDay() + 6) % 7;
  const start = addDays(date, -mondayOffset);
  const end = addDays(start, 6);
  const prevStart = addDays(start, -7);
  const prevEnd = addDays(start, -1);
  return {
    report_type: type,
    report_date: value,
    window_type: 'natural_week',
    start_date: isoDate(start),
    end_date: isoDate(end),
    start_at: `${isoDate(start)} 00:00:00`,
    end_at: `${isoDate(addDays(end, 1))} 00:00:00`,
    prev_start_date: isoDate(prevStart),
    prev_end_date: isoDate(prevEnd),
    comparison: { start_at: `${isoDate(prevStart)} 00:00:00`, end_at: `${isoDate(addDays(prevEnd, 1))} 00:00:00` },
  };
}

const METRIC_INDEX = new Map(ALL_METRICS.map((metric) => [`${metric.report_type}:${metric.metric_key}`, metric]));
const DASHBOARD_INDEX = new Map(DASHBOARD_SPECS.map((dashboard) => [dashboard.id, dashboard]));

function configOf(dashboard) {
  return {
    title: dashboard.title,
    description: dashboard.description,
    report_type: dashboard.report_type,
    widgets: dashboard.widgets,
    filters: ['report_date'],
    refresh_interval_seconds: 300,
    schema_version: SCHEMA_DASHBOARD,
    registry_schema_version: SCHEMA_METRICS,
  };
}

export function demoWorkspace() {
  return {
    actors: [
      { id: 1, real_name: '系统管理员', department: '总经办', role_code: 'admin', role_name: '系统管理员' },
      { id: 2, real_name: '张经理', department: '国际留学与市场销售部', role_code: 'manager', role_name: '部门经理' },
      { id: 8, real_name: '冯经理', department: '智能报告与数据组', role_code: 'manager', role_name: '部门经理' },
    ],
    report_types: ['customer_ops', 'weekly_summary', 'complaint_weekly', 'psych_weekly'],
    chart_types: ['number', 'line', 'bar', 'pie', 'table'],
    max_widgets: 24,
    ai_summary_available: false,
    auth_note: '当前为答辩演示模式，不要求真实登录，也不调用真实模型。',
  };
}

export function demoRegistry() {
  const metrics = ALL_METRICS.map(registrySpec);
  return { schema_version: SCHEMA_METRICS, total: metrics.length, metrics };
}

export function demoDashboards(seed = defaultSeed()) {
  return {
    items: DASHBOARD_SPECS.map((dashboard) => ({
      id: dashboard.id,
      report_type: dashboard.report_type,
      schedule_name: dashboard.schedule_name,
      config_kind: 'dashboard',
      dashboard_config: configOf(dashboard),
      create_time: '2026-12-01 09:00:00',
      update_time: '2026-12-20 09:10:00',
    })),
    total: DASHBOARD_SPECS.length,
    page: 1,
    page_size: 100,
    pages: 1,
    viewer: { id: 1, real_name: '系统管理员', department: '总经办', role_code: 'admin' },
    demo: true,
    demo_seed: seed,
  };
}

function evaluatedMetric(type, date, metric, widgetInfo = null, seed = defaultSeed()) {
  const values = generateValues(type, seed, date);
  const period = periodFor(type, date);
  return {
    ...registrySpec(metric),
    value: values[metric.metric_key] ?? null,
    time_range: { start: period.start_date, end: period.end_date, window_type: period.window_type },
    ...(widgetInfo ? { widget_id: widgetInfo.widget_id, chart_type: widgetInfo.chart_type } : {}),
  };
}

export function demoDashboardData(dashboardId, reportDate, seed = defaultSeed()) {
  const dashboard = DASHBOARD_INDEX.get(Number(dashboardId));
  if (!dashboard) return null;
  const date = String(reportDate || '2026-11-18');
  const period = periodFor(dashboard.report_type, date);
  const metrics = dashboard.widgets.map((item) => {
    const meta = METRIC_INDEX.get(`${dashboard.report_type}:${item.metric_key}`);
    return {
      ...evaluatedMetric(dashboard.report_type, date, meta, item, seed),
      description: item.description,
    };
  });
  return {
    dashboard: { id: dashboard.id, ...configOf(dashboard) },
    report_date: date,
    period,
    metrics,
    refreshed_at: new Date().toISOString(),
    demo: true,
    demo_seed: seed,
  };
}

export function demoMetricSeriesPoint(reportType, reportDate, metricKey, seed = defaultSeed()) {
  const meta = METRIC_INDEX.get(`${reportType}:${metricKey}`);
  if (!meta) return null;
  const date = String(reportDate || '2026-11-18');
  return {
    registry_schema_version: SCHEMA_METRICS,
    report_type: reportType,
    report_date: date,
    period: periodFor(reportType, date),
    metrics: [evaluatedMetric(reportType, date, meta, null, seed)],
    demo: true,
  };
}

function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function localTimestamp(date) {
  const pad = (value) => String(value).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
}

function textReport(report, seed) {
  const date = report.period_end || report.period_start;
  const type = report.report_type;
  const values = generateValues(type, `${seed}|report|${report.id}`, date);
  const label = REPORT_LABELS[type] || '智能报告';
  let summary = '';
  let cards = [];
  let findings = [];
  let suggestions = [];
  let rows = [];
  if (type === 'customer_ops') {
    const direction = values.customer_new_leads_mom_rate >= 0 ? '增长' : '回落';
    summary = `本月新增线索 ${values.customer_total_leads} 条，环比${direction} ${Math.abs(values.customer_new_leads_mom_rate)}%；其中有效意向 ${values.customer_intent_leads} 条，已签约 ${values.customer_signed_leads} 条，线索签约转化率 ${values.customer_lead_conversion_rate}%。整体获客保持活跃，后续应把跟进资源优先投向高意向、近期有明确入学计划的学生。`;
    cards = [['新增线索', values.customer_total_leads, '条'], ['有效意向', values.customer_intent_leads, '条'], ['新增签约', values.customer_signed_leads, '条'], ['签约转化率', values.customer_lead_conversion_rate, '%']];
    findings = [`新增线索环比${direction} ${Math.abs(values.customer_new_leads_mom_rate)}%，较上月${direction}。`, `本月跟进记录 ${values.customer_follow_up_count} 次，平均每条新增线索对应约 ${rounded(values.customer_follow_up_count / values.customer_total_leads, 1)} 次跟进。`, `新增潜客画像 ${values.customer_potential_profile_count} 份，其中高意向 ${values.customer_high_intent_profile_count} 份。`];
    suggestions = ['对高意向但未签约的线索安排一对一复盘，确认决策卡点。', '关注平均签约转化时长，持续优化从留资到定校的关键环节。'];
    rows = [['新增线索总数', `${values.customer_total_leads} 条`], ['新增有效意向线索', `${values.customer_intent_leads} 条`], ['新增签约线索', `${values.customer_signed_leads} 条`], ['新增流失线索', `${values.customer_lost_leads} 条`], ['平均签约转化时长', `${values.customer_avg_conversion_days} 天`], ['本月跟进记录', `${values.customer_follow_up_count} 次`]];
  } else if (type === 'weekly_summary') {
    const up = values.weekly_submission_rate_wow >= 0;
    summary = `本周应交日报 ${values.weekly_due_count} 人次，已提交 ${values.weekly_submitted_count} 人次，周提交率 ${values.weekly_submission_rate}%，较上周${up ? '提升' : '下降'} ${Math.abs(values.weekly_submission_rate_wow)} 个百分点。共有 ${values.weekly_reporting_employee_count} 名员工提交了日报，补交 ${values.weekly_supplement_count} 人次，识别有效风险 ${values.weekly_risk_item_count} 条。`;
    cards = [['已提交日报', values.weekly_submitted_count, '人次'], ['未提交日报', values.weekly_unsubmitted_count, '人次'], ['周提交率', values.weekly_submission_rate, '%'], ['有效风险', values.weekly_risk_item_count, '条']];
    findings = [`周提交率 ${values.weekly_submission_rate}%，${up ? '高于' : '低于'}上周 ${Math.abs(values.weekly_submission_rate_wow)} 个百分点。`, `本周补交 ${values.weekly_supplement_count} 人次，建议关注补交集中的团队。`, `有效风险条目 ${values.weekly_risk_item_count} 条，需按紧急程度跟进闭环。`];
    suggestions = ['对连续两周迟交或未交日报的员工开展提醒与支持。', '将日报中的风险事项转成可跟踪的责任人与完成时限。'];
    rows = [['周应交日报数', `${values.weekly_due_count} 人次`], ['周已提交日报数', `${values.weekly_submitted_count} 人次`], ['周补交日报数', `${values.weekly_supplement_count} 人次`], ['周有日报员工数', `${values.weekly_reporting_employee_count} 人`], ['上周提交率', `${values.weekly_previous_submission_rate}%`], ['提交率周环比变化', `${values.weekly_submission_rate_wow} 个百分点`]];
  } else if (type === 'complaint_weekly') {
    const up = values.complaint_mom_change_rate > 0;
    summary = `本周新增投诉 ${values.complaint_total} 件，环比${up ? '上升' : '下降'} ${Math.abs(values.complaint_mom_change_rate)}%；已解决 ${values.complaint_resolved_count} 件、已关闭 ${values.complaint_closed_count} 件，平均处理时长 ${values.complaint_avg_resolution_hours} 小时，平均满意度 ${values.complaint_satisfaction_avg} 分。期末仍有 ${values.complaint_open_count} 件未决，其中超时未决 ${values.complaint_overdue_open_count} 件。`;
    cards = [['本周投诉量', values.complaint_total, '件'], ['已解决投诉', values.complaint_resolved_count, '件'], ['平均处理时长', values.complaint_avg_resolution_hours, '小时'], ['平均满意度', values.complaint_satisfaction_avg, '分']];
    findings = [`本周投诉量环比${up ? '上升' : '下降'} ${Math.abs(values.complaint_mom_change_rate)}%。`, `未决投诉超时率 ${values.complaint_overdue_open_rate}%，期末超时未决 ${values.complaint_overdue_open_count} 件。`, `处理时长中位数 ${values.complaint_median_resolution_hours} 小时，平均满意度 ${values.complaint_satisfaction_avg} 分。`];
    suggestions = ['优先复盘超过 72 小时仍未关闭的工单，明确责任人与预计完成时间。', '针对高频投诉类型同步更新答复口径与服务流程。'];
    rows = [['本周投诉量', `${values.complaint_total} 件`], ['待处理投诉', `${values.complaint_pending_count} 件`], ['处理中投诉', `${values.complaint_processing_count} 件`], ['已关闭投诉', `${values.complaint_closed_count} 件`], ['期末未决投诉存量', `${values.complaint_open_count} 件`], ['处理时长中位数', `${values.complaint_median_resolution_hours} 小时`]];
  } else if (type === 'psych_weekly') {
    const up = values.psych_avg_emotion_score >= values.psych_previous_avg_emotion_score;
    summary = `本周产生情绪打卡记录 ${values.psych_checkin_count} 条，覆盖 ${values.psych_checkin_student_count} 名学生；平均情绪评分 ${values.psych_avg_emotion_score} 分，较上周${up ? '有所回升' : '略有回落'}。焦虑、低落或疲惫标签记录 ${values.psych_low_mood_tag_count} 条，周新增预警 ${values.psych_alert_count} 条，其中高风险未闭环预警 ${values.psych_high_open_alert_count} 条。本报告仅作群体关怀参考，不构成临床诊断。`;
    cards = [['情绪打卡记录', values.psych_checkin_count, '条'], ['平均情绪评分', values.psych_avg_emotion_score, '分'], ['周新增预警', values.psych_alert_count, '条'], ['高风险未闭环', values.psych_high_open_alert_count, '条']];
    findings = [`平均情绪评分 ${values.psych_avg_emotion_score} 分，上周为 ${values.psych_previous_avg_emotion_score} 分。`, `低情绪标签记录 ${values.psych_low_mood_tag_count} 条，建议结合近期学业与生活事件持续观察。`, `当前高风险画像人数 ${values.psych_high_risk_profile_count} 人，仅展示群体趋势，不展示个体名单。`];
    suggestions = ['对高风险未闭环预警及时安排关怀访谈，并记录后续支持进展。', '在考试周前后增加情绪自助资源与朋辈支持活动，注意保护学生隐私。'];
    rows = [['周情绪打卡记录数', `${values.psych_checkin_count} 条`], ['周打卡去重学生数', `${values.psych_checkin_student_count} 人`], ['上周平均情绪评分', `${values.psych_previous_avg_emotion_score} 分`], ['周新增未闭环预警', `${values.psych_open_alert_count} 条`], ['周新增高风险预警', `${values.psych_high_alert_count} 条`], ['当前高风险画像人数', `${values.psych_high_risk_profile_count} 人`]];
  } else {
    summary = `本周期应交员工日报 ${values.daily_due_count} 份，已提交 ${values.daily_submitted_count} 份，提交率 ${values.daily_submission_rate}%。其中补交 ${values.daily_supplement_count} 份，识别有效风险与协调事项 ${values.daily_risk_item_count} 条。整体提交情况稳定，建议持续跟进未按时提交人员及需要跨部门协调的事项。`;
    cards = [['应交日报', values.daily_due_count, '份'], ['已提交日报', values.daily_submitted_count, '份'], ['提交率', values.daily_submission_rate, '%'], ['有效风险', values.daily_risk_item_count, '条']];
    findings = [`日报提交率 ${values.daily_submission_rate}%，整体保持稳定。`, `补交日报 ${values.daily_supplement_count} 份，建议关注迟交原因。`, `识别有效风险与协调事项 ${values.daily_risk_item_count} 条，已纳入待跟进清单。`];
    suggestions = ['保持每日提交提醒，对连续迟交的情况及时沟通。', '将跨部门协调事项拆分为具体行动项并指定负责人。'];
    rows = [['应交日报数', `${values.daily_due_count} 份`], ['已提交日报数', `${values.daily_submitted_count} 份`], ['周提交率', `${values.daily_submission_rate}%`], ['补交日报数', `${values.daily_supplement_count} 份`], ['有效风险条数', `${values.daily_risk_item_count} 条`]];
  }
  return { label, summary, cards, findings, suggestions, rows, content: { summary, highlights: findings, suggestions, demo: true } };
}

function reportHtml(report, text) {
  const period = report.period_start === report.period_end ? report.period_start : `${report.period_start} 至 ${report.period_end}`;
  const cards = text.cards.map(([name, value, unit]) => `<div class="kpi"><span>${escapeHtml(name)}</span><strong>${escapeHtml(value)}<small>${escapeHtml(unit)}</small></strong></div>`).join('');
  const list = (items) => items.map((item) => `<li>${escapeHtml(item)}</li>`).join('');
  const rows = text.rows.map(([name, value]) => `<tr><th scope="row">${escapeHtml(name)}</th><td>${escapeHtml(value)}</td></tr>`).join('');
  return `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${escapeHtml(text.label)} · ${DEMO_STAMP}</title><style>
*{box-sizing:border-box}body{margin:0;background:#f4f1e8;color:#193d34;font-family:"Microsoft YaHei","PingFang SC","Noto Sans SC",sans-serif;line-height:1.65}.page{max-width:1040px;margin:0 auto;padding:26px 28px 30px;background:#fffdf8}.top{display:flex;flex-wrap:wrap;justify-content:space-between;gap:14px;align-items:flex-start;border-bottom:2px solid #174b3e;padding-bottom:15px}.eyebrow{margin:0 0 4px;color:#a35635;font-size:11px;letter-spacing:.12em;font-weight:700}.top h1{margin:0;font-size:26px;line-height:1.3;letter-spacing:.01em}.meta{margin:6px 0 0;color:#5f756c;font-size:12px}.stamp{display:inline-block;padding:5px 10px;border:1px solid #e6bda8;border-radius:999px;background:#fcece3;color:#a64d2e;font-size:12px;font-weight:700;white-space:nowrap}.summary{margin:18px 0 0;padding:14px 17px;border-left:4px solid #c28a58;background:#f8f3e9;border-radius:0 9px 9px 0;font-size:14px}.summary strong{display:block;margin-bottom:3px;font-size:12px;color:#a35635;letter-spacing:.08em}.kpis{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:11px;margin-top:16px}.kpi{padding:13px 15px;border:1px solid #e3dfd2;border-radius:11px;background:#faf9f3}.kpi span{display:block;color:#61766d;font-size:12px}.kpi strong{display:block;margin-top:2px;font-size:25px;line-height:1.25;color:#174b3e;font-variant-numeric:tabular-nums}.kpi small{margin-left:4px;font-size:12px;font-weight:500;color:#688078}.cols{display:grid;grid-template-columns:1.1fr .9fr;gap:22px;margin-top:18px}.section h2{margin:0 0 8px;font-size:15px;color:#174b3e}.section ul{margin:0;padding-left:18px;font-size:13px;color:#314f46}.section li{margin:5px 0}.section p{margin:0;font-size:13px;color:#526b62}.table-wrap{margin-top:18px;border:1px solid #e1dccf;border-radius:10px;overflow:hidden;background:#fff}.table-title{padding:9px 13px;background:#eef4ef;color:#174b3e;font-weight:700;font-size:13px}table{width:100%;border-collapse:collapse;font-size:13px}th,td{padding:8px 13px;text-align:left;border-bottom:1px solid #eeeadd}tr:last-child th,tr:last-child td{border-bottom:0}th{font-weight:500;color:#526b62}td{text-align:right;font-weight:700;color:#174b3e;font-variant-numeric:tabular-nums}td:first-child{text-align:left}.foot{margin-top:16px;padding-top:11px;border-top:1px solid #e6e1d5;color:#788a82;font-size:11px}.foot strong{color:#a35635}@media(max-width:620px){.page{padding:19px 16px 22px}.top h1{font-size:22px}.kpis{grid-template-columns:repeat(2,minmax(0,1fr))}.cols{grid-template-columns:1fr;gap:16px}.summary{font-size:13px}}
</style></head><body><article class="page"><header class="top"><div><p class="eyebrow">智能报告工作台 · 专业报告预览</p><h1>${escapeHtml(text.label)}</h1><p class="meta">${escapeHtml(report.report_title)}　|　统计周期：${escapeHtml(period)}　|　版本：${report.is_formal ? `正式 v${report.version_no}` : '演示草稿'}　|　编号 #${report.id}</p></div><span class="stamp">${DEMO_STAMP}</span></header><div class="summary"><strong>报告摘要</strong>${escapeHtml(text.summary)}</div><div class="kpis">${cards}</div><div class="cols"><section class="section"><h2>重点发现</h2><ul>${list(text.findings)}</ul></section><section class="section"><h2>跟进建议</h2><p>${escapeHtml(text.suggestions[0])}</p><p style="margin-top:6px">${escapeHtml(text.suggestions[1])}</p></section></div><div class="table-wrap"><div class="table-title">关键指标明细</div><table><tbody>${rows}</tbody></table></div><footer class="foot"><strong>答辩演示数据</strong>：本报告正文、指标值和跟进建议均由浏览器按随机种子生成，仅用于展示页面效果，不查询业务数据库，也不构成真实经营结论或学生心理诊断。</footer></article></body></html>`;
}

const REPORT_PLAN = Object.freeze([
  ['daily_summary', 'formal', 0],
  ['complaint_weekly', 'draft', 0],
  ['psych_weekly', 'draft', 1],
  ['weekly_summary', 'failed', 2],
  ['customer_ops', 'draft', 2],
  ['daily_summary', 'draft', 3],
  ['weekly_summary', 'generating', 3],
  ['complaint_weekly', 'formal', 4],
  ['customer_ops', 'formal', 5],
  ['psych_weekly', 'formal', 5],
  ['daily_summary', 'draft', 6],
  ['weekly_summary', 'draft', 6],
  ['customer_ops', 'formal_history', 7],
  ['complaint_weekly', 'draft', 8],
  ['daily_summary', 'formal_history', 8],
  ['psych_weekly', 'failed', 9],
  ['weekly_summary', 'formal', 10],
  ['daily_summary', 'draft', 10],
  ['customer_ops', 'draft', 11],
  ['complaint_weekly', 'formal_history', 12],
  ['daily_summary', 'formal_history', 12],
  ['psych_weekly', 'draft', 13],
  ['weekly_summary', 'draft', 14],
  ['daily_summary', 'draft', 15],
  ['customer_ops', 'formal_history', 16],
  ['complaint_weekly', 'draft', 17],
  ['daily_summary', 'draft', 18],
  ['weekly_summary', 'formal_history', 19],
  ['psych_weekly', 'formal_history', 20],
  ['daily_summary', 'draft', 21],
  ['customer_ops', 'draft', 22],
  ['complaint_weekly', 'failed', 23],
  ['weekly_summary', 'draft', 24],
  ['daily_summary', 'formal_history', 25],
  ['psych_weekly', 'draft', 26],
  ['customer_ops', 'formal_history', 28],
  ['complaint_weekly', 'formal_history', 30],
  ['weekly_summary', 'formal_history', 32],
]);

const TITLE_NOTES = Object.freeze({
  daily_summary: ['晨间工作汇总', '教学与顾问日报', '本周工作日摘要'],
  weekly_summary: ['教学团队周报', '顾问团队周报', '运营支持周报'],
  customer_ops: ['冬季招新专题', '区域线索经营', '转化效能观察'],
  complaint_weekly: ['服务闭环追踪', '申请季服务质量', '学生体验复盘'],
  psych_weekly: ['期末关怀观察', '考试月支持简报', '新生适应观察'],
});

const FAILURE_REASONS = Object.freeze([
  '演示异常：指标计算等待上游响应超时，本次未生成报告正文。',
  '演示异常：聚合结果校验未通过，本次未生成可发布的版本。',
  '演示异常：模拟任务执行中断，可重新生成一份草稿。',
]);

function reportDateFromAnchor(offset) {
  return isoDate(addDays(new Date(Date.UTC(2026, 11, 20)), -offset));
}

export function createDemoReportStore(seed = defaultSeed()) {
  const rows = [];
  let scheduleRows = null;
  let nextId = REPORT_PLAN.length + 70;
  const random = randomFrom(hashSeed(`${seed}|demo-reports`));
  for (const [index, [type, stage, offset]] of REPORT_PLAN.entries()) {
    const likelyId = nextId - 1 - index;
    const reportDate = reportDateFromAnchor(offset);
    const period = periodFor(type, reportDate);
    const notes = TITLE_NOTES[type] || ['业务回顾'];
    const note = notes[Math.floor(random() * notes.length)];
    const title = type === 'daily_summary'
      ? `${REPORT_LABELS[type]} · ${reportDate}`
      : `${REPORT_LABELS[type]} · ${note}`;
    const formal = stage === 'formal' || stage === 'formal_history';
    const version = stage === 'formal' ? Math.floor(random() * 4) + 3 : stage === 'formal_history' ? Math.floor(random() * 3) + 1 : 1;
    const status = stage === 'failed' ? 'failed' : stage === 'generating' ? 'generating' : 'completed';
    const report = {
      id: likelyId,
      report_type: type,
      report_title: title,
      report_content: null,
      report_html: '',
      period_start: period.start_date,
      period_end: period.end_date,
      generated_by: '系统管理员（演示）',
      status,
      error_message: stage === 'failed' ? FAILURE_REASONS[index % FAILURE_REASONS.length] : null,
      sql_stats: null,
      version_no: version,
      is_formal: formal ? 1 : 0,
      is_current: stage === 'formal' ? 1 : 0,
      source_report_id: null,
      trigger_source: index % 3 === 0 ? 'manual' : 'schedule',
      schedule_id: null,
      template_config: null,
      department_scope: '全公司',
      confirmed_by: stage === 'formal' ? 1 : null,
      confirmed_at: stage === 'formal' ? `${reportDate} 18:05:00` : null,
      notification_status: stage === 'formal' ? 'sent' : null,
      notification_error: null,
      create_time: `${reportDate} ${String(9 + (index % 8)).padStart(2, '0')}:${String((index * 7 + 8) % 60).padStart(2, '0')}:00`,
      sql_caliber: {
        scope: `${DEMO_STAMP} · 随机生成，不查询数据库`,
        source_tables: [],
        notes: [DEMO_NOTICE, '统计周期按自然周或自然月展示，仅用于呈现报告版式和阅读体验。'],
        formulas: [],
      },
      stage,
      permissions: { can_view: true, can_export: formal, can_confirm: stage === 'draft', can_rerun: stage === 'draft' || formal || stage === 'failed' },
      demo: true,
    };
    if (status === 'completed') {
      const text = textReport(report, seed);
      report.report_content = text.content;
      report.report_html = reportHtml(report, text);
    }
    rows.push(report);
  }
  const clone = (value) => JSON.parse(JSON.stringify(value));
  const find = (id) => rows.find((report) => report.id === Number(id));
  const now = () => localTimestamp(new Date());
  const makeId = () => {
    nextId += 1;
    return nextId;
  };
  const demoteCurrent = (type, exceptId) => {
    for (const report of rows) {
      if (report.report_type === type && report.id !== exceptId && report.stage === 'formal' && Number(report.is_current) === 1) {
        report.stage = 'formal_history';
        report.is_current = 0;
      }
    }
  };
  const nextVersion = (type) => Math.max(0, ...rows.filter((report) => report.report_type === type && Number(report.is_formal) === 1).map((report) => Number(report.version_no) || 0)) + 1;

  return {
    listReports(query = '') {
      const params = new URLSearchParams(query);
      const pageSize = Math.max(1, Number(params.get('page_size')) || 10);
      const requestedPage = Math.max(1, Number(params.get('page')) || 1);
      let selected = [...rows];
      if (params.get('is_formal') === '1') selected = selected.filter((report) => Number(report.is_formal) === 1 && (params.get('is_current') !== '1' || Number(report.is_current) === 1));
      else if (params.get('is_formal') === '0') selected = selected.filter((report) => Number(report.is_formal) === 0);
      if (params.get('status')) selected = selected.filter((report) => report.status === params.get('status'));
      selected.sort((left, right) => String(right.create_time).localeCompare(String(left.create_time)));
      const total = selected.length;
      const pages = Math.ceil(total / pageSize);
      const page = Math.min(requestedPage, Math.max(pages, 1));
      return clone({ items: selected.slice((page - 1) * pageSize, page * pageSize), total, page, page_size: pageSize, pages, demo: true });
    },
    getReport(id) {
      const report = find(id);
      if (!report) throw new Error('演示报告不存在，请返回列表重新选择。');
      return clone(report);
    },
    confirmReport(id) {
      const report = find(id);
      if (!report) throw new Error('演示报告不存在，请返回列表重新选择。');
      if (report.stage !== 'draft' || report.status !== 'completed') throw new Error('只有已完成的演示草稿可以模拟确认。');
      demoteCurrent(report.report_type, report.id);
      report.stage = 'formal';
      report.status = 'completed';
      report.is_formal = 1;
      report.is_current = 1;
      report.version_no = nextVersion(report.report_type);
      report.confirmed_by = 1;
      report.confirmed_at = now();
      report.update_time = now();
      report.permissions = { can_view: true, can_export: true, can_confirm: false, can_rerun: true };
      return clone(report);
    },
    rerunReport(id) {
      const original = find(id);
      if (!original) throw new Error('演示报告不存在，请返回列表重新选择。');
      const newId = makeId();
      const reportDate = original.period_end || '2026-12-20';
      const period = periodFor(original.report_type, reportDate);
      const report = {
        ...clone(original),
        id: newId,
        report_title: `${REPORT_LABELS[original.report_type] || '智能报告'} · 重新生成草稿 #${newId}`,
        status: 'completed',
        error_message: null,
        version_no: 1,
        is_formal: 0,
        is_current: 0,
        source_report_id: original.id,
        trigger_source: 'manual_rerun_demo',
        confirmed_by: null,
        confirmed_at: null,
        notification_status: null,
        create_time: now(),
        update_time: now(),
        period_start: period.start_date,
        period_end: period.end_date,
        stage: 'draft',
        permissions: { can_view: true, can_export: false, can_confirm: true, can_rerun: true },
        demo: true,
      };
      const text = textReport(report, `${seed}|rerun|${newId}`);
      report.report_content = text.content;
      report.report_html = reportHtml(report, text);
      rows.unshift(report);
      return clone(report);
    },
    generateAiDraft({ report_type: type, report_date: reportDate, outcome = 'approved' } = {}) {
      if (!['customer_ops', 'daily_summary', 'weekly_summary', 'complaint_weekly'].includes(type)) {
        const error = new Error('当前仅支持四类通用报告的 AI 草稿。');
        error.code = 4001;
        error.data = { draft_saved: false };
        throw error;
      }
      const dateText = String(reportDate || '');
      const parsedDate = new Date(`${dateText}T00:00:00Z`);
      if (!/^\d{4}-\d{2}-\d{2}$/.test(dateText) || Number.isNaN(parsedDate.getTime()) || isoDate(parsedDate) !== dateText) {
        const error = new Error('请填写有效的观察日。');
        error.code = 4001;
        error.data = { draft_saved: false };
        throw error;
      }
      const newId = makeId();
      const runTime = now();
      const period = periodFor(type, reportDate);
      const workflowRunId = `demo-dify-${newId}`;
      const commonRun = {
        report_type: type,
        report_date: reportDate,
        provider: 'demo',
        primary_model: '演示主模型（未调用 Dify）',
        workflow_run_id: workflowRunId,
        elapsed_time: Math.round((random() * 8 + 2) * 10) / 10,
        validation: {
          passed: true,
          strict_json: true,
          schema: 'whitelist-rebuild-demo',
          references: { passed: true, mode: 'demo' },
          numeric_claims: 'not_separately_verified',
        },
      };
      if (outcome !== 'approved') {
        const audit = {
          audit_log_id: newId + 80000,
          audit_status: 'pending',
          audit_model: '与主模型相同的演示审计模型',
          risk_level: 'high',
          workflow_run_id: workflowRunId,
          audit_reason: '演示模拟：独立审计模型与生成模型同源，未获得明确批准。',
        };
        const aiRun = { ...commonRun, audit };
        const error = new Error('独立审计未明确批准，未保存草稿');
        error.code = 4003;
        error.data = { draft_saved: false, ai_verified: true, ai_run: aiRun, audit };
        throw error;
      }
      const audit = {
        audit_log_id: newId + 80000,
        audit_status: 'approved',
        audit_model: '独立审计模型（演示模拟）',
        risk_level: 'low',
        workflow_run_id: workflowRunId,
        audit_reason: '演示模拟：内容已通过独立审计，以非正式草稿保存。',
      };
      const aiRun = { ...commonRun, audit };
      const title = `${REPORT_LABELS[type] || '智能报告'}（AI 草稿 · ${reportDate}）`;
      const report = {
        id: newId,
        report_type: type,
        report_title: title,
        report_content: null,
        report_html: '',
        period_start: period.start_date,
        period_end: period.end_date,
        generated_by: '模拟管理员（答辩演示）',
        status: 'completed',
        error_message: null,
        sql_stats: null,
        version_no: 0,
        is_formal: 0,
        is_current: 0,
        source_report_id: null,
        trigger_source: 'ai_draft',
        schedule_id: null,
        template_config: null,
        department_scope: '全公司',
        confirmed_by: null,
        confirmed_at: null,
        notification_status: null,
        notification_error: null,
        create_time: runTime,
        update_time: runTime,
        sql_caliber: {
          scope: `${DEMO_STAMP} · AI 演示草稿，不查询数据库`,
          source_tables: [],
          notes: [DEMO_NOTICE, '演示模拟了 AI 生成、结构与引用校验、独立审计及非正式草稿保存；未调用真实模型。'],
          formulas: [],
        },
        stage: 'draft',
        permissions: { can_view: true, can_export: false, can_confirm: false, can_rerun: false },
        demo: true,
        ai_demo: true,
      };
      const text = textReport(report, `${seed}|ai-draft|${newId}`);
      report.report_content = {
        ...text.content,
        summary: `演示 AI 草稿：${text.content.summary}`,
        report_type: type,
        report_date: reportDate,
        ai_run: aiRun,
        demo: true,
      };
      report.report_html = reportHtml(report, text);
      rows.unshift(report);
      return clone({ report, ai_run: aiRun });
    },
    listSchedules() {
      if (!scheduleRows) scheduleRows = [
        { id: 108, report_type: 'daily_summary', schedule_name: '员工日报汇总 · 每日提交提醒', schedule_cron: '0 19 * * 1-5', recipients: [2, 3, 8], status: 1, last_run_time: '2026-12-19 19:00:00', department_scope: null, update_time: '2026-12-19 19:00:00' },
        { id: 107, report_type: 'weekly_summary', schedule_name: '员工周报汇总 · 每周运营回顾', schedule_cron: '0 17 * * 5', recipients: [2, 8], status: 1, last_run_time: '2026-12-18 17:00:00', department_scope: null, update_time: '2026-12-18 17:00:00' },
        { id: 106, report_type: 'customer_ops', schedule_name: '客户经营分析 · 月度经营复盘', schedule_cron: '0 9 1 * *', recipients: [2, 8], status: 1, last_run_time: '2026-12-01 09:00:00', department_scope: null, update_time: '2026-12-01 09:00:00' },
        { id: 105, report_type: 'complaint_weekly', schedule_name: '投诉服务质效周报 · 服务质效例会', schedule_cron: '0 18 * * 4', recipients: [3, 8], status: 1, last_run_time: '2026-12-17 18:00:00', department_scope: null, update_time: '2026-12-17 18:00:00' },
        { id: 104, report_type: 'daily_summary', schedule_name: '员工日报汇总 · 周五补交提醒', schedule_cron: '30 10 * * 5', recipients: [2, 3], status: 0, last_run_time: '2026-12-11 10:30:00', department_scope: null, update_time: '2026-12-11 10:30:00' },
        { id: 103, report_type: 'psych_weekly', schedule_name: '学生心理关怀周报 · 每周关怀简报', schedule_cron: '0 9 * * 1', recipients: [3, 8], status: 1, last_run_time: '2026-12-14 09:00:00', department_scope: null, update_time: '2026-12-14 09:00:00' },
        { id: 102, report_type: 'complaint_weekly', schedule_name: '投诉服务质效周报 · 月报归档', schedule_cron: '0 18 28 * *', recipients: [2, 8], status: 0, last_run_time: null, department_scope: null, update_time: '2026-12-01 10:00:00' },
        { id: 101, report_type: 'psych_weekly', schedule_name: '学生心理关怀周报 · 期末关怀专期', schedule_cron: '0 8 * * 3', recipients: [3, 8], status: 1, last_run_time: '2026-12-16 08:00:00', department_scope: null, update_time: '2026-12-16 08:00:00' },
      ];
      const items = scheduleRows.map((item) => ({
        ...item,
        template_config: null,
        config_kind: 'report',
        dashboard_config: null,
        create_time: '2026-09-01 09:00:00',
        supported: item.report_type === 'daily_summary',
        next_run_time: item.status === 1 ? '2026-12-21 09:00:00' : null,
        supported_note: item.report_type === 'daily_summary' ? null : '演示模式下仅模拟展示；真实后端目前只为日报汇总提供立即执行。',
        demo: true,
      }));
      return clone({ items, total: items.length, page: 1, page_size: 20, pages: 1, demo: true });
    },
    toggleSchedule(id, status) {
      if (!scheduleRows) this.listSchedules();
      const schedule = scheduleRows.find((item) => item.id === Number(id));
      if (!schedule) throw new Error('演示调度不存在。');
      schedule.status = Number(status) === 1 ? 1 : 0;
      schedule.update_time = now();
      schedule.next_run_time = schedule.status === 1 ? '2026-12-21 09:00:00' : null;
      return clone(schedule);
    },
    runSchedule(id) {
      if (!scheduleRows) this.listSchedules();
      const schedule = scheduleRows.find((item) => item.id === Number(id));
      if (!schedule) throw new Error('演示调度不存在。');
      if (schedule.report_type !== 'daily_summary') throw new Error('演示模式仅支持模拟立即执行员工日报汇总。');
      const newId = makeId();
      const runTime = now();
      const reportDate = '2026-12-20';
      const period = periodFor('daily_summary', reportDate);
      const report = {
        id: newId,
        report_type: 'daily_summary',
        report_title: `员工日报汇总 · ${reportDate}`,
        report_content: null,
        report_html: '',
        period_start: period.start_date,
        period_end: period.end_date,
        generated_by: '系统管理员（演示）',
        status: 'completed',
        error_message: null,
        sql_stats: null,
        version_no: nextVersion('daily_summary'),
        is_formal: 1,
        is_current: 1,
        source_report_id: null,
        trigger_source: 'schedule_demo',
        schedule_id: schedule.id,
        template_config: null,
        department_scope: '全公司',
        confirmed_by: 1,
        confirmed_at: runTime,
        notification_status: 'sent',
        notification_error: null,
        create_time: runTime,
        update_time: runTime,
        sql_caliber: { scope: `${DEMO_STAMP} · 随机生成，不查询数据库`, source_tables: [], notes: [DEMO_NOTICE], formulas: [] },
        stage: 'formal',
        permissions: { can_view: true, can_export: true, can_confirm: false, can_rerun: true },
        demo: true,
      };
      const text = textReport(report, `${seed}|schedule|${newId}`);
      report.report_content = text.content;
      report.report_html = reportHtml(report, text);
      demoteCurrent('daily_summary', newId);
      rows.unshift(report);
      schedule.last_run_time = runTime;
      schedule.update_time = runTime;
      return clone(report);
    },
  };
}
