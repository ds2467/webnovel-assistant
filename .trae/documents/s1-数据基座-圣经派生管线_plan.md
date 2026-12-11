# S1 数据基座 · 圣经单源与同事务派生管线 实施计划

> 承接前序任务：① S0 核心后端主体 → ② S0 备份恢复 + API 安全验收 → ③ 桌面工作台（布局A）首版。
> 本次范围（已与用户确认）：**S1 严格顺序的前 3 个模块 — #3 世界观设定 → #4 人物与关系 → #6 时间线**，建立「圣经单源 + 同事务派生」数据基座与体检/迁移。后续 #5 → #11 → #24 → #16 → #10-min → #12-full 留待下一任务节点。
> 分支策略（已确认）：先提交 `feat/desktop-workbench` 未提交修改作为上一任务收尾，再切出 `feat/s1-data-foundation` 承接本计划。

## 一、仓库研究结论

### 1.1 现有架构基线（必须保持一致，不得变更）

- **分层**：`models.py`（Pydantic DTO，`extra="forbid"`，camelCase alias）→ `domain/`（纯逻辑，无 IO）→ `storage/`（仓储 `operation_for` 产出 `JournalOperation`，不直写）→ `use_cases/XxxService`（编排事务）→ `api.py`（统一 `{code,message,data}` 包装）→ `bootstrap.py`（装配到 `app.state`）。
- **事务**：`JournalStore(root, tx_id).execute([ops])` 跨文件原子提交，写前快照 + prepared/applying/committed 状态机，启动可恢复。
- **路径安全**：所有文件读写经 `PathGuard.resolve_relative(root, relative)`；项目目录常量集中在 `storage/repositories.py` 的 `PROJECT_DIRECTORIES`。
- **文本规则**：`domain/text.py` 提供 `normalize_text` / `split_frontmatter` / `serialize_markdown` / `body_hash` / `file_hash` / `normalized_file_hash` / `count_words`，S1 全部复用，不另写口径。
- **测试分层**：`tests/unit`（领域纯逻辑）、`tests/integration`（API + 文件集成）、`tests/recovery`（journal 故障注入），命名 `test_功能描述_期望结果`。
- **API 约定**：`/api/v1` 前缀，写操作需 `Authorization` + `X-CSRF-Token` + `X-Page-Token` + `Idempotency-Key`；响应统一包装；错误经 `WorkbenchError` 映射为稳定码。
- 基线绿色：后端 74 passed / 1 skipped。

### 1.2 S1 已确认的架构决策（来自《软件架构设计 v0.2.3》与《设计框架 v0.2.3》，不得变更）

- **圣经（`圣经.md`）是设定领域唯一事实源**；世界观/故事线/结局/人物/关系/时间线/铁律派生表与 `bible.md` 全为**只读派生物**，头部带 `generatedAt + sourceHash`。
- 设定条目字段：`id, type, name, aliases[], fields{}, refs[]`（`version/validFrom/validTo` v1.0 不启用，保留字段位但不校验）。`id` 永不变、删除后不复用；`aliases` 进名称词典。
- 生成方向固定：**圣经 → 派生表 → bible.md**。任何设定修改先写圣经，再在**同一 journal 事务**中重建全部派生物；任一步失败全部回滚，禁止「圣经已改而人物表静默保留旧版」。
- 派生物不提供通用更新 API；外部直接改动派生物不自动合并，体检标为「过期/被外部修改」，仅提供「重新生成（会覆盖）」的无歧义修复。
- `sourceHash = SHA-256(圣经完整规范化内容)`；派生物头部 `sourceHash` 与当前圣经不一致即判过期。
- `aliases` 派生 `12-索引/name-dict.json`（名称词典权威内容），与派生物同事务重建；SQLite FTS 与检索查询 API 属 #11，本次只维护 JSON 权威内容，不建 FTS、不提供检索 API。
- 项目体检范围（五.6）：frontmatter 语法、重复 id、`refs[]` 引用不存在的条目、派生物 `sourceHash` 过期；仅对无歧义问题（派生物过期）提供一键修复。
- 目录缺失自动创建（五.6）：打开项目时确保 `01-设定/`、`02-人物/`、`03-时间线/` 等 S1 目录存在；失败降级只读。
- 本次**不 bump schemaVersion**（S1 新增文件/目录不属于不兼容 schema 变更），用「目录缺失自动创建 + 圣经缺失创建空骨架」兼容 S0 项目；不写迁移函数（架构要求迁移仅在 schemaVersion 变更时）。

### 1.3 本次需自行定义的空白（架构未给精确语法，边界事项 20.2 授权 S0 盘点后定；盘点结论：无存量源码，按重写计）

**圣经.md 结构化格式**（本计划固化，后续模块不得变更）：

```markdown
# 作品圣经

## s-001 | worldview | 雾都

```setting
id: s-001
type: worldview
name: 雾都
aliases: [雾港, 旧港]
fields:
  时代: 蒸汽朋克
  气候: 常年浓雾
refs: []
```

条目自由描述正文，支持任意 Markdown。下一个条目以 `## ` 标题分隔。
```

解析规则：
- 文件以 `# 作品圣经` 标题开头（文档标记）。
- 每个条目由 `## <id> | <type> | <name>` 标题起始；标题与后续 YAML 块内 `id/type/name` 必须一致，否则体检报错。
- 标题下第一个 ```` ```setting ```` 围栏代码块为该条目的结构化字段（YAML）；围栏结束后到下一个 `## ` 标题之间为条目描述正文。
- 无 ```` ```setting ```` 块的标题视为格式错误，拒绝写入。
- 字段用 Pydantic 严格校验：`id/type/name` 必填，`aliases` 为字符串列表，`fields` 为 `dict[str, str]`，`refs` 为字符串列表（引用其他条目 id）。

此格式对人类可读、diff 友好、可稳定往返解析，且不依赖外部 Markdown 库（项目已依赖 PyYAML）。

## 二、模块边界与职责

### 2.1 新增文件清单

```text
app/domain/bible.py                 # 圣经解析/序列化/校验、派生渲染（纯逻辑，无 IO）
app/storage/bible_repository.py     # BibleRepository：读圣经、构建圣经+派生物的 JournalOperation
app/use_cases/settings.py           # SettingService：增删改查、同事务派生重建、体检
tests/unit/test_bible.py            # 圣经解析/序列化/派生/校验单测
tests/integration/test_settings_api.py  # 设定 API + 同事务原子性 + 体检集成测试
tests/recovery/test_bible_journal_failures.py  # 圣经事务 journal 故障注入
```

### 2.2 修改文件清单

```text
app/models.py                       # 新增 SettingEntry / BibleDocument / DerivativeFile / HealthReport 等 DTO
app/storage/repositories.py         # PROJECT_DIRECTORIES 增加 S1 目录；新增目录缺失创建
app/use_cases/projects.py           # 打开项目时确保 S1 目录与空圣经骨架存在
app/api.py                          # 注册 /bible、/settings/* 、/health 路由
app/bootstrap.py                    # 装配 SettingService
frontend/src/types.ts               # 新增设定相关前端类型
frontend/src/api/client.ts          # 新增设定 API 调用封装
frontend/src/components/BiblePanel.tsx   # 最小设定只读 + 基础编辑视图（右栏入口）
frontend/src/components/Workbench.tsx    # 接入设定面板入口
创作工作台软件架构设计-v0.2.3.md     # 同步：补全圣经格式定义、S1 本次落地状态
```

### 2.3 组件职责（不越界）

| 组件 | 职责 | 明确不做 |
| --- | --- | --- |
| `domain/bible.py` | 解析/序列化圣经、校验条目、按 type 渲染各派生物内容、计算 sourceHash | 不读写文件、不做事务、不调仓储 |
| `BibleRepository` | 读 `圣经.md`；构建圣经写入 op + 全部派生物 op + name-dict op | 不直写文件（只产 `JournalOperation`）、不做业务决策 |
| `SettingService` | 编排：校验 → 生成圣经 afterContent → journal 事务写圣经+派生物 → 体检；幂等 | 不绕过 journal、不提供派生物直写 API |

## 三、依赖排序的实现步骤（TDD）

### Step 0：分支与基线收尾
- [ ] 提交 `feat/desktop-workbench` 当前未提交修改（桌面工作台收尾 commit）。
- [ ] 从该分支切出 `feat/s1-data-foundation`。
- [ ] 确认后端 `pytest` 全绿（74 passed / 1 skipped）作为回归基线。

### Step 1：领域纯逻辑 — 圣经解析与校验（`domain/bible.py`）
先写失败测试 `tests/unit/test_bible.py`：
- [ ] `test_解析圣经_往返序列化_内容不变`：解析→序列化→再解析，条目与正文一致。
- [ ] `test_条目缺少必填字段_拒绝`：缺 id/type/name 抛明确错误。
- [ ] `test_重复id_拒绝`、`test_标题与块内id不一致_体检报错`。
- [ ] `test_refs引用不存在条目_体检报错`。
- [ ] `test_aliases非字符串列表_拒绝`、`test_fields值非字符串_拒绝`。
- [ ] `test_无setting围栏块_拒绝`。
- 实现：`parse_bible(text) -> BibleDocument`、`serialize_bible(doc) -> str`、`validate_entries(entries) -> list[HealthIssue]`、`bible_source_hash(text) -> str`（复用 `body_hash`/`normalize_text`）。

### Step 2：领域纯逻辑 — 派生渲染
- [ ] 先测：`test_世界观条目_渲染到01-设定世界观`、`test_人物条目_渲染到人物库`、`test_关系条目_渲染到关系`、`test_时间线条目_渲染到时间线`、`test_铁律条目_渲染到04-铁律`、`test_bible.md聚合全部条目`、`test_派生物头部含generatedAt与sourceHash`、`test_名称词典包含name与所有aliases`。
- 实现：`render_derivative(entries, kind) -> str`，输出带 frontmatter（`generatedAt`、`sourceHash`、`derivativeKind`）的 Markdown；`render_name_dict(entries) -> dict`。

### Step 3：仓储 — BibleRepository（`storage/bible_repository.py`）
- [ ] 先测：`test_读不存在圣经_返回空文档`、`test_读损坏圣经_抛明确错误`、`test_构建写入op_含圣经与全部派生物`。
- 实现：`get(root) -> BibleDocument`、`operations_for(root, after_doc) -> list[JournalOperation]`（产出圣经 + 7 个派生物 + name-dict.json 共 9 个 op，走 `PathGuard` 与 `FileState`/`file_hash`，与现有 `ChapterRepository.operation_for` 同模式）。
- 派生物目标路径常量：`圣经.md`、`bible.md`、`01-设定/01-世界观.md`、`01-设定/02-故事线.md`、`01-设定/03-结局.md`、`02-人物/01-人物库.md`、`02-人物/02-关系.md`、`03-时间线/01-时间线.md`、`04-铁律.md`、`12-索引/name-dict.json`。

### Step 4：应用服务 — SettingService（`use_cases/settings.py`）
- [ ] 先测（integration）：`test_新增条目_圣经与派生物同事务落盘`、`test_更新条目_派生物sourceHash同步更新`、`test_删除条目_派生物同步移除`、`test_同幂等键重试_返回首次结果`、`test_派生物外部篡改_体检标过期`、`test_重建派生物_覆盖外部篡改`、`test_跨项目id访问_403`、`test_路径逃逸_拒绝`。
- 实现 `SettingService`：
  - `list_entries(context)` / `get_entry(context, entry_id)`：读圣经。
  - `create_entry(context, payload, idempotency_key)`：校验 → 追加条目 → `BibleRepository.operations_for` → `JournalStore.execute` → 返回新文档 sourceHash。
  - `update_entry` / `delete_entry`：同理，删除需 `confirmation`。
  - `get_derivatives(context)`：返回各派生物路径 + 是否过期（sourceHash 比对）。
  - `regenerate_derivatives(context, idempotency_key)`：从当前圣经重建派生物（无歧义修复）。
  - `health_check(context)`：复用 S0 已有体检项 + 新增设定项（重复 id、坏引用、派生物过期、圣经格式错误），返回 `HealthReport`。

### Step 5：项目打开兼容 S0 项目
- [ ] 修改 `ProjectRepository.create_or_load` / `ProjectService`：打开时确保 S1 目录（`01-设定`、`02-人物`、`03-时间线`）存在；`圣经.md` 不存在时创建空骨架（仅 `# 作品圣经\n`），不触发派生物生成（空圣经无派生物）。失败降级只读。
- [ ] 测：`test_打开S0旧项目_自动创建S1目录与空圣经`。

### Step 6：API 路由（`api.py`）
- [ ] `GET  /projects/{id}/bible` → 条目列表 + sourceHash。
- [ ] `POST /projects/{id}/bible/entries`（201）→ 新增；写保护 + Idempotency-Key。
- [ ] `PATCH /projects/{id}/bible/entries/{entryId}` → 更新。
- [ ] `DELETE /projects/{id}/bible/entries/{entryId}`（需 confirmation）→ 删除。
- [ ] `GET  /projects/{id}/settings/derivatives` → 派生物列表 + 过期状态。
- [ ] `POST /projects/{id}/settings/regenerate` → 重建派生物。
- [ ] `GET  /projects/{id}/health` → 体检报告（S1 扩充设定项）。
- [ ] 所有路由经 `project_context` 绑定项目；写操作走 `require_write`。

### Step 7：前端最小视图（不阻塞后端闭环）
- [ ] `types.ts` 加 `SettingEntry` / `BibleDocument` / `DerivativeInfo` / `HealthReport`。
- [ ] `api/client.ts` 加对应请求方法（复用现有 token/CSRF 封装）。
- [ ] `BiblePanel.tsx`：右栏新增「设定」入口，展示条目列表（按 type 分组）、sourceHash；提供新增/编辑/删除基础弹窗；展示派生物过期状态与「重新生成」按钮。完整结构化编辑器（字段表单校验、引用选择器）标注为下一阶段完善，本次保证后端可触达、可验证。
- [ ] `Workbench.tsx` 接入入口。
- [ ] 前端单测覆盖 `client` 新方法与 `BiblePanel` 基本渲染。

### Step 8：恢复故障注入（`tests/recovery/test_bible_journal_failures.py`）
- [ ] `test_圣经写完_派生物未写完崩溃_启动回滚圣经到before`：在 journal applying 阶段注入派生物写失败，重启后圣经恢复旧内容、派生物不变。
- [ ] `test_第三方修改圣经_事务停止并保留冲突`：锁内 hash 第三态 → 不自动覆盖，返回 409。
- [ ] `test_空圣经事务_不伪造派生物hash`：absent 状态不写 hash。

### Step 9：文档同步与全量回归
- [ ] 更新 `创作工作台软件架构设计-v0.2.3.md`：补全圣经结构化格式定义（5.x 节）、标注 S1 #3/#4/#6 本次已落地、#5 起待续。
- [ ] 运行 `pytest tests/unit tests/integration tests/recovery -q` 全绿。
- [ ] 运行前端 `vitest run` 与 `tsc --noEmit` 通过。
- [ ] 输出阶段性架构进展报告。

## 四、依赖与考虑事项

1. **不引入新依赖**：圣经解析用项目已有的 PyYAML + 标准库，不引入 markdown-it 等。前端不引入 UI 库（用户技术约束：React + TS + Tailwind，无 UI 库）。
2. **不越界到 #11**：`name-dict.json` 仅作为圣经派生产物维护内容，不建 SQLite、不提供 `/search-results`、不做 FTS。#11 再接通。
3. **不越界到 #10-min / #12-full**：体检只做设定相关无歧义检查；不做完整一致性规则引擎、不做中文分句两版对比。
4. **不做 schema 迁移**：保持 `CURRENT_SCHEMA_VERSION` 不变，用目录/文件缺失自动创建兼容 S0 项目；架构要求迁移仅在 schemaVersion bump 时触发。
5. **幂等**：写操作（新增/更新/删除/重建）均带 `Idempotency-Key`，同键同请求返回首次结果，同键不同请求 409，与 S0 一致。
6. **派生物只读**：不暴露任何对派生物文件的直写 API；前端「重新生成」是从圣经重建，不是编辑派生物。
7. **前端范围控制**：本次前端为最小可触达视图，完整 BibleEditor 结构化编辑器（字段动态表单、引用可视化选择、别名管理）留待下一节点，不在本计划膨胀范围。
8. **事务粒度**：单次设定写 = 圣经 + 9 个派生物/词典文件在一个 journal 事务。即使只改一个人物，也重建全部派生物（保证 sourceHash 全局一致），性能在 S1 数据量下可接受；性能优化留到出现瓶颈时。

## 五、验证

- 单元：`pytest tests/unit/test_bible.py -q` — 圣经格式往返、校验、派生渲染、名称词典。
- 集成：`pytest tests/integration/test_settings_api.py -q` — CRUD、同事务原子性、体检、跨项目隔离、路径逃逸。
- 恢复：`pytest tests/recovery/test_bible_journal_failures.py -q` — journal 中断、第三 hash。
- 全量回归：`pytest tests/unit tests/integration tests/recovery -q` 不破坏 S0 74 项基线。
- 前端：`cd frontend; npx vitest run; npx tsc --noEmit`。
- 手工冒烟：启动桌面应用，打开项目 → 设定面板新增世界观/人物/时间线条目 → 查看 `圣经.md` 与派生物落盘 → 修改条目确认派生物同步 → 手改派生物后体检标过期 → 重新生成恢复一致。

## 六、风险与处理

| 风险 | 处理 |
| --- | --- |
| 圣经格式未来需调整影响下游解析 | 格式在架构文档固化；解析器与序列化器同文件维护，往返测试锁定契约，变更需同步 bump 文档与测试基线 |
| 单次事务写 9 个文件在大圣经下变慢 | S1 数据量可控；先保证正确性，性能纳入后续 #11 索引阶段统一评估 |
| 前端最小视图被误解为完整设定编辑器 | 计划与 UI 明确标注「基础编辑，完整结构化编辑器下一阶段」，不做假按钮 |
| 与后续 #5/#11/#24 接口冲突 | SettingService 与 BibleRepository 保持领域纯净，#5/#11 以读取 facade 接入，不改写入口；API 路径预留 `/projects/{id}/bible` 命名空间 |
| S0 旧项目打开失败 | 目录创建失败降级只读而非崩溃；空圣经骨架不触发派生，避免空内容生成坏文件 |
