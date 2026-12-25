-- ============================================================
-- 教育服务系统 - 测试种子数据脚本 (db_seed.sql)
-- 执行前提: 已执行 docs/db_init.sql (包含 sys_role 与 intent_config 初始化)
-- 数据库: MySQL 8.0 | 字符集: utf8mb4
-- ============================================================

USE `education_service`;
SET NAMES utf8mb4;

-- ============================================================
-- 1. 组织架构与测试用户 (sys_organization, sys_user)
-- ============================================================
INSERT INTO `sys_organization` (`id`, `org_name`, `parent_id`, `org_level`, `manager_id`, `sort_order`, `status`) VALUES
(1, '粤教服务（广东教育国际交流服务中心）', NULL, 1, 1, 1, 1),
(2, '国际留学与市场销售部', 1, 2, 2, 2, 1),
(3, '教务与学生服务部', 1, 2, 3, 3, 1),
(4, '双元制与新加坡项目组', 2, 3, 2, 4, 1);

-- 密码统一为测试占位哈希（对应明文 Test@<TEST_PASSWORD>，实际部署请替换为 bcrypt/argon2）
INSERT INTO `sys_user` (`id`, `username`, `password_hash`, `real_name`, `user_type`, `role_id`, `department`, `contact_info`, `wechat_openid`, `status`) VALUES
(1, 'admin', '$2b$12$test_hash_admin_placeholder', '系统管理员', 'admin', 1, '总经办', '13800000001', NULL, 'normal'),
(2, 'manager_zhang', '$2b$12$test_hash_manager_placeholder', '张经理', 'employee', 3, '国际留学与市场销售部', '13800000002', 'wx_openid_mgr_02', 'normal'),
(3, 'teacher_lin', '$2b$12$test_hash_teacher_placeholder', '林班主任', 'employee', 4, '教务与学生服务部', '13800000003', 'wx_openid_tch_03', 'normal'),
(4, 'sales_chen', '$2b$12$test_hash_sales_placeholder', '陈顾问', 'employee', 2, '双元制与新加坡项目组', '13800000004', 'wx_openid_sls_04', 'normal'),
(5, 'stu_zhangmingyu', '$2b$12$test_hash_stu1_placeholder', '张明宇', 'student', 5, '新加坡2+2定向本科班', '13900000001', 'wx_openid_stu_05', 'normal'),
(6, 'stu_lixinyi', '$2b$12$test_hash_stu2_placeholder', '李欣怡', 'student', 5, '新加坡0.5+2+1本硕连读', '13900000002', 'wx_openid_stu_06', 'normal'),
(7, 'stu_wanghaoyu', '$2b$12$test_hash_stu3_placeholder', '王浩宇', 'student', 5, '新加坡6+6酒店运营大专班', '13900000003', 'wx_openid_stu_07', 'normal');

-- ============================================================
-- 2. 客户研判模块 (profile_rule, customer_source, customer_profile, potential_customer_profile)
-- ============================================================
INSERT INTO `profile_rule` (`id`, `product_line`, `rule_name`, `rule_content`, `match_prompt`, `priority`, `status`) VALUES
(1, '新加坡国际本硕升学计划', '新加坡定向本科/本硕规则 v1.0',
 '{"min_age": 15, "max_age": 28, "education": ["初中毕业", "高二在读", "高中毕业", "中职", "专科"], "min_budget_rmb": 150000, "cert_required": true}',
 '请依据《新加坡国际本硕升学计划》核对年龄、学历及预算，仅从规则允许范围内推荐子项目，严禁编造。', 10, 1),
(2, '中德精英人才共建计划', '德国双元制职业人才培养规则 v1.0',
 '{"min_age": 18, "max_age": 35, "education": ["高中毕业", "中职", "大专", "本科"], "german_target": "B1", "no_criminal_record": true, "majors": ["医疗健康", "机械制造", "商贸会计", "电子电器", "汽车服务", "酒店管理"]}',
 '请依据《中德精英人才共建计划》核对年龄(18-35)、高中及以上学历、动手能力与专业匹配度。', 9, 1);

INSERT INTO `customer_source` (`id`, `source_type`, `raw_content`, `file_name`, `parse_status`, `parse_result`, `operator_id`) VALUES
(1, 'text', '张明宇，15岁，初中毕业，杭州人，家庭年收入30-50万，英语中等，希望避开高考提前出国。', NULL, 'success',
 '{"name": "张明宇", "age": 15, "education": "初中毕业", "budget": "30-50万", "language": "英语中等"}', 4),
(2, 'pdf_resume', NULL, '许剑鸿.pdf', 'success',
 '{"name": "许剑鸿", "age": 21, "education": "本科在读", "major": "机械制造", "language": "英语四级"}', 4),
(3, 'excel', '批量导入潜在客户表_20261216.xlsx', '批量导入潜在客户表_20261216.xlsx', 'success',
 '{"total_rows": 12, "valid_rows": 11, "invalid_rows": 1}', 4);

INSERT INTO `customer_profile` (`id`, `customer_name`, `contact_info`, `source_id`, `rule_id`, `background_info`, `match_result`, `matched_product`, `match_score`, `match_reason`, `recommended_programs`, `profile_stage`, `confidence_score`, `is_reviewed`, `evaluator_id`) VALUES
(1, '张明宇', '13900000001', 1, 1,
 '{"age": 15, "education": "初中毕业", "location": "浙江杭州", "budget": "30-50万", "language": "英语中等"}',
 'matched', '新加坡国际本硕升学计划', 94.50, '初中应届生，预算充足(30-50万覆盖4年约30-31万学费)，高度契合新加坡2+2定向本科班。',
 '["新加坡2+2定向本科班", "新加坡2+2+1本硕连读"]', 'formal', 95.00, 1, 4),
(2, '许剑鸿', '13900001111', 2, 2,
 '{"age": 21, "education": "本科在读", "major": "机械制造", "language": "英语四级"}',
 'matched', '中德精英人才共建计划', 88.00, '年龄21岁符合18-35岁要求，机械制造专业属于德国双元制六大核心专业之一，建议强化德语至B1。',
 '["德国双元制-机械制造类"]', 'formal', 90.00, 1, 4);

INSERT INTO `potential_customer_profile` (`id`, `visitor_session_id`, `customer_name`, `contact_info`, `source_channel`, `dimension_scores`, `composite_score`, `threshold_level`, `has_competitor_flag`, `formal_profile_id`) VALUES
(1, 'sess_20261216_001', '赵雪晴', '13900002222', 'customer_agent',
 '{"budget": 92, "willingness": 95, "language": 85, "urgency": 90, "competitor_contact": 80}',
 90.50, 'high_intent', 1, NULL),
(2, 'sess_20261216_002', '匿名访客_8821', NULL, 'official_web',
 '{"budget": 50, "willingness": 60, "language": 50, "urgency": 40}',
 51.00, 'watch', 0, NULL);

-- ============================================================
-- 3. CRM 意向客户模块 (crm_lead, crm_follow_up)
-- ============================================================
INSERT INTO `crm_lead` (`id`, `customer_name`, `contact_info`, `gender`, `age`, `education_level`, `intended_country`, `intended_major`, `background_info`, `customer_profile_id`, `source_channel`, `status`, `owner_employee_id`, `last_contact_time`) VALUES
(1, '张明宇', '13900000001', 'M', 15, '初中毕业', '新加坡', '商科/计算机', '杭州初中毕业，预算30-50万，已报名新加坡2+2', 1, '线下宣讲会', 'signed', 4, '2026-12-15 15:30:00'),
(2, '赵雪晴', '13900002222', 'F', 20, '国内专科大二', '新加坡', '会计', '专升本需求强烈，同时在对比另一家机构', NULL, '官网客服Agent', 'contacting', 4, '2026-12-16 14:20:00'),
(3, '许剑鸿', '13900001111', 'M', 21, '本科', '德国', '机械制造', '对德国双元制感兴趣，需考德语B1', 2, '简历投递', 'qualified', 4, '2026-12-16 10:00:00');

INSERT INTO `crm_follow_up` (`id`, `lead_id`, `employee_id`, `follow_type`, `content`, `next_plan`) VALUES
(1, 2, 4, 'phone', '首次电话沟通，客户对一年制专升本很感兴趣，正在对比其他机构价格，已释放早鸟优惠名额。', '12月18日邀约参加新加坡线上宣讲会'),
(2, 3, 4, 'wechat', '发送《中德精英人才共建计划》机械制造专业名录及德语B1培训课表。', '下周确认试听课时间');

-- ============================================================
-- 4. 客服 Agent 与课程活动模块 (knowledge_base, faq_item, chat_session, chat_message, course_project, event_lecture, event_registration)
-- ============================================================
INSERT INTO `knowledge_base` (`id`, `category`, `title`, `content`, `source_file`, `chunk_index`, `status`) VALUES
(1, 'company_info', '粤教服务公司简介', '粤教服务全称广东省教育服务有限公司，2024年3月划转至广东教育国际交流服务中心有限公司（粤教国际），主营国际教育、智慧教育、素质教育和实体教育。', 'docs/公司信息/企业信息.docx', 0, 1),
(2, 'business', '新加坡2+2定向培养本科班介绍', '面向应往届初中毕业生，国内两年+新加坡两年（第3年公费0学费留学，第4年直升本科），四年学费总计约30-31万人民币。', 'docs/公司业务/新加坡国际本硕升学计划.docx', 0, 1),
(3, 'policy', '德国双元制报名条件与IHK证书', '年龄18-35岁，高中及以上学历，无犯罪记录。在国内考取德语B1后匹配德国企业面试，结业考取IHK/HWK职业资格证书，工作两年后可申请德国永居。', 'docs/留学政策/德国留学政策指南.docx', 0, 1);

INSERT INTO `faq_item` (`id`, `category`, `question`, `keywords`, `answer`, `source_type`, `confidence`, `hit_count`, `status`) VALUES
(1, '新加坡项目', '新加坡2+2国际本科班四年学费一共多少？', '["新加坡", "2+2", "学费", "费用"]', '国内两年、新加坡两年，四年学费总计约30-31万人民币（其中第3年新加坡公费0学费）。', 'manual', 100.00, 42, 1),
(2, '德国项目', '德国双元制需要什么语言水平？', '["德国", "双元制", "德语", "B1"]', '需要在国内考取欧标德语B1证书后，方可匹配德国企业进行面试。机构提供6-12个月线下封闭式德语实训。', 'manual', 100.00, 35, 1),
(3, '学历认证', '新加坡一年制专升本回国认可吗？', '["专升本", "认证", "中留服", "认可"]', '认可。同等条件下国外名校专升本仅需1-1.5年，毕业所获学位回国受中国教育部留学服务中心认证，享受留学生归国福利。', 'ai_collected', 92.50, 28, 1);

INSERT INTO `chat_session` (`id`, `session_id`, `user_id`, `visitor_name`, `visitor_contact`, `status`, `last_message_time`) VALUES
(1, 'sess_20261216_001', NULL, '赵雪晴', '13900002222', 'active', '2026-12-16 14:15:00'),
(2, 'sess_20261216_002', NULL, '访客8821', NULL, 'closed', '2026-12-16 11:20:00');

INSERT INTO `chat_message` (`id`, `session_id`, `role`, `content`, `intent_code`, `tokens_used`, `response_time_ms`) VALUES
(1, 'sess_20261216_001', 'user', '你好，我大专会计在读，想去新加坡专升本，大概多久费用多少？', 'course_recommend', 32, 410),
(2, 'sess_20261216_001', 'assistant', '同学你好呀！专科背景非常推荐我们的「新加坡一年制专升本」项目，学制短且回国受中留服认证。方便留个微信号或手机号吗？我发一份详细费用清单和近期宣讲会给你~', 'course_recommend', 85, 520);

INSERT INTO `course_project` (`id`, `project_name`, `category`, `description`, `target_audience`, `price`, `duration`, `tags`, `status`) VALUES
(1, '新加坡2+2定向培养本科班', '国际本科', '国内2年+新加坡2年，第3年公费0学费留学，第4年直升本科，获QS 200-500名校学位。', '应往届初中毕业生', 305000.00, '4年', '["新加坡", "初中起点", "本科"]', 1),
(2, '新加坡一年制专升本/本升硕', '学历提升', '1-1.5年快速获得海外名校全日制本科或硕士学位，中留服认证。', '专科/本科毕业生', 180000.00, '1-1.5年', '["新加坡", "专升本", "本升硕"]', 1),
(3, '中德精英人才共建计划（双元制）', '双元制教育', '国内德语B1集训+赴德带薪职业培训，考取IHK/HWK证书，工作满两年可申永居。', '18-35岁高中及以上学历', 120000.00, '2-3.5年', '["德国", "双元制", "带薪实习"]', 1);

INSERT INTO `event_lecture` (`id`, `event_name`, `event_type`, `description`, `start_time`, `end_time`, `location`, `max_participants`, `current_participants`, `organizer_id`, `status`) VALUES
(1, '2026新加坡名校本硕升学线上解析会', 'online', '深度解析新加坡2+2及一年制专升本政策、学费明细与名校录取案例。', '2026-12-20 19:30:00', '2026-12-20 21:00:00', '腾讯会议：888-666-2026', 200, 18, 4, 'upcoming'),
(2, '中德双元制企业直招说明会（广州场）', 'offline', '德国机械制造与医疗健康企业代表现场答疑，德语B1试听体验。', '2026-12-22 14:00:00', '2026-12-22 17:00:00', '广州市天河区粤教国际报告厅', 80, 12, 2, 'upcoming');

INSERT INTO `event_registration` (`id`, `event_id`, `user_id`, `customer_name`, `contact_info`, `status`) VALUES
(1, 1, NULL, '赵雪晴', '13900002222', 'registered'),
(2, 2, NULL, '许剑鸿', '13900001111', 'registered');

-- ============================================================
-- 5. 学生业务模块 (student_info, student_score, student_admin_service, 心理3表, 投诉表, 进度表)
-- ============================================================
INSERT INTO `student_info` (`id`, `user_id`, `student_no`, `school`, `major`, `grade`, `abroad_country`, `class_teacher_id`, `enroll_date`, `status`) VALUES
(1, 5, 'SG2026001', '新加坡管理学院预科基地', '国际商科', '2026级', '新加坡', 3, '2026-09-01', 'active'),
(2, 6, 'SG2026002', '新加坡PSB学院合作班', '金融与会计', '2026级', '新加坡', 3, '2026-09-01', 'active'),
(3, 7, 'SG2026003', '新加坡酒店运营实训中心', '酒店管理', '2026级', '新加坡', 3, '2026-09-01', 'active');

INSERT INTO `student_score` (`id`, `student_id`, `course_name`, `score`, `semester`, `credit`, `recorded_by`) VALUES
(1, 1, '学术英语写作 I', 86.50, '2026-2027-1', 3.0, 3),
(2, 1, '国际商务导论', 91.00, '2026-2027-1', 4.0, 3),
(3, 2, '雅思听说强化', 78.00, '2026-2027-1', 3.0, 3);

INSERT INTO `academic_deadline` (`id`, `student_id`, `deadline_type`, `title`, `description`, `deadline`, `reminder_enabled`, `reminder_days`, `status`) VALUES
(1, 1, 'exam', '学术英语期末考试', '闭卷笔试，需提前30分钟带学生证入场', '2026-12-28 09:00:00', 1, '[7, 3, 1]', 'pending'),
(2, 2, 'paper', 'PSB预科课程论文终稿提交', '提交PDF至教务系统，查重率低于15%', '2026-12-25 23:59:00', 1, '[7, 3, 1]', 'pending'),
(3, NULL, 'visa', '新加坡学生准证(STP)材料集中递交截止', '全员2026级新生需完成护照与公证件上传', '2027-01-10 17:00:00', 1, '[14, 7, 3]', 'pending');

INSERT INTO `student_admin_service` (`id`, `student_id`, `service_type`, `leave_type`, `start_time`, `end_time`, `reason`, `status`, `approver_id`, `related_academic_id`) VALUES
(1, 1, 'leave', 'sick', '2026-12-18 08:30:00', '2026-12-18 17:30:00', '急性肠胃炎需去医院输液，附挂号单', 'pending', 3, NULL),
(2, 2, 'leave', 'personal', '2026-12-19 09:00:00', '2026-12-19 12:00:00', '办理新加坡签证体检', 'approved', 3, 3);

INSERT INTO `student_psych_profile` (`id`, `student_id`, `latest_emotion_tag`, `emotion_score`, `last_interaction_time`, `risk_level`, `weekly_summary`) VALUES
(1, 1, '平稳', 82, '2026-12-16 20:00:00', 'low', '{"trend": "stable", "note": "适应良好，积极准备期末考"}'),
(2, 2, '焦虑', 45, '2026-12-16 22:10:00', 'medium', '{"trend": "declining", "note": "对论文DDL和雅思出分感到焦虑"}'),
(3, 3, '低落/退费倾向', 25, '2026-12-16 23:05:00', 'high', '{"trend": "high_risk", "note": "提及英语太难想退费不学了"}');

INSERT INTO `student_psych_record` (`id`, `student_id`, `emotion_tag`, `emotion_score`, `interaction_content`, `trigger_keywords`, `record_date`) VALUES
(1, 2, '焦虑', 45, '最近论文一直改不好，雅思模考才5.0，好怕赶不上明年入学。', '["焦虑", "赶不上"]', '2026-12-16'),
(2, 3, '低落', 25, '酒店英语专业词太多了，背不下来，家里花这么多钱我想退费算了。', '["退费", "不学了"]', '2026-12-16');

INSERT INTO `student_psych_alert` (`id`, `student_id`, `trigger_reason`, `risk_level`, `status`, `teacher_id`, `follow_record`) VALUES
(1, 3, '高危风险识别（退费/退单意图）：学生在对话中明确表示“想退费算了”', 'high', 'pending', 3, NULL);

INSERT INTO `student_feedback_ticket` (`id`, `student_id`, `ticket_type`, `category`, `title`, `content`, `detail`, `status`, `priority`, `assignee_id`, `is_notified`) VALUES
(1, 2, 'complaint', '院校申请', '文书老师回复较慢', '提交PS初稿三天未收到批注反馈', '12月13日已发邮件给文书老师，至今未见修改意见，希望加急处理。', 'processing', 'high', 3, 0);

INSERT INTO `application_progress` (`id`, `student_id`, `target_school`, `target_major`, `stage`, `progress_detail`, `deadline`, `next_action`, `handler_id`) VALUES
(1, 1, '新加坡管理学院 (SIM)', '国际商科', 'offer_received', '已收到预科有条件录取通知书', '2027-01-15', '提交期末成绩单换取无条件Offer', 4),
(2, 2, '新加坡PSB学院', '会计与金融', 'document_prep', 'PS个人陈述修改中，等待成绩单公证', '2026-12-25', '完成文书定稿并递交网申', 4);

-- ============================================================
-- 6. 员工业务与智能报告模块 (employee_daily_report, onboarding_guide, todo_item, report_*)
-- ============================================================
INSERT INTO `employee_daily_report` (`id`, `employee_id`, `report_date`, `raw_content`, `content`, `key_progress`, `risks`, `next_plan`, `status`) VALUES
(1, 4, '2026-12-16', '今天跟进了赵雪晴和许剑鸿两个客户，赵雪晴在对比其他家，我给了早鸟优惠；张明宇的SIM材料也核对完了。',
 '1. 跟进意向客户赵雪晴（释放早鸟优惠）；2. 推进许剑鸿德国双元制专业匹配；3. 核对张明宇SIM录取材料。',
 '["完成2位高意向客户深度跟进", "张明宇SIM材料核对完毕"]',
 '["赵雪晴存在竞品比价流失风险"]',
 '12月17日继续跟进赵雪晴并确认线上宣讲会参会名单。', 'submitted');

INSERT INTO `onboarding_guide` (`id`, `title`, `category`, `content`, `sort_order`, `status`) VALUES
(1, '新员工入职第一周指南', '入职指南', '1. 领取企业微信账号与办公设备；2. 熟悉《新加坡国际本硕升学计划》与《中德精英人才共建计划》产品手册；3. 完成CRM系统及企业智能助手权限绑定。', 1, 1),
(2, '销售顾问客户跟进红线规范', '规章制度', '所有客户联系方式严禁私自导出外泄；优惠政策释放须符合公司价格弹性授权表并在系统留痕。', 2, 1);

INSERT INTO `todo_item` (`id`, `assignee_id`, `todo_type`, `title`, `description`, `related_type`, `related_id`, `priority`, `status`, `due_time`) VALUES
(1, 3, 'leave_approval', '审批张明宇病假申请', '张明宇提交了12月18日病假申请，需班主任核实病历附件并审批', 'student_admin_service', 1, 'high', 'pending', '2026-12-17 18:00:00'),
(2, 3, 'psych_alert', '跟进王浩宇高危退费预警', 'AI识别王浩宇出现退费/退单倾向，请尽快一对一电话安抚', 'student_psych_alert', 1, 'urgent', 'pending', '2026-12-17 12:00:00'),
(3, 3, 'complaint_follow', '处理李欣怡文书反馈工单', '李欣怡反馈文书回复慢，需协调文书组加急', 'student_feedback_ticket', 1, 'high', 'in_progress', '2026-12-17 18:00:00');

INSERT INTO `report_generation` (`id`, `report_type`, `report_title`, `report_content`, `period_start`, `period_end`, `generated_by`, `status`) VALUES
(1, 'daily_summary', '2026-12-16 销售与教务日报汇总',
 '{"submitted_count": 1, "highlights": ["高意向客户跟进2人", "SIM材料核对完成"], "risks": ["竞品比价1例", "学生退费预警1例"]}',
 '2026-12-16', '2026-12-16', 2, 'completed');

INSERT INTO `report_schedule` (`id`, `report_type`, `schedule_cron`, `recipients`, `status`) VALUES
(1, 'daily_summary', '0 18 * * 1-5', '[2]', 1),
(2, 'psych_weekly', '0 17 * * 5', '[2, 3]', 1);

-- ============================================================
-- 7. 海外生活知识库、通知日志、审计日志、模型配置
-- ============================================================
INSERT INTO `overseas_life_knowledge` (`id`, `country`, `category`, `title`, `content`, `status`) VALUES
(1, '新加坡', 'medical', '新加坡留学生就医与保险报销指南', '小病可前往附近社区诊所(GP Clinic)，急诊拨打995。就诊后保留收据与诊断证明，通过学校学生保险通道在线申请理赔。', 1),
(2, '德国', 'emergency', '德国紧急求助电话与居留卡挂失', '德国报警电话110，火警/急救112。如护照或居留卡(eAT)遗失，须第一时间前往当地警察局报案并开具遗失证明，随后联系外管局(Ausländerbehörde)补办。', 1);

INSERT INTO `notification_log` (`id`, `user_id`, `notification_type`, `related_type`, `related_id`, `title`, `content`, `target_url`, `channel`, `status`, `retry_count`, `send_time`) VALUES
(1, 3, 'psych_alert', 'student_psych_alert', 1, '【紧急预警】学生王浩宇出现退费倾向', '系统在日常情绪对话中检测到退费高危关键词，请立即介入跟进。', '/student-manage/alerts/1', 'wechat', 'sent', 0, '2026-12-16 23:06:00'),
(2, 5, 'leave_result', 'student_admin_service', 2, '请假审批通过通知', '您的12月19日事假申请已由林班主任审批通过。', '/student/leave/2', 'system', 'sent', 0, '2026-12-16 16:00:00');

INSERT INTO `ai_audit_log` (`id`, `module_name`, `operator_id`, `action_type`, `target_table`, `target_id`, `primary_model`, `audit_model`, `audit_status`, `audit_reason`, `manual_override`, `payload_snapshot`) VALUES
(1, 'M1_profile', 4, 'db_write', 'customer_profile', 1, 'qwen-plus', 'deepseek-v3', 'approved', '信息抽取字段完整，推荐项目严格在新加坡国际本硕升学计划规则范围内，无幻觉。', 0,
 '{"customer_name": "张明宇", "matched_product": "新加坡国际本硕升学计划", "match_score": 94.5}');

INSERT INTO `llm_model_config` (`id`, `model_code`, `provider`, `role_type`, `priority`, `endpoint_url`, `fail_count`, `status`) VALUES
(1, 'qwen-plus', 'aliyun', 'primary', 1, 'https://dashscope.aliyuncs.com/compatible-mode/v1', 0, 1),
(2, 'deepseek-v3', 'deepseek', 'audit', 1, 'https://api.deepseek.com/v1', 0, 1),
(3, 'glm-4-flash', 'zhipu', 'fallback', 2, 'https://open.bigmodel.cn/api/paas/v4', 0, 1);
