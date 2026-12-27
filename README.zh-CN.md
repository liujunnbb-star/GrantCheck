# GrantCheck · 基金与开题申请书体检器

提交基金本子或开题报告前，用离线脚本把最致命的形式硬伤一次排净：预算分项加总不对、设备费超比例、正文写的总经费和预算表对不上、成员年投入超 12 个月、研究目标没有对应里程碑或交付物。

GrantCheck 是一个智能体 Skill 加离线 Python 审计器：结合 Markdown/纯文本申请书与可选 JSON 规格，核对必填章节、字数限制、草稿占位符、经费算术与分类上限、正文与预算表一致性、团队投入月数以及目标-里程碑追溯矩阵。

## 一分钟体验

```sh
python skills/grant-check/scripts/grant_check.py audit demo/proposal.md \
  --spec demo/proposal.json --out demo/preview
```

合成示例（`demo/proposal.md` + `demo/proposal.json`）故意埋入了缺失必填章节、预算加总不一致（`28.50` vs `30.00`）、设备费超上限（`38.3% > 30.0%`）、成员年投入超限（`14 个月/年`）、未覆盖目标（`O3`）、未知目标引用（`O9`）、超期里程碑、正文与预算表金额不一致（`32.00` vs `30.00`）、章节过短以及草稿占位符。检查结果为 **6 个 ERROR、4 个 WARN**，退出码为 `2`。输出：`budget_summary.csv`、`trace_matrix.md`、`report.json`、`report.html`。

## 让智能体使用

把 `skills/grant-check` 复制到 `$CODEX_HOME/skills`、`~/.codex/skills` 或 `.claude/skills`。然后：

> 用 $grant-check 检查这份申报书草稿和预算配置，核对章节完整性、经费加总与比例上限、团队月数和目标覆盖情况，不要编造任何数字。

## 范围与限制

- 离线、只用 Python 3.9+ 标准库；支持 Markdown/纯文本与 JSON 配置。
- 仅做结构、算术与追溯一致性检查；不评估科学创新性，也不能替代最新申报指南。
- 未公开本子与预算明细请留在本地。

## 许可证

MIT。示例申请书与预算数据均为合成虚构数据。
