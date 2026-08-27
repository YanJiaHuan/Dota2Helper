# Kimi Runs

## T1-docs
- 任务文件: `.ai/kimi/tasks/T1-docs.md`
- 开始/结束: 2026-08-25T05:00:06Z → 2026-08-25T05:02:xxZ, exit=0
- 会话: stream-json 日志 `.ai/kimi/logs/T1-docs.jsonl`（stderr 未打印 resume 命令）
- 状态: complete
- 配额快照: `.ai/kimi/logs/T1-docs.quota.before.json` / `.quota.after.json`
- 改动文件: `CLAUDE.md`(new, 127行), `PROJECT_PLAN.md`(new, 67行), `.ai/kimi/state/T1-docs.md`
- 验证: `git status --short` 无越界改动; 两份文档 API 事实与任务契约 §4 逐条一致; 无 `claude -p` / `fetch(` 错误陈述
- Claude 审查结论: 通过。事实准确、格式合规、无编造字段。
- 后续修正(由 Claude 直接改): Chart.js vendor 方案改为「手写内联 SVG，零依赖」，避免下载第三方 JS。
- 下一步: T2-pipeline

## T2-pipeline（首轮）
- 任务文件: `.ai/kimi/tasks/T2-pipeline.md`
- 开始 2026-08-25T05:10:20Z，被外部 10 分钟超时 SIGTERM 中断（exit 143），非 Kimi 失败
- 完成部分: `.gitignore`、`scripts/od_client.py`、`config/heroes.yaml`（已用 constants 逐个校验 hero_id/item key，全部真实存在）、`scripts/sync.py`
- 恢复方式: `kimi -c -p "<继续指令>"`（后台运行，避免再被超时杀掉）
- Claude 审查（od_client.py）: 通过。节流/退避/缓存/反向索引实现正确；`request_count` 不计网络异常，属可接受的小瑕疵。

## 关键发现（Claude 独立核查，2026-08-25）
- `GET /players/181869781/matches?limit=400&project=version` → 400 场里**只有 7 场已解析**：
  8419200226(2025-08-16, hero128, lane2)、8395588989、8379938530(lane3)、8375549804、7954639565(hero85)、7952541966、7952517902
- 含义：最近 20 场全未解析不是脚本 bug，是这个账号的客观状态。
- 对策：V0.1 主数据仍是最近三场（可能降级），另用 8419200226 这类**真实已解析**比赛验证 timeline/teamfights/win_probability_proxy 代码路径确实能跑通。

## T2-pipeline（续跑 + 审查）
- 恢复命令: `kimi -c -p "<继续指令>"`，后台运行，exit=0，status: done
- Kimi 自查发现并修正的两处契约错误（均经真实请求验证，方向正确）:
  1. `/players/{id}/matches` 传 `project` 后**只返回投影字段**，`hero_id`/`kills`/`deaths`/`assists` 不再默认返回 → 已补进 PROJECT_FIELDS
  2. `/constants/abilities` 条目里没有 `id` 字段，无法建 id→name 索引 → 改用 `/constants/ability_ids`
- Claude 独立验证: sync 幂等（43 → 23 次请求）；baselines 199 场有效样本、Undying 20 场胜率 0.7、赢局/输局中位数分裂正常；extract 对 4 场真实已解析比赛跑通 timeline/stall/teamfights/team_economy/win_prob/purchase_log 全部代码路径

### Claude 直接做的修正（3 处，均已实测）
1. `extract.py` 体积阶梯重写：紧凑序列化 → 降采样 → 丢弃逐分钟原始数组；预算 10KB → 12KB（理由见 CLAUDE.md §5）；修掉「没压缩也写压缩 note」的假话 bug
2. `wp_curve` 的 `crossings` 只统计第 5 分钟起（开局分母 2500，几百金波动就能制造抖动穿越，实测一局 13 分钟内出现 7 次无意义穿越）
3. **`lane_matchup` 真 bug**：原实现按 `lane_role` 找同角色敌人。三号位 `lane_role=3` 打的是敌方 `lane_role=1`，永远匹配不上（实测两场都是 `available:false`）。改为按物理路 `lane` 配对 + 主对位取该路敌方净资产最高者 + 增加整路 10 分钟经济合计。修复后 4 场全部 `available:true`

### 解析结果（关键）
- 13:34 实测：`8963141125`、`8962919784` 解析完成（提交后约 38 分钟），现为 `parsed`
- `8441439741`（2025-08-31）解析 job 消失且比赛仍未解析 → 回放过期，**永久降级**
- 8963141125 是一场真正的翻盘局：第 40 分钟经济差 -13713（代理胜率 0.008），第 48 分钟 +13025 获胜

## T3-present
- 任务文件: `.ai/kimi/tasks/T3-present.md`（含 §10 契约修订）
- 首轮 exit=0：产出 `prompts/ANALYST_BRIEF.md`、`scripts/build_analysis_input.py`、`scripts/build_dashboard.py`，`dashboard/index.html` **被写截断**（10211 B，`<script>` 无闭合，缺全部渲染逻辑）
- 续跑：**Kimi 返回 403 usage limit（5 小时滚动窗口 100/100 用尽，周配额 24/100）** → 按协议 §4 进入 Red，未继续委派，未购买 Extra Usage
- **未写 `.ai/kimi/state/T3-present.md`（违反契约 §9）**，本条即为补记
- Claude 接手完成的部分:
  - 补全 `dashboard/index.html` 缺失的 ~18KB JS：手写 SVG 折线图、顶部条、趋势/英雄/单场三视图、tab 切换、大件出装时间轴、降级徽章、ledger markdown 渲染；`new Function()` 校验语法通过
  - `build_dashboard.py` 增补 `major_items` / `first_major_item` / `major_item_rule` 三个字段
  - `build_dashboard.py` 的 `summary.reviewed` 改为按 `ledger/` 实际文件计数（复盘由 subagent 直接写文件，不经过 sync，index 标记会滞后）
  - `extract.py` 的 `gold_adv_at` / `xp_adv_at` 锚点由固定 10–40 分钟改为 `every5_to_end`：8963141125 第 40 分钟 -13713、第 48 分钟 +13025，截断到 40 分钟会让看板走势与胜负矛盾
  - 图表 x 轴标签由 MM-DD 改为 YY-MM-DD（跨年比赛的顺序原本看起来是乱的）
- 浏览器实测（本地静态服务器）：三个视图全部正常渲染，经济曲线/胜率代理曲线/降级徽章/ledger 渲染均正确，零外部依赖

## M0-4 分析管线（隔离 sonnet subagent）
- 每场比赛派一个隔离的 sonnet subagent，只喂 `data/analysis_input/{id}.md` 一个文件，禁止读仓库其他文件、禁止联网
- 产出 `ledger/2026-08-24-8963141125.md`、`ledger/2026-08-24-8962919784.md`、`ledger/2025-08-31-8441439741.md`
- 降级那场（8441439741）subagent 主动只给了 1 条翻盘点并明确列出所有「数据缺失」项，**没有为了凑 3 条而编造** —— 契约的诚实性约束生效
