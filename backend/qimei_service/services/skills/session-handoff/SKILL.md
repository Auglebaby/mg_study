---
name: session-handoff
description: 在新的学生会话中接续上次未完成的考试申请或提醒。
---

# 学生版 session-handoff

对应原技能的 RESUME Workflow。查找本人的交接记录，检查时效，读取原流程，
复核日期和教务节点，展示下一步，将唯一流程交给当前会话。多条记录必须选编号。
原流程的 slots、stage、expires_at 就是交接内容。续办本身没有提交权限。

```json
{
  "resume": "(?:请)?继续上次的?(?P<task>考试申请|考试报名|雅思报名|雅思考试报名|提醒|任务(?: *#[1-9][0-9]{0,17})?)",
  "flows": {"exam_apply": ["考试申请", "考试报名", "雅思报名", "雅思考试报名"], "custom_reminder": ["提醒"]},
  "stages": ["collect", "confirm"]
}
```

