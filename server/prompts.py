"""产品知识视频提示词构建：先选领域，再选内容主题。"""

from typing import Any

VIDEO_KINDS = {"mp4", "avi", "mov"}

SAP_TOPICS = {
    "FI": "FI 财务会计（总账、应收应付、资产会计）",
    "CO": "CO 管理会计（成本中心、利润中心、产品成本）",
    "MM": "MM 物料管理（采购、库存、发票校验）",
    "SD": "SD 销售与分销（销售订单、交货、开票）",
    "PP": "PP 生产计划（物料需求计划、生产订单）",
    "HCM": "HCM 人力资源（组织管理、人事事务）",
    "ABAP": "ABAP 开发（报表、增强、接口）",
    "BASIS": "BASIS 运维（系统管理、权限、传输）",
    "GENERAL": "SAP 跨模块端到端业务流程",
}

VEHICLE_TOPICS = {
    "DRIVE": "启动与基础驾驶",
    "CHARGE": "充电与续航管理",
    "COCKPIT": "车机与智能座舱",
    "ADAS": "智能驾驶辅助",
    "SERVICE": "保养与故障处理",
    "GENERAL": "汽车全场景操作",
}

MEDICAL_TOPICS = {
    "STARTUP": "开机自检与准备",
    "OPERATION": "标准操作流程",
    "PARAM": "参数设置与调整",
    "MAINT": "清洁与日常维护",
    "TROUBLE": "故障处理与安全",
    "GENERAL": "设备全流程操作",
}

FIRE_TOPICS = {
    "EXTINGUISHER": "灭火器使用与检查",
    "HYDRANT": "消防栓与供水",
    "ALARM": "火灾报警系统",
    "ESCAPE": "应急疏散与逃生",
    "INSPECT": "日常巡检与维护",
    "GENERAL": "消防设备综合操作",
}

MOBILE_TOPICS = {
    "CAMERA": "拍照与影像新功能",
    "AI": "AI 智能与助手功能",
    "SYSTEM": "系统设置与个性化",
    "EFFICIENCY": "快捷手势与效率操作",
    "CONNECT": "连接与多设备协同",
    "PRIVACY": "隐私与安全设置",
    "GENERAL": "手机全场景功能操作",
}

GENERIC_TOPICS = {
    "GENERAL": "通用产品操作",
}

AUDIENCES = {
    "newbie": "刚接触该产品的新员工，缺少操作经验",
    "keyuser": "日常使用该产品的业务关键用户",
    "consultant": "产品实施顾问与内部顾问",
    "manager": "关注流程与管控点的管理层",
    "consumer": "普通手机用户或刚入手新机的用户，不熟悉功能入口",
    "clerk": "门店导购与客服人员，需要向顾客快速演示功能",
}

LANGUAGES = {
    "zh": "中文",
    "en": "英文",
}

ASPECTS = {
    "16:9": "横版 16:9",
    "9:16": "竖版 9:16",
}

RESOLUTIONS = {
    "480p": "480P",
    "720p": "720P",
    "1080p": "1080P",
}

RESOLUTION_SIZES = {
    ("16:9", "480p"): "854×480",
    ("16:9", "720p"): "1280×720",
    ("16:9", "1080p"): "1920×1080",
    ("9:16", "480p"): "480×854",
    ("9:16", "720p"): "720×1280",
    ("9:16", "1080p"): "1080×1920",
}

FPS_OPTIONS = (24, 30, 60)
DEFAULT_ASPECT = "16:9"
DEFAULT_RESOLUTION = "720p"
DEFAULT_FPS = 30

STYLES = {
    "standard": {
        "label": "标准讲解",
        "hint": "表达自然、重点清晰，兼顾信息密度与观看体验。",
    },
    "professional": {
        "label": "专业严谨",
        "hint": "用词准确、逻辑严谨，突出专业术语与规范表述。",
    },
    "lively": {
        "label": "轻松活泼",
        "hint": "语气亲切、节奏明快，适当使用口语化表达与生动比喻。",
    },
    "concise": {
        "label": "简洁高效",
        "hint": "直奔主题、减少铺垫，用最短时间讲清关键信息。",
    },
    "practical": {
        "label": "实操演示",
        "hint": "以操作步骤为主线，边演示边讲解，突出每一步的动作与反馈。",
    },
    "story": {
        "label": "案例故事",
        "hint": "用真实场景或案例串联知识点，通过问题引入与解决过程增强代入感。",
    },
    "interactive": {
        "label": "互动问答",
        "hint": "以提问与回答的方式推进内容，设置设问和自问自答，引导观众思考。",
    },
}
DEFAULT_STYLE = "standard"

SAP_GUIDANCE = """1. 只使用材料中出现的流程、事务代码（T-Code）、字段、单据类型和结论；材料未覆盖的内容不要臆造。
2. 涉及 SAP 界面时，保留事务代码、字段名、按钮名的英文原文，并在旁白或字幕中用中文解释其含义。
3. 严格按真实操作顺序组织：业务背景 → 进入路径 → 逐步操作 → 关键字段与校验 → 结果确认 → 常见错误与提示。
4. 同一术语全片保持一致；数字、单位、组织层级、单据类型必须与材料一致。
5. 旁白与字幕内容一致，语速适中，适合企业培训场景。"""

GENERIC_GUIDANCE = """1. 只使用材料中出现的操作步骤、产品/功能名称、参数、规格和安全要求；材料未覆盖的内容不要臆造。
2. 涉及设备面板、按钮、菜单或指示灯时，保留产品上的原文标识，并在旁白或字幕中用中文解释其含义。
3. 严格按真实使用顺序组织：使用场景与准备 → 操作/使用步骤 → 参数与状态确认 → 安全注意事项 → 常见问题与处理。
4. 同一术语全片保持一致；型号、数字、单位、参数范围必须与材料一致。
5. 旁白与字幕内容一致，语速适中，适合产品培训场景。"""

MOBILE_GUIDANCE = """1. 只使用材料、截图或功能视频中出现的功能名称、入口路径（如「设置 > 隐私 > 权限管理」）、菜单/按钮原文、适用机型和系统版本；未出现的信息不要臆造。
2. 每一步必须包含三要素：入口路径、点击位置、预期界面反馈；步骤顺序与截图/视频上传顺序或材料描述保持一致。
3. 涉及手机界面时保留界面上的原文名称，并在旁白或字幕中用中文解释其作用。
4. 开场说明前置条件（机型、系统版本、是否需要登录/联网/授权权限）。
5. 面向普通手机用户，语言口语化、短句、节奏快，避免内部术语；同一名称全片保持一致。"""

DEFAULT_NARRATIVE = """- 开场：用一句话说明这条视频解决什么业务问题。
- 主体：分步骤演示，每一步讲清「做什么、为什么、注意什么」。
- 结尾：总结关键步骤清单，并给出 1–2 条实务提醒。"""

DEFAULT_VISUAL = """- 画面简洁、专业，适合企业内训与客户培训。
- 关键步骤配清晰的字幕标题，避免大面积文字堆叠。
- 需要示意界面或设备时，使用简洁的示意图表达关键位置和操作路径，不要伪造真实系统截图或设备实拍。"""

MOBILE_NARRATIVE = """- 开场：用真实使用痛点引出新功能价值，并说明前置条件。
- 主体：先给出完整入口路径，再逐步演示操作，每一步讲清「点哪里、会看到什么、下一步做什么」。
- 对比：展示操作前后的效果对比或典型使用场景。
- 结尾：用一句话总结步骤清单，并提醒适用机型、系统版本或注意事项。"""

MOBILE_VISUAL = """- 画面明快、节奏紧凑，字幕大而清晰。
- 使用简洁的手机界面示意图还原关键页面，用高亮圈、手指动效和步骤编号标出点击位置。
- 若提供了手机功能截图或功能视频，以其中的界面布局、菜单与按钮原文及位置为准；未提供截图或视频的界面使用简洁示意图，不要伪造真实系统截图或设备实拍。"""

ASPECT_VISUAL = {
    "16:9": "版式固定为横版 16:9，所有画面构图、字幕与动效均按该比例制作。",
    "9:16": "版式固定为竖版 9:16，所有画面构图、字幕与动效均按该比例制作。",
}

DOMAINS = {
    "sap": {
        "label": "SAP 软件",
        "product_noun": "SAP 系统",
        "title_hint": "例如：采购订单创建（ME21N）标准流程",
        "prompt_hint": "例如：以采购订单创建为例，重点讲清 ME21N 的字段填写顺序、校验规则和常见报错。",
        "presets": [
            {
                "label": "采购订单 ME21N",
                "text": "以采购订单创建为例，重点讲清 ME21N 的字段填写顺序、供应商与物料主数据校验、保存后的单据状态，以及常见报错的处理方式。",
            },
            {
                "label": "成本中心月结",
                "text": "讲清成本中心月结的完整步骤：费用归集、分摊分配、差异分析，以及月结前需要检查的关键数据。",
            },
            {
                "label": "销售到收款",
                "text": "从销售订单 VA01 到交货 VL01N 再到开票 VF01，完整演示销售到收款流程，说明每一步的单据流转和状态变化。",
            },
        ],
        "topics": SAP_TOPICS,
        "default_topic": "GENERAL",
        "guidance": SAP_GUIDANCE,
        "no_material_hint": "【材料】本次没有上传材料，请基于 SAP 标准业务流程与通用最佳实践组织内容；不确定的信息不要臆造。",
    },
    "vehicle": {
        "label": "汽车操作",
        "product_noun": "汽车产品",
        "title_hint": "例如：新能源车充电操作与异常处理",
        "prompt_hint": "例如：以家用新能源车为例，讲清充电前准备、充电枪连接、充电中状态查看与异常处理。",
        "presets": [
            {
                "label": "充电操作",
                "text": "以家用新能源车为例，讲清充电前准备、充电枪连接、充电中状态查看，以及充电异常的排查与处理。",
            },
            {
                "label": "仪表警示灯",
                "text": "讲清仪表盘常见警示灯的含义与处理方式：从指示灯颜色分级讲到典型故障灯亮起后的应对步骤。",
            },
            {
                "label": "自适应巡航",
                "text": "演示自适应巡航的开启条件、设定车速与跟车距离、临时接管和退出方式，并说明使用中的安全注意事项。",
            },
        ],
        "topics": VEHICLE_TOPICS,
        "default_topic": "GENERAL",
        "guidance": GENERIC_GUIDANCE,
        "no_material_hint": "【材料】本次没有上传材料，请基于汽车行业的通用操作规范与最佳实践组织内容；不确定的信息不要臆造。",
    },
    "medical": {
        "label": "医疗器械",
        "product_noun": "医疗设备",
        "title_hint": "例如：监护仪开机自检与日常维护",
        "prompt_hint": "例如：从开机自检讲起，说明自检项目、指示灯判读和异常处理。",
        "presets": [
            {
                "label": "开机自检",
                "text": "从设备开机讲起，说明自检项目、指示灯状态判读、耗材/附件检查，以及自检不通过时的处理方式。",
            },
            {
                "label": "标准操作",
                "text": "按真实临床使用顺序演示设备标准操作流程：患者/样本准备、参数选择、执行操作、结果确认与关机。",
            },
            {
                "label": "日常维护",
                "text": "讲清设备的日常清洁、消毒、易耗件更换与周期保养要点，并强调操作中的感染控制与安全规范。",
            },
        ],
        "topics": MEDICAL_TOPICS,
        "default_topic": "GENERAL",
        "guidance": GENERIC_GUIDANCE,
        "no_material_hint": "【材料】本次没有上传材料，请基于医疗器械的通用操作规范与安全要求组织内容；不确定的信息不要臆造。",
    },
    "fire": {
        "label": "消防设备",
        "product_noun": "消防设备",
        "title_hint": "例如：手提式灭火器检查与使用",
        "prompt_hint": "例如：演示干粉灭火器的检查与使用要领，说明适用火灾类型和安全距离。",
        "presets": [
            {
                "label": "灭火器使用",
                "text": "演示手提式干粉灭火器的检查与使用：提、拔、握、压的操作要领，适用火灾类型与安全距离。",
            },
            {
                "label": "消火栓操作",
                "text": "讲清室内消火栓的组成、开箱取带、连接水枪、开阀供水的完整步骤与两人配合要点。",
            },
            {
                "label": "火灾报警",
                "text": "说明火灾报警系统的日常状态判读、火警与故障的区别、报警后的确认与处置流程。",
            },
        ],
        "topics": FIRE_TOPICS,
        "default_topic": "GENERAL",
        "guidance": GENERIC_GUIDANCE,
        "no_material_hint": "【材料】本次没有上传材料，请基于消防设备的通用操作规范与安全要求组织内容；不确定的信息不要臆造。",
    },
    "mobile": {
        "label": "手机功能说明",
        "product_noun": "手机",
        "title_hint": "例如：AI 消除路人怎么用（拍照新功能）",
        "prompt_hint": "例如：讲清入口在哪、每一步点哪里、效果前后对比和适用机型。",
        "default_audience": "consumer",
        "default_aspect": "9:16",
        "presets": [
            {
                "label": "AI 消除路人",
                "text": "以手机相册的 AI 消除功能为例，从打开相册选图、进入编辑、选择 AI 消除、圈选路人到生成效果对比，完整演示每一步点击位置与界面反馈。",
            },
            {
                "label": "新拍照功能首发",
                "text": "介绍系统更新后新增的拍照功能，讲清入口位置、开启方式、关键选项、拍摄效果对比以及适用机型和系统版本。",
            },
            {
                "label": "换机数据迁移",
                "text": "讲清两台手机之间数据迁移的准备、连接方式、选择数据类型和迁移后检查，并提醒迁移中的常见注意事项。",
            },
        ],
        "topics": MOBILE_TOPICS,
        "default_topic": "GENERAL",
        "guidance": MOBILE_GUIDANCE,
        "narrative": MOBILE_NARRATIVE,
        "visual": MOBILE_VISUAL,
        "no_material_hint": "【材料】本次没有上传讲解材料、功能截图或功能视频，请基于该功能的通用操作路径组织内容；不确定的入口、菜单名称和适用机型不要臆造，并在旁白或字幕中提醒「具体入口以实际机型和系统版本为准」。",
    },
    "other": {
        "label": "其他通用产品",
        "product_noun": "产品",
        "title_hint": "例如：产品基础操作入门",
        "prompt_hint": "例如：讲清产品的准备、基础操作步骤和常见问题处理。",
        "presets": [
            {
                "label": "产品使用入门",
                "text": "从零开始讲清产品的安装/准备、基础操作、关键状态确认和常见问题处理。",
            },
            {
                "label": "故障排查",
                "text": "按现象 → 原因 → 处理 → 验证的顺序讲清常见故障的排查思路与处理步骤。",
            },
        ],
        "topics": GENERIC_TOPICS,
        "default_topic": "GENERAL",
        "guidance": GENERIC_GUIDANCE,
        "no_material_hint": "【材料】本次没有上传材料，请基于该产品的通用操作规范与最佳实践组织内容；不确定的信息不要臆造。",
    },
}

DEFAULT_DOMAIN = "sap"


def resolve(domain_code: str | None, topic_code: str | None) -> tuple[str, str]:
    """把外部传入的领域/主题归一化为合法值。"""
    domain_key = domain_code if domain_code in DOMAINS else DEFAULT_DOMAIN
    domain = DOMAINS[domain_key]
    topic_key = topic_code if topic_code in domain["topics"] else domain["default_topic"]
    return domain_key, topic_key


def topic_label(domain_code: str | None, topic_code: str | None) -> str:
    domain_key, topic_key = resolve(domain_code, topic_code)
    return DOMAINS[domain_key]["topics"][topic_key]


def audience_label(code: str) -> str:
    return AUDIENCES.get(code, AUDIENCES["keyuser"])


def language_label(code: str) -> str:
    return LANGUAGES.get(code, LANGUAGES["zh"])


def resolve_aspect(domain_code: str | None, aspect_code: str | None) -> str:
    """归一化版式；缺省时按领域默认版式。"""
    if aspect_code in ASPECTS:
        return aspect_code
    domain_key, _ = resolve(domain_code, None)
    default = DOMAINS[domain_key].get("default_aspect", DEFAULT_ASPECT)
    return default if default in ASPECTS else DEFAULT_ASPECT


def resolve_resolution(code: str | None) -> str:
    key = (code or "").strip().lower()
    return key if key in RESOLUTIONS else DEFAULT_RESOLUTION


def resolve_fps(raw: Any) -> int:
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return DEFAULT_FPS
    return value if value in FPS_OPTIONS else DEFAULT_FPS


def resolve_style(code: str | None) -> str:
    key = (code or "").strip().lower()
    return key if key in STYLES else DEFAULT_STYLE


def domain_options() -> list[dict]:
    """前端 /api/meta 使用的领域配置。"""
    options = []
    for key, domain in DOMAINS.items():
        options.append(
            {
                "value": key,
                "label": domain["label"],
                "title_hint": domain["title_hint"],
                "prompt_hint": domain["prompt_hint"],
                "presets": domain["presets"],
                "default_topic": domain["default_topic"],
                "default_audience": domain.get("default_audience", "keyuser"),
                "default_aspect": domain.get("default_aspect", DEFAULT_ASPECT),
                "topics": [
                    {"value": topic_key, "label": label}
                    for topic_key, label in domain["topics"].items()
                ],
            }
        )
    return options


def build_instruction(job: dict, has_material: bool, material_is_file: bool) -> str:
    domain_key, topic_key = resolve(job.get("domain"), job.get("topic"))
    domain = DOMAINS[domain_key]
    title = (job.get("title") or f"{domain['product_noun']}操作讲解").strip()
    prompt = (job.get("prompt") or "").strip()
    raw_duration = job.get("duration")
    duration = int(raw_duration) if raw_duration is not None else 90
    if duration > 0:
        duration_line = f"【目标时长】约 {duration} 秒"
    else:
        duration_line = "【目标时长】自适应：根据材料内容、步骤数量与讲解节奏自行决定最合适的时长，不设固定目标"

    requirement = prompt or (
        "围绕材料中的核心内容，按真实操作顺序讲清楚关键步骤、关键参数与注意事项。"
    )

    attachments = job.get("screenshots") or []
    videos = [item for item in attachments if (item.get("kind") or "").lower() in VIDEO_KINDS]
    shots = [item for item in attachments if (item.get("kind") or "").lower() not in VIDEO_KINDS]
    if has_material and material_is_file:
        material_hint = "【材料】原始材料以文档附件形式随本条消息提交，请完整读取，并以材料中的流程、步骤、参数和结论为准。"
    elif has_material:
        material_hint = "【材料】原始材料正文见后续文本块，请完整读取，并以材料中的流程、步骤、参数和结论为准。"
    elif shots or videos:
        material_hint = ""
    else:
        material_hint = domain["no_material_hint"]
    if shots:
        shot_hint = (
            f"【截图】随消息提交了 {len(shots)} 张手机功能界面截图，按上传顺序编号（图1、图2…），"
            "部分截图可能附带图片说明。请逐张读取，结合截图内容、上传顺序和图片说明判断其对应步骤；"
            "一张图可对应多个步骤，多张图也可对应同一步骤，图片说明仅作辅助线索，截图内容仍是界面布局、"
            "菜单与按钮原文及位置的依据；截图未覆盖的信息不要臆造。"
        )
        material_hint = "\n".join(part for part in (material_hint, shot_hint) if part)
    if videos:
        video_hint = (
            f"【功能视频】随消息提交了 {len(videos)} 个手机功能操作演示视频（MP4/AVI/MOV），按上传顺序编号（视频1、视频2…），"
            "部分视频可能附带说明。请完整读取视频中的操作步骤、界面布局、入口路径、菜单与按钮原文及结果反馈，"
            "结合视频内容、上传顺序和说明组织讲解；视频未覆盖的信息不要臆造。"
        )
        material_hint = "\n".join(part for part in (material_hint, video_hint) if part)

    narrative = domain.get("narrative") or DEFAULT_NARRATIVE
    visual = domain.get("visual") or DEFAULT_VISUAL
    audience = job.get("audience") or domain.get("default_audience", "keyuser")
    aspect_key = resolve_aspect(domain_key, job.get("aspect"))
    resolution_key = resolve_resolution(job.get("resolution"))
    fps_value = resolve_fps(job.get("fps"))
    style = STYLES[resolve_style(job.get("style"))]
    size = RESOLUTION_SIZES[(aspect_key, resolution_key)]

    intro = (job.get("intro") or "").strip()
    usage_guide = (job.get("usage_guide") or "").strip()
    tips = (job.get("tips") or "").strip()
    content_parts = []
    if intro:
        content_parts.append(f"【功能简介】\n{intro}")
    if usage_guide:
        content_parts.append(f"【使用方法】\n{usage_guide}")
    if tips:
        content_parts.append(f"【温馨提示】\n{tips}")
    content_block = "\n\n".join(content_parts)

    return f"""你正在为{domain["product_noun"]}制作一条知识讲解视频，请完成脚本编写、画面设计与旁白配音。

【视频主题】{title}
【所属领域】{domain["label"]}
【内容主题】{domain["topics"][topic_key]}
【目标受众】{audience_label(audience)}
{duration_line}
【视频语言】{language_label(job.get("language", "zh"))}
【讲解风格】{style["label"]}：{style["hint"]}
【视频版式】{ASPECTS[aspect_key]}
【分辨率】{size}（{RESOLUTIONS[resolution_key]}）
【帧率】{fps_value} FPS

{content_block}
【讲解要求】
{requirement}

【专业度要求】
{domain["guidance"]}

【叙事结构】
{narrative}

【画面与版式】
- {ASPECT_VISUAL[aspect_key]}
{visual}

{material_hint}"""
