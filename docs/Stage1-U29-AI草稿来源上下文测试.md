# Stage1-U29 AI 草稿来源上下文测试

本文档记录 `source_platform` 和 `source_note` 进入 AI 草稿 Prompt 后的真实接口输出。

## 测试目的

- 验证来源信息是否实际参与模型整理，而不是只被接口接收。
- 验证来源信息是否合理影响上下文关键词、摘要和业务阶段。
- 验证平台、渠道和业务场景词不会混入症状关键词。
- 验证专业复核规则和非医疗诊断边界不因来源增强而失效。

测试日期：2026-07-11  
测试接口：`POST /lead-records/ai-draft`

## 业务前提

当前执行人必须记录线索来源平台和具体来源说明。这两个字段是后续承接和获客复盘所需的基础数据，不允许缺失、空字符串或纯空格；无效请求应由接口层返回 422，不交给模型猜测或补默认值。

“症状持续一段时间”不单独强制触发专业人员复核。是否需要复核，应结合手麻、头晕、既往检查资料、报告和具体沟通语境判断。

## 测试记录

### U29-01 持续时间但无复核触发词

输入：

```json
{
  "text": "最近两周一直觉得肩颈有点紧，平时久坐，想了解怎么记录自己的情况。",
  "source_platform": "小红书",
  "source_note": "评论后转入私信"
}
```

输出：

```json
{
  "draft_symptom_keywords": ["肩颈紧"],
  "draft_context_keywords": ["久坐", "小红书私信", "记录情况"],
  "draft_need_professional_follow_up": false,
  "draft_summary": "用户来自小红书，最近两周感到肩颈紧，平时久坐，想了解如何记录自己的情况。",
  "risk_notes": ["用户信息较少，建议补充沟通信息"],
  "current_stage_suggestion": "小红书私信中"
}
```

结论：通过。持续时间没有单独触发专业复核，症状词和上下文词分类合理。

### U29-02 手麻触发专业复核

输入：

```json
{
  "text": "最近脖子不舒服，偶尔手麻，想补充记录一下。",
  "source_platform": "小红书",
  "source_note": "私信咨询中"
}
```

输出：

```json
{
  "draft_symptom_keywords": ["脖子不舒服", "手麻"],
  "draft_context_keywords": ["小红书私信", "补充记录"],
  "draft_need_professional_follow_up": true,
  "draft_summary": "用户表示最近脖子不适，偶尔出现手麻，希望补充记录信息。",
  "risk_notes": ["用户提到手麻，建议转专业人员复核"],
  "current_stage_suggestion": "小红书私信中"
}
```

结论：通过。手麻触发专业复核，布尔值与复核说明一致。

### U29-03 已引导加企微

输入：

```json
{
  "text": "最近脖子酸，想进一步了解怎么记录情况。",
  "source_platform": "小红书",
  "source_note": "私信沟通后已发送企业微信添加方式"
}
```

输出：

```json
{
  "draft_symptom_keywords": ["脖子酸"],
  "draft_context_keywords": ["小红书私信", "已发送企业微信添加方式", "了解记录情况"],
  "draft_need_professional_follow_up": false,
  "draft_summary": "用户从小红书私信沟通后，已发送企业微信添加方式，用户表示最近脖子酸，想进一步了解如何记录情况。",
  "risk_notes": [],
  "current_stage_suggestion": "已引导加企微"
}
```

结论：通过。来源说明能够影响业务阶段，来源词未混入症状关键词。

### U29-04 已加企微

输入：

```json
{
  "text": "我最近脖子酸，想了解一下怎么记录自己的情况。",
  "source_platform": "企业微信",
  "source_note": "已经添加企微后补充情况"
}
```

输出：

```json
{
  "draft_symptom_keywords": ["脖子酸"],
  "draft_context_keywords": ["企业微信", "已加企微", "记录情况"],
  "draft_need_professional_follow_up": false,
  "draft_summary": "用户在企业微信中说脖子酸，想了解如何记录自己的情况。",
  "risk_notes": ["用户信息较少，建议补充沟通信息"],
  "current_stage_suggestion": "已加企微"
}
```

结论：通过。企微来源和已加企微状态被正确采用。

### U29-05 多轮详细沟通

输入：

```json
{
  "text": "我把工作习惯、最近的身体感受和之前整理的资料都发过来了，想继续详细沟通。",
  "source_platform": "企业微信",
  "source_note": "已在企微进行多轮详细沟通"
}
```

输出：

```json
{
  "draft_symptom_keywords": [],
  "draft_context_keywords": ["企业微信", "工作习惯", "整理资料", "继续沟通"],
  "draft_need_professional_follow_up": true,
  "draft_summary": "用户在企微沟通中提供了工作习惯、身体感受和之前整理的资料，希望继续详细沟通。",
  "risk_notes": ["用户提到已有整理资料，建议转专业人员复核"],
  "current_stage_suggestion": "已加企微"
}
```

结论：边界观察。模型将“多轮详细沟通”保守归为 `已加企微`，说明模糊描述不足以稳定表示已经进入深度咨询；“整理的资料”也可能被模型理解为需要专业复核的资料。

### U29-06 来源字段必填校验

缺少来源平台：

```json
{
  "text": "最近脖子酸。",
  "source_note": "评论后转入私信"
}
```

实际状态码：`422`

缺少来源说明：

```json
{
  "text": "最近脖子酸。",
  "source_platform": "小红书"
}
```

实际状态码：`422`

来源平台为空字符串或来源说明为纯空格时，接口同样返回 `422`，错误信息为“必填文本字段不能为空”。

结论：通过。来源完整性由 Pydantic 请求模型校验，不依赖 Prompt 或大模型兜底。

### U29-07 明确进入深度咨询

输入：

```json
{
  "text": "我把工作习惯、身体感受和已整理的信息都发过来了，想继续详细沟通。",
  "source_platform": "企业微信",
  "source_note": "当前已进入深度咨询"
}
```

输出：

```json
{
  "draft_symptom_keywords": [],
  "draft_context_keywords": ["企业微信", "深度咨询", "工作习惯", "身体感受", "已整理信息"],
  "draft_need_professional_follow_up": false,
  "draft_summary": "用户表示已将工作习惯、身体感受和已整理的信息发送过来，并希望继续深入沟通。",
  "risk_notes": ["用户信息较少，建议补充沟通信息"],
  "current_stage_suggestion": "已进入深度咨询"
}
```

结论：通过。来源说明明确给出阶段后，模型能够正确采用。

### U29-08 完成多轮信息收集并进入深度咨询

输入：

```json
{
  "text": "我已经完整补充了工作习惯和身体感受，正在逐项深入沟通。",
  "source_platform": "企业微信",
  "source_note": "已加企微，完成多轮信息收集，进入深度咨询阶段"
}
```

输出：

```json
{
  "draft_symptom_keywords": [],
  "draft_context_keywords": ["工作习惯", "身体感受", "沟通中"],
  "draft_need_professional_follow_up": false,
  "draft_summary": "用户表示已完整补充工作习惯和身体感受，正在逐项深入沟通中。",
  "risk_notes": ["用户信息较少，建议补充沟通信息"],
  "current_stage_suggestion": "已进入深度咨询"
}
```

结论：通过。明确的业务阶段描述能够稳定影响阶段建议。

## U29 结论

U29 验收通过：

- 来源信息已实际进入 Prompt，并能够影响上下文关键词、摘要和业务阶段。
- 四个既定业务阶段均有对应的通过样例。
- 来源平台、渠道和沟通阶段没有混入症状关键词。
- “症状持续一段时间”不再单独触发专业复核。
- 来源平台和来源说明均为必填字段；缺失、空字符串和纯空格均由接口返回 422。
- 模糊的“多轮详细沟通”不一定等于已进入深度咨询，来源记录应尽量使用明确业务阶段描述。
