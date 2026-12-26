-- M3-04 日报撤回与修改：仅追加修订快照，不更改既有日报数据或状态枚举。
-- 提交、撤回各自追加一行；撤回将工作记录恢复为可编辑草稿，历史快照永不覆盖。
CREATE TABLE IF NOT EXISTS employee_daily_report_revision (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  report_id BIGINT UNSIGNED NOT NULL COMMENT 'employee_daily_report.id',
  employee_id BIGINT UNSIGNED NOT NULL COMMENT '本人 sys_user.id',
  report_date DATE NOT NULL COMMENT '日报归属日期',
  event_type ENUM('submitted','withdrawn') NOT NULL COMMENT '提交或撤回事件',
  raw_content TEXT NOT NULL COMMENT '当时保留的单框原文',
  structured_sections JSON NULL COMMENT '当时本人采用的结构化建议，未采用为空',
  content TEXT NOT NULL COMMENT '当时的兼容统计内容',
  key_progress JSON NOT NULL COMMENT '当时的兼容进展数组',
  risks JSON NOT NULL COMMENT '当时的兼容风险数组',
  next_plan TEXT NOT NULL COMMENT '当时的兼容明日计划',
  event_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_daily_revision_report (report_id, id),
  KEY idx_daily_revision_owner_date (employee_id, report_date, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='员工日报提交/撤回的只追加修订快照';
