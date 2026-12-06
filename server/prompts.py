"""产品知识视频提示词构建：先选领域，再选内容主题。"""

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

GENERIC_TOPICS = {
    "GENERAL": "通用产品操作",
}

AUDIENCES = {
    "newbie": "刚接触该产品的新员工，缺少操作经验",
    "keyuser": "日常使用该产品的业务关键用户",
    "consultant": "产品实施顾问与内部顾问",
    "manager": "关注流程与管控点的管理层",
}

LANGUAGES = {
    "zh": "中文",
    "en": "英文",
}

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
    duration = int(job.get("duration") or 90)

    requirement = prompt or (
        "围绕材料中的核心内容，按真实操作顺序讲清楚关键步骤、关键参数与注意事项。"
    )

    if has_material and material_is_file:
        material_hint = "【材料】原始材料以文档附件形式随本条消息提交，请完整读取，并以材料中的流程、步骤、参数和结论为准。"
    elif has_material:
        material_hint = "【材料】原始材料正文见后续文本块，请完整读取，并以材料中的流程、步骤、参数和结论为准。"
    else:
        material_hint = domain["no_material_hint"]

    return f"""你正在为{domain["product_noun"]}制作一条知识讲解视频，请完成脚本编写、画面设计与旁白配音。

【视频主题】{title}
【所属领域】{domain["label"]}
【内容主题】{domain["topics"][topic_key]}
【目标受众】{audience_label(job.get("audience", "keyuser"))}
【目标时长】约 {duration} 秒
【视频语言】{language_label(job.get("language", "zh"))}

【讲解要求】
{requirement}

【专业度要求】
{domain["guidance"]}

【叙事结构】
- 开场：用一句话说明这条视频解决什么业务问题。
- 主体：分步骤演示，每一步讲清「做什么、为什么、注意什么」。
- 结尾：总结关键步骤清单，并给出 1–2 条实务提醒。

【画面与版式】
- 16:9 横版，画面简洁、专业，适合企业内训与客户培训。
- 关键步骤配清晰的字幕标题，避免大面积文字堆叠。
- 需要示意界面或设备时，使用简洁的示意图表达关键位置和操作路径，不要伪造真实系统截图或设备实拍。

{material_hint}"""
