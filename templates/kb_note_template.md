# 知识库笔记模板（templates/kb_note_template.md）

知识库层按以下 4 篇笔记组织一次分析结果（`kb_render.build_bundle` 产出）：

## 1. 主报告笔记 `{period}_{公司} {期名}解读`

```markdown
# {公司}（{代码}）{报告期} 定期报告解读

> 摘要段（insights.summarize）

## 核心指标
| 指标 | 本期 | 同比 |
...

## 亮点
## 风险
## 异动科目
## 趋势
## 财务红旗
```

## 2. 纵横对比笔记 `{period}_{公司} {期名}纵横对比`

- 纵向：本期 vs 上年同期 vs 上一报告期（同比/环比表）
- 横向：同业对标表（指标 × 公司 + 排名/分位/中位数差）
- 相同点 / 不同点提炼（z 分数口径）

## 3. 期间舆情笔记 `{period}_{公司} {期名}期间舆情`

- 情感聚合（正面/中性/负面占比、平均分）
- 新闻/公告/预告/快报清单（含 PDF 链接）

## 4. 量化评分笔记 `{period}_{公司} {期名}量化评分`

- 五维评分表 + 子指标得分 + 较上期变化
- 文末内嵌机器可读行（kb_reader 读回用）：

```html
<!-- score: period=2024A composite=75.8 rating=A dims=盈利:98.8,成长:61.6,偿债:96.4,营运:32.6,现金流:75.9 -->
```

## 幂等约定

- 本地目标（markdown/obsidian/sqlite/json/csv）：按内容 md5 跳过未变更
- ima：note_id + md5 三态（created/updated/unchanged），变更时追加「更新」段
- dify/notion/yuque/siyuan：按同步状态表中的远端 ID 原地更新
