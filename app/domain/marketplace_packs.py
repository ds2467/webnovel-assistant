"""Built-in declarative template packs shipped with the local marketplace."""

from __future__ import annotations

from app.contracts.marketplace import (
    PluginKnowledgeItem,
    PluginPackage,
    PluginPromptItem,
)
from app.domain.methodology_packs import methodology_packs


def builtin_packs() -> list[PluginPackage]:
    return _starter_packs() + methodology_packs()


def _starter_packs() -> list[PluginPackage]:
    return [
        PluginPackage(
            id="suspense-starter",
            name="悬疑开篇模板包",
            version="1.0.0",
            author="拾墨官方",
            description="面向悬疑、推理与惊悚题材的开篇模板：三章钩子大纲、雨夜开场提示词，以及线索公平性检查卡。",
            kind="template",
            tags=["悬疑", "开篇", "大纲"],
            prompts=[
                PluginPromptItem(
                    title="悬疑黄金三章大纲",
                    category="大纲",
                    content=(
                        "请为一部悬疑长篇设计黄金三章大纲。\n"
                        "已知：题材={{题材}}，主角={{主角}}，核心谜团={{核心谜团}}。\n"
                        "要求：第一章在 300 字内抛出异常事件并给出迫近的时限；"
                        "第二章让主角首次主动试探并发现一条不可靠线索；"
                        "第三章揭开第一层小真相，同时把更大的疑问抛给读者。\n"
                        "每章给出：场景、冲突、线索、结尾钩子与预计字数。"
                    ),
                ),
                PluginPromptItem(
                    title="雨夜开场氛围描写",
                    category="开头",
                    content=(
                        "写一段 500 字以内的悬疑开场，背景是雨夜。\n"
                        "只使用可见、可听、可触摸的细节，不直接解释人物过去；"
                        "在段落结尾放入一处与日常不符的小异常，让读者产生疑问。\n"
                        "人物：{{主角}}；地点：{{地点}}；异常物：{{异常物}}。"
                    ),
                ),
            ],
            knowledge_cards=[
                PluginKnowledgeItem(
                    title="悬念钩子清单",
                    tag="悬疑",
                    content=(
                        "每章结尾至少保留一个未回答的问题：\n"
                        "1. 信息钩子：读者知道但主角不知道。\n"
                        "2. 选择钩子：主角必须在两个坏结果间做决定。\n"
                        "3. 时限钩子：某件事将在明确时间点发生。\n"
                        "4. 反转钩子：刚建立的认知被一条细节推翻。\n"
                        "检查：钩子是否来自本章已有信息，而不是临时空降。"
                    ),
                ),
                PluginKnowledgeItem(
                    title="线索公平性检查",
                    tag="悬疑",
                    content=(
                        "揭晓谜底前回查三条规则：\n"
                        "1. 关键线索至少在揭晓前两章出现过一次。\n"
                        "2. 误导线索必须有合理解释，不能靠隐瞒叙述者视角。\n"
                        "3. 读者掌握的线索应足以在揭晓时产生“原来如此”而非“从未见过”。\n"
                        "把线索按首次出现章节、载体、是否被主角注意列成清单。"
                    ),
                ),
            ],
        ),
        PluginPackage(
            id="romance-beats",
            name="感情线节奏模板包",
            version="1.0.0",
            author="拾墨官方",
            description="整理感情线推进节拍、关系升温场景与双向动机检查，适合言情与都市情感题材。",
            kind="template",
            tags=["言情", "感情线", "节奏"],
            prompts=[
                PluginPromptItem(
                    title="感情线阶段节拍表",
                    category="大纲",
                    content=(
                        "为男女主的感情线设计 6 个阶段：陌生、被迫靠近、交换秘密、"
                        "误会或立场冲突、选择彼此、关系确认。\n"
                        "每个阶段写出：触发事件、双方各自想要什么、关系变化、"
                        "一个能体现变化的小动作、阶段结尾的情绪钩子。\n"
                        "人物设定：{{人物设定}}；故事主线：{{故事主线}}。"
                    ),
                ),
                PluginPromptItem(
                    title="关系升温对白打磨",
                    category="对白",
                    content=(
                        "润色下面这段对话，让双方在信息交锋中透露好感，但不要直接说“喜欢”。\n"
                        "要求：一人主动试探，一人用回避或转移话题回应；每句不超过 30 字；"
                        "加入一个与场景物件有关的动作细节。\n"
                        "原对话：{{原对话}}"
                    ),
                ),
            ],
            knowledge_cards=[
                PluginKnowledgeItem(
                    title="感情线双向动机",
                    tag="感情线",
                    content=(
                        "读者相信一段关系，需要同时看见两边的理由：\n"
                        "- 对方身上什么特质回应了角色的缺失？\n"
                        "- 角色为了这段关系放弃了什么具体利益？\n"
                        "- 如果关系失败，角色最怕失去什么？\n"
                        "每推进一次关系，就补强至少一边的动机。"
                    ),
                ),
                PluginKnowledgeItem(
                    title="甜点与冲突交替节奏",
                    tag="感情线",
                    content=(
                        "稳定推进公式：靠近（甜点）→ 外部事件打断 → 内部误会放大 → "
                        "主动解释或行动 → 关系小幅升级。\n"
                        "注意：连续两章只撒糖会让冲突失去重量；连续两章误会则会让读者疲劳。"
                    ),
                ),
            ],
        ),
        PluginPackage(
            id="submission-kit",
            name="投稿材料模板包",
            version="1.0.0",
            author="拾墨官方",
            description="搭配投稿管理使用：简介文案、编辑沟通话术、投稿前检查清单与退稿复盘卡。",
            kind="template",
            tags=["投稿", "简介", "清单"],
            prompts=[
                PluginPromptItem(
                    title="作品简介文案生成",
                    category="投稿",
                    content=(
                        "根据以下信息写出 120 字以内的作品简介：书名={{书名}}，"
                        "主角={{主角}}，核心冲突={{核心冲突}}，卖点={{卖点}}。\n"
                        "结构：一句话主角处境 → 一件事打破平衡 → 主角必须面对的核心难题 → "
                        "结尾留下悬念。不要罗列设定，不要使用空泛形容词。"
                    ),
                ),
                PluginPromptItem(
                    title="投稿沟通短消息",
                    category="投稿",
                    content=(
                        "帮我写一条发给平台编辑的投稿消息，控制在 150 字以内。\n"
                        "需要包含：作品名、题材标签、预计篇幅、已写字数、一句话卖点、"
                        "前三章主要内容，以及礼貌的回复期待。\n"
                        "语气专业克制，不夸大成绩。作品信息：{{作品信息}}"
                    ),
                ),
            ],
            knowledge_cards=[
                PluginKnowledgeItem(
                    title="投稿前材料检查清单",
                    tag="投稿",
                    content=(
                        "提交前逐项确认：\n"
                        "1. 书名与简介已定稿，简介 150 字以内且不含剧透结局。\n"
                        "2. 正文前三章已清理错别字、标点与重复段落。\n"
                        "3. 大纲能说清主线、感情线或成长线的关键节点。\n"
                        "4. 平台投稿规则已确认（字数、格式、是否禁止一稿多投）。\n"
                        "5. 投稿记录已登记平台、日期、对接编辑与回复期限。"
                    ),
                ),
                PluginKnowledgeItem(
                    title="退稿复盘卡",
                    tag="投稿",
                    content=(
                        "收到退稿后先不急着改稿，记录四项：\n"
                        "1. 对方给出的理由（原文）与投稿周期。\n"
                        "2. 该平台近期的题材偏好是否与本作匹配。\n"
                        "3. 前三章是否在前 300 字出现明确冲突与卖点。\n"
                        "4. 下一轮投稿准备替换或强化的一个具体问题。\n"
                        "避免一次同时大改所有设定，保持一次只验证一个假设。"
                    ),
                ),
            ],
        ),
    ]