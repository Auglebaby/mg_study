-- M3-04 单框日报：保留员工原文，同时可选保存经本人明确采用的 AI 五类结构化建议。
-- 只增可空列；存量三栏日报保持原样，无需回填。
ALTER TABLE employee_daily_report
  ADD COLUMN structured_sections JSON NULL
  COMMENT '仅用户确认采用的AI结构化建议（五类数组）；原文始终保存在raw_content'
  AFTER raw_content;
