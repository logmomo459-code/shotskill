#!/usr/bin/env python3
"""ShotSkill AI 视频 Skill 工坊 v0.1，零依赖：python3 app.py -> http://127.0.0.1:8765
输入需求 -> 需求拆解 -> 双方案分镜(A稳妥/B创意) -> 首帧/逐镜头提示词 -> 模型选型 -> 验收清单
附多模型评测打分与生成问题四层诊断。本工具不假装生成视频，真实生成走 api_adapter.py。
"""
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

STYLES = {
    "luxury": {"name": "高级克制", "light": "柔和侧光缓慢扫过，低饱和，暗色背景，留白充足",
               "camera": "固定机位微推近，动作幅度小而稳",
               "audio": "同步音效：瓶盖轻响、衣料摩擦、环境静音，无旁白", "mood": "克制、安静、有呼吸感"},
    "energy": {"name": "活力种草", "light": "明亮自然光，色彩鲜活，高对比",
               "camera": "快速推近 + 轻微手持感，前 2 秒强钩子",
               "audio": "节奏感音乐卡点，产品音效放大，口播一句卖点", "mood": "明快、直接、有购买冲动"},
    "cinema": {"name": "电影叙事", "light": "窗边逆光，浅景深，胶片颗粒",
               "camera": "缓慢横移后拉全景，特写开场、全景收尾",
               "audio": "环境声铺底，关键动作点给同步音效，音乐渐入", "mood": "有故事感，情绪先行"},
}
# traits 仅作内部推荐排序（定性经验），不对外展示为分数；未实测模型不编评测分。
MODEL_PROFILES = {
    "jimeng": {"name": "即梦 Seedance", "measured": False,
        "pros": ["首帧锁定与人物一致性预期强", "微动作与缓慢运镜稳定", "中文提示词理解友好"],
        "cons": ["瓶身小字仍可能闪烁", "强钩子大动作需实测验证"],
        "fit": "固定机位、缓慢运镜、品牌精细交付（方案 A）", "unfit": "未经实测就承诺文字零瑕疵的交付",
        "mitigation": "首帧只留大字、文字面朝镜头；截首/中/尾帧查小字，必要时后期修原字清晰度。",
        "traits": {"lock": 5, "motion": 3, "text": 3, "audio": 3, "speed": 3, "cost": 3, "access": 5}},
    "doubao": {"name": "豆包", "measured": True,
        "pros": ["已实测两例均 78 分（降噪耳机、SANTAL 33 香水）", "生成快、一次成功、带同步音效", "声音卖点可视化执行好（戴上瞬间嘈杂消失）"],
        "cons": ["文字/logo 稳定性是实测短板（香水文字项 4/10、耳机 logo 漂移）", "带平台水印需后期处理", "结尾文案留白不足"],
        "fit": "快速验证节奏与声音、信息流创意版先行（方案 B）", "unfit": "品牌文字必须精确的精细交付定稿",
        "mitigation": "首帧只留大字无小字、减小文字区运动；后期只修原字清晰度不贴新标签；定稿换锁定强的模型对照实测。",
        "traits": {"lock": 3, "motion": 4, "text": 2, "audio": 5, "speed": 5, "cost": 5, "access": 5}},
    "kling": {"name": "可灵 Kling", "measured": False,
        "pros": ["动作幅度与物理感预期较好", "人物大动作与跟随运镜是强项方向"],
        "cons": ["人物长相跨镜头易漂移", "文字稳定性需实测"],
        "fit": "人物大动作、运动/服饰类创意版（方案 B）", "unfit": "无参考图锁定的多镜头人物一致性交付",
        "mitigation": "用首帧+参考图双锁定，动作拆段；逐镜头截帧比对长相与服装。",
        "traits": {"lock": 3, "motion": 5, "text": 2, "audio": 2, "speed": 3, "cost": 3, "access": 5}},
    "sora": {"name": "Sora", "measured": False,
        "pros": ["长镜头与物理一致性预期强", "复杂场景叙事能力方向突出"],
        "cons": ["国内可用性、成本与额度需先确认", "中文文字渲染未实测"],
        "fit": "复杂场景、长镜头叙事探索", "unfit": "国内即时交付、成本敏感的批量投放",
        "mitigation": "先确认可用渠道与单条成本，只跑 1 条对照，不把排期押在单一渠道上。",
        "traits": {"lock": 4, "motion": 5, "text": 2, "audio": 3, "speed": 2, "cost": 1, "access": 2}},
    "veo": {"name": "Veo", "measured": False,
        "pros": ["音画同步生成预期强", "同步音效与台词方向突出"],
        "cons": ["成本高", "国内可用性需确认", "中文文字未实测"],
        "fit": "音效/台词驱动、预算充足的精品短片", "unfit": "低成本批量验证与快速试错",
        "mitigation": "先用豆包等低成本模型验证分镜与节奏，定稿再小批量上 Veo 对照。",
        "traits": {"lock": 4, "motion": 4, "text": 2, "audio": 5, "speed": 2, "cost": 1, "access": 2}},
    "runway": {"name": "Runway", "measured": False,
        "pros": ["运镜控制预期强，camera movement 指令细", "适合明确镜头语言的创作"],
        "cons": ["中文文字渲染弱", "同步音效需后期补", "成本与可用性需确认"],
        "fit": "运镜驱动的氛围/转场镜头", "unfit": "中文品牌文字入画、依赖同步音效的成片",
        "mitigation": "文字后期合成、音效后期铺；画面只负责运镜与质感。",
        "traits": {"lock": 3, "motion": 4, "text": 1, "audio": 1, "speed": 3, "cost": 2, "access": 3}},
    "hailuo": {"name": "海螺 Hailuo（MiniMax）", "measured": False,
        "pros": ["人物表情与动作自然度是预期强项", "真人出镜类内容方向契合"],
        "cons": ["产品文字与锁定强度需实测", "同步音效能力需确认"],
        "fit": "真人表情/口播类种草内容", "unfit": "文字精确型产品特写交付（未经实测）",
        "mitigation": "先跑 1 条查表情与产品同框锁定，文字区减小运动。",
        "traits": {"lock": 3, "motion": 4, "text": 2, "audio": 2, "speed": 3, "cost": 3, "access": 4}},
    "luma": {"name": "Luma Dream Machine", "measured": False,
        "pros": ["镜头运动流畅预期好", "转场与氛围镜头方向契合"],
        "cons": ["人物/产品一致性需实测", "中文文字弱项预期"],
        "fit": "氛围镜头、转场、空镜", "unfit": "强锁定的人物+产品同框交付",
        "mitigation": "用作氛围段落而非主体段落，主体段换锁定强的模型。",
        "traits": {"lock": 2, "motion": 4, "text": 1, "audio": 1, "speed": 3, "cost": 3, "access": 3}},
    "pika": {"name": "Pika", "measured": False,
        "pros": ["特效与创意玩法多", "趣味短视频方向契合"],
        "cons": ["写实一致性与文字稳定性预期弱", "品牌质感需实测"],
        "fit": "特效镜头、趣味创意短片", "unfit": "写实品牌广告精细交付",
        "mitigation": "只承担特效段落，主体与文字段落换写实锁定强的模型。",
        "traits": {"lock": 2, "motion": 4, "text": 1, "audio": 2, "speed": 3, "cost": 3, "access": 3}},
    "pixverse": {"name": "PixVerse", "measured": False,
        "pros": ["模板与特效丰富", "快速出种草短片方向契合"],
        "cons": ["模板感可能削弱品牌独特性", "文字与一致性需实测"],
        "fit": "快速种草、模板化投放素材", "unfit": "强品牌调性与文字精确交付",
        "mitigation": "用自有首帧与锁定句压模板感，文字只留大字。",
        "traits": {"lock": 3, "motion": 4, "text": 2, "audio": 3, "speed": 4, "cost": 4, "access": 4}},
    "wan": {"name": "通义万相 Wan", "measured": False,
        "pros": ["开源生态与本地部署友好", "可自建工作流、批量可控"],
        "cons": ["本地部署需算力与调参", "开箱一致性需实测"],
        "fit": "自建工作流、批量生成管线", "unfit": "无算力条件下的即时交付",
        "mitigation": "先云端跑通对照评测，再评估本地部署投入。",
        "traits": {"lock": 3, "motion": 3, "text": 2, "audio": 1, "speed": 2, "cost": 4, "access": 4}},
    "vidu": {"name": "Vidu", "measured": False,
        "pros": ["角色一致性与多主体参考是预期卖点", "IP 角色类内容方向契合"],
        "cons": ["产品文字稳定性需实测", "同步音效需确认"],
        "fit": "IP 角色、多主体同框内容", "unfit": "未经实测的文字精确交付",
        "mitigation": "用多参考图锁定角色与产品，先跑 1 条查同框一致性。",
        "traits": {"lock": 4, "motion": 3, "text": 2, "audio": 2, "speed": 3, "cost": 3, "access": 4}},
    "hunyuan": {"name": "腾讯混元 Hunyuan", "measured": False,
        "pros": ["中文理解与国内生态接入方便", "国内平台分发链路契合"],
        "cons": ["视频生成上限与一致性需实测", "文字稳定性未验证"],
        "fit": "国内平台分发、中文语境内容", "unfit": "未经实测的高端品牌交付承诺",
        "mitigation": "先同表对照跑 1 条，用评测数据决定是否进主力名单。",
        "traits": {"lock": 3, "motion": 3, "text": 3, "audio": 2, "speed": 3, "cost": 4, "access": 5}},
}
MODELS = {k: (v["name"], ("；".join(v["pros"][:2]) + "。短板：" + v["cons"][0] + "。"
                          + ("（已实测）" if v["measured"] else "（预期，未实测）")))
          for k, v in MODEL_PROFILES.items()}


def public_profile(key):
    v = MODEL_PROFILES[key]
    return {"key": key, "name": v["name"], "measured": v["measured"],
            "label": "已实测" if v["measured"] else "预期，未实测",
            "pros": v["pros"], "cons": v["cons"], "fit": v["fit"],
            "unfit": v["unfit"], "mitigation": v["mitigation"]}


DIAG = {
    "scale": "问题层级：首帧 / 指令层，不是视频模型层。\n原因：首帧里产品与手比例已不真实，模型只会延续错误。\n修复：回首帧按真实尺寸缩小产品（先缩 15-28% 对照），自然握持，再图生视频。\n复测：只改首帧比例一个变量。",
    "face": "问题层级：指令层 + 模型层。\n原因：未显式锁定，或动作过大导致重绘。\n修复：首句锁定长相/发型/服装；减小动作；用首帧图生视频。\n复测：同一首帧，只改锁定句与动作幅度。",
    "text": "问题层级：模型层（文字渲染通病）。\n原因：小字运动中被逐帧重绘。\n修复：减小运动、文字面朝镜头；写明文字内容；后期只修复原字清晰度，不整张贴新标签。\n复测：截首/中/尾三帧放大检查。",
    "motion": "问题层级：指令层。\n原因：一段话堆多个动作，模型无法排序。\n修复：按时间轴拆分，每段一个主动作 + 一个运镜，写明速度。\n复测：只改时间轴写法。",
    "color": "问题层级：指令层。\n原因：光影描述带暖色倾向，或参考图偏色。\n修复：中性色温、肤色不发红不过橙；以参考图校准。\n复测：同首帧对比肤色与背景。",
    "fail": "问题层级：流程 / 工具层。\n原因：额度触顶、参数超限、素材格式或服务繁忙。\n修复：确认额度与上限；降级时长/分辨率、只跑 1 条；记录原因，不盲目重试。\n复测：降级成功后逐步恢复参数。",
}
CATEGORY_ACT = {
    "数码产品": ("戴上/使用产品，卖点用前后对比演出来（如戴上瞬间嘈杂消失）", "环境声先行，关键动作瞬间声音变化，只剩清晰音乐，无旁白"),
    "香水 / 美妆": ("轻拿产品、文字面朝镜头，缓慢匀速", "瓶盖轻响、衣料摩擦、环境静音，无旁白"),
    "食品饮料": ("开封/倒入/咬下第一口，质感特写", "开封声、气泡声、咀嚼声放大，无旁白"),
    "腕表 / 珠宝": ("手腕转动让光线扫过表面，定格特写", "细微金属声、环境静音，无旁白"),
    "服饰时尚": ("转身/走动展示版型，面料自然摆动", "脚步与衣料声、节奏音乐，无旁白"),
    "家居生活": ("手触摸/使用产品，展示融入日常", "生活环境声、产品使用声，无旁白"),
}
DIMS = [("首帧锁定", 20), ("人物/产品一致性", 15), ("动作自然度", 15), ("运镜执行", 10),
        ("文字稳定性", 10), ("声音表现", 10), ("速度与成本", 10), ("一次成功率", 10)]

CATEGORY_HOOK = {
    "数码产品": ("嘈杂街头声浪轰炸的脸部特写，眉头紧皱", "戴上瞬间嘈杂声浪被抽走，世界安静，只剩清晰音乐，闭眼微笑", "声浪轰炸→瞬间静音→音乐涌入，强对比卡点，无旁白"),
    "香水 / 美妆": ("脸部特写，一道光扫过眼睛，视线抬起看向镜头", "镜头拉开，轻拿产品贴近颈侧，气息仿佛化作光雾扩散", "呼吸声放大、瓶盖轻响、音乐在扫光瞬间起，无旁白"),
    "食品饮料": ("冲刺/口渴状态特写，汗珠飞溅，呼吸急促", "拧开瓶盖气泡喷涌慢动作，仰头畅饮，水花在光下爆发", "脚步心跳→开盖气泡喷涌→畅饮声，音乐卡点爆发，无旁白"),
    "腕表 / 珠宝": ("微距特写，光线如刀锋扫过表盘/宝石切面，火彩闪烁", "手腕快速转动后骤停定格，光影在表面流动", "滴答声加速后骤停、金属轻响，无旁白"),
    "服饰时尚": ("背影转身甩镜，面料扬起占满画面", "迎面走来，版型随步伐摆动，镜头环绕半圈", "脚步与面料声、节奏音乐卡点，无旁白"),
    "家居生活": ("使用前的不便/杂乱状态特写，表情无奈", "产品介入瞬间画面焕然一新，手轻触展示质感", "环境声由嘈杂转舒缓、产品使用声放大，无旁白"),
}
NEGATIVE = "不要换脸、服装漂移、产品变形、文字乱码闪烁、多余手指、比例夸张、肤色发红过橙、水印。"


def split_time(total):
    a = max(2, round(total * 0.3))
    b = max(2, round(total * 0.4))
    return [(0, a), (a, a + b), (a + b, total)]


def _plan_text(plan, product, ratio, locks):
    shots = "\n".join(
        f"镜头 {i+1}（{s['time']}）{s['title']}：{s['visual']}；运镜：{s['camera']}；声音：{s['audio']}。"
        for i, s in enumerate(plan["shots"]))
    brief = (f"【{plan['name']}】{plan['tagline']}\n适用场景：{plan['scenario']}\n风险与成本：{plan['risk']}\n\n【分镜表】\n{shots}")
    prompts = (
        "【首帧提示词】（先定首帧，再图生视频）\n" + plan["first_frame_prompt"] + "\n\n"
        "【逐镜头图生视频提示词】\n"
        f"锁定句（每条都带）：严格保持首帧中的{locks}，不换脸、不变形、不改变产品外观与文字。\n"
        + "\n".join(plan["shot_prompts"])
        + f"\n\n【声音设计】\n{plan['audio']}\n\n【负面约束】\n{plan['negative']}")
    return brief, prompts


def recommend_model(category, style_key, plan_id, duration, ratio, locks, chosen_key):
    """按品类/风格/方案/规格/锁定元素智能推荐首选+备选，说明理由、缺点规避与成本条数。"""
    text_lock = any(w in (locks or "") for w in ("文字", "logo", "Logo", "标签", "品牌", "字样"))
    needs = {"lock": 2, "motion": 1, "text": 3 if text_lock else 1, "audio": 1,
             "speed": 1, "cost": 1, "access": 2}
    why_bits = []
    if plan_id == "A":
        needs["lock"] += 3; needs["text"] += 2
        why_bits.append("方案 A 低运动强锁定，首帧锁定与文字稳定权重最高")
    else:
        needs["motion"] += 3; needs["audio"] += 3; needs["speed"] += 2; needs["cost"] += 1
        why_bits.append("方案 B 强钩子+声音卡点，动作、同步音效与验证速度权重最高")
    if style_key == "luxury" or category in ("香水 / 美妆", "腕表 / 珠宝"):
        needs["lock"] += 2; needs["text"] += 1
        why_bits.append(f"品类「{category}」交付标准在质感与文字精确")
    if style_key == "energy" or category in ("食品饮料", "数码产品", "服饰时尚"):
        needs["motion"] += 1; needs["audio"] += 1
        why_bits.append(f"品类「{category}」靠状态对比与节奏取胜")
    if text_lock:
        why_bits.append("锁定元素含文字/logo，文字稳定性单列加权且设为否决项")
    if duration >= 15:
        needs["lock"] += 1
        why_bits.append(f"时长 {duration}s 偏长，一致性漂移风险上升")
    ranked = sorted(MODEL_PROFILES.items(),
                    key=lambda kv: -sum(kv[1]["traits"][k] * w for k, w in needs.items()))
    primary_key = ranked[0][0]
    alt_keys = [k for k, _ in ranked[1:3]]
    primary = public_profile(primary_key)
    reason = "；".join(why_bits) + f"。首选{primary['name']}：{primary['pros'][0]}，适合{primary['fit']}。"
    if not primary["measured"]:
        reason += "注意：该模型为预期判断、尚未实测，先按测试计划跑 1 条对照再定稿，不编分数。"
    cost_advice = ("成本/条数：先只跑 1 条验证锁定与文字，通过即交付；预留 1 条修正额度。"
                   if plan_id == "A" else
                   "成本/条数：先跑 1 条验证钩子与声音，预算按 2-3 条准备（翻车退方案 A 保底），后期修字时间计入总成本。")
    diffs = {}
    for key, v in MODEL_PROFILES.items():
        if key == primary_key:
            diffs[key] = f"你选的{v['name']}与智能推荐一致。"
        else:
            diffs[key] = (f"你手动选的{v['name']}（{'已实测' if v['measured'] else '预期，未实测'}）与推荐首选"
                          f"{primary['name']}不同：它的优点是{v['pros'][0]}，但短板是{v['cons'][0]}；"
                          f"适合{v['fit']}，不适合{v['unfit']}。若坚持使用，规避：{v['mitigation']}"
                          "并按同一测试计划对照跑 1 条，用评测数据决定。")
    return {"plan": plan_id, "primary": primary,
            "alternatives": [public_profile(k) for k in alt_keys],
            "reason": reason, "mitigation": primary["mitigation"],
            "cost_advice": cost_advice, "text_lock": text_lock,
            "chosen_key": chosen_key, "chosen_diff": diffs.get(chosen_key, ""),
            "diffs": diffs}


def build_test_plan(plan_id, advice, product, duration, ratio):
    m = advice["primary"]
    text_veto = advice["text_lock"]
    return {
        "plan": plan_id, "model": m["name"], "measured": m["measured"],
        "method": "对照法：固定同一首帧、同一简报/提示词、同一时长画幅与参数，只变模型；每模型先跑 1 条，记录耗时、成本、一次成功与否、失败原因。",
        "must_test": [
            "首帧锁定：截首/中/尾三帧比对人物、服装、产品外观与比例",
            "文字/logo：放大检查清晰度与闪烁" + ("（本案锁定含文字，必测且否决）" if text_veto else "（无文字锁定也查品牌字样）"),
            "动作与运镜：是否按分镜时间轴执行，有无多余动作/重绘",
            "声音：同步音效是否卡点，卖点是否靠声音/动作演出来",
            f"规格：时长 {duration}s、画幅 {ratio}、结尾留文案空间",
        ],
        "veto": (["文字/logo 乱码或漂移（品牌交付一票否决，总分再高也不交付）"] if text_veto else [])
                + ["换脸/产品变形", "产品与手比例失真"],
        "pass_line": {"total_min": 75,
                      "dim_min": {"首帧锁定": 7, "人物/产品一致性": 7,
                                  "文字稳定性": 6 if text_veto else 5, "声音表现": 6},
                      "text": "通过线：总分 ≥75 且单项下限全过（首帧锁定≥7、一致性≥7、"
                              + ("文字≥6、" if text_veto else "文字≥5、")
                              + "声音≥6），且无否决项；总分高但单项触底仍判不通过。"},
        "failure_layers": "失败定位四层：指令层（锁定句/时间轴写法）→ 流程层（首帧/参数/额度）→ 工具层（渠道/格式/服务）→ 模型层（文字/重绘通病）。先定位再改，只改一个变量复测。",
        "cost_formula": "每条可交付总成本 = 单条生成成本 ÷ 一次成功率 + 后期修复时间 × 时薪；比模型比总成本，不比单条标价。",
        "record_fields": "记录：模型、方案 A/B、参数、耗时、单条成本、一次成功率、后期分钟、8 维分数、失败层级与原因。",
    }


def eval_conclusion(model, scores, total):
    pairs = [(name, float(sc)) for (name, _), sc in zip(DIMS, scores)]
    strong = [n for n, sc in pairs if sc >= 8]
    weak = [n for n, sc in pairs if sc <= 5]
    text_score = dict(pairs).get("文字稳定性", 10)
    veto = text_score <= 5
    fit = "、".join(strong) if strong else "暂无突出项"
    unfit = "、".join(weak) if weak else "暂无明显短板"
    if weak:
        text = (f"{model} 总分 {total}：适合承担{fit}要求高的任务；不适合{unfit}要求高的交付；"
                f"短板是{unfit}，规避：减小相关运动/首帧只留大字/后期修原字或换模型对照实测。")
    else:
        text = (f"{model} 总分 {total}：适合承担{fit}要求高的任务；暂无触底短板，"
                "仍需按通过线查单项下限与否决项，再决定是否定稿。")
    if veto:
        text += "注意：文字稳定性触底，品牌文字精确交付一票否决，总分不代表可交付。"
    return {"text": text, "strong": strong, "weak": weak, "veto_text": veto}


def evaluate_record(d):
    scores = [min(10, max(0, float(x))) for x in (d.get("scores") or [])]
    total = score(scores)
    unit = float(d.get("unit_cost") or 0)
    rate = float(d.get("success_rate") or 0)
    if rate > 1:
        rate = rate / 100.0
    post_min = float(d.get("post_minutes") or 0)
    hourly = float(d.get("hourly_rate") or 0)
    gen_cost = round(unit / rate, 2) if unit and rate else None
    post_cost = round(post_min / 60 * hourly, 2) if post_min and hourly else None
    deliverable = None
    if gen_cost is not None:
        deliverable = round(gen_cost + (post_cost or 0), 2)
    concl = eval_conclusion(d.get("model") or "未命名模型", scores, total)
    return {"total": total, "deliverable_cost": deliverable,
            "gen_cost_per_deliverable": gen_cost, "post_cost": post_cost,
            "post_minutes": post_min, "conclusion": concl["text"],
            "strong": concl["strong"], "weak": concl["weak"], "veto_text": concl["veto_text"],
            "cost_note": "每条可交付总成本 = 单条成本 ÷ 一次成功率 + 后期分钟/60 × 时薪"
                         + ("" if hourly else "（未填时薪，后期只记分钟不折钱）")}



def generate(d):
    product = (d.get("product") or "未命名产品").strip()
    category = d.get("category", "")
    selling = (d.get("selling") or "").strip()
    audience = (d.get("audience") or "").strip()
    style_key = d.get("style") if d.get("style") in STYLES else "luxury"
    style = STYLES[style_key]
    model_name, model_why = MODELS.get(d.get("model"), MODELS["jimeng"])
    duration = min(30, max(5, int(d.get("duration") or 10)))
    ratio = d.get("ratio", "16:9")
    locks = (d.get("locks") or "").strip()
    t = split_time(duration)
    ts = [f"{a}-{b}s" for a, b in t]
    act, cat_audio = CATEGORY_ACT.get(category, (f"展示{product}，缓慢匀速", style["audio"]))
    hook, burst, hook_audio = CATEGORY_HOOK.get(
        category, (f"{product}极端特写，质感细节占满画面", f"卖点「{selling}」用动作演出来，状态前后强对比", "音效卡点放大，无旁白"))

    plan_a = {
        "id": "A", "name": "方案 A · 稳妥交付版",
        "tagline": "低运动、强锁定，一次成功率优先，先把能交付的片子拿到手。",
        "scenario": "品牌精细交付、客户审片、文字/logo 不能出错的场合；额度紧张时先跑这版保底。",
        "risk": "风险低：动作小、机位稳，首帧锁定与文字稳定最容易过；成本低，通常 1 条可交付。代价是前 2 秒钩子弱，信息流投放需靠封面与标题补点击。",
        "shots": [
            {"time": ts[0], "title": "静帧钩子", "visual": f"{product}局部特写静置，{style['light']}，主体已完整入画不等待入场",
             "camera": "固定机位，仅微推近 5%", "audio": "环境静音后一声产品音效点题"},
            {"time": ts[1], "title": "主体呈现", "visual": f"完整展示{product}，{act}，动作全程匀速缓慢，文字/logo 始终面朝镜头",
             "camera": "固定机位微推近，不横移不环绕", "audio": cat_audio},
            {"time": ts[2], "title": "记忆点收尾", "visual": f"产品与人物同框静止定格，一侧留白给文案，情绪：{style['mood']}",
             "camera": "完全静止，最后 0.5 秒不动", "audio": "音乐收束，留一声产品音效作记忆点"},
        ],
        "first_frame_prompt": f"{ratio} 画幅，{product}完整入画的{style['name']}构图，{style['light']}。产品与手比例真实，文字面朝镜头清晰可读，{locks}。一侧留白给文案，无多余文字、无水印，杂志级质感。",
        "shot_prompts": [
            f"镜头 1（{ts[0]}）：固定机位微推近，主体几乎静止，仅光影缓慢扫过与细微自然动作（眨眼、呼吸），不改变构图。",
            f"镜头 2（{ts[1]}）：{act}，全程匀速，幅度小；文字/logo 面朝镜头且稳定，不转面不遮挡。",
            f"镜头 3（{ts[2]}）：动作收束至完全静止，定格同框，留白给文案，画面不再变化。",
        ],
        "audio": cat_audio + "。卖点只出现一次，不与画面重复。",
        "negative": NEGATIVE + "额外禁止：快速运镜、环绕、甩镜、大幅动作、主体出画再入画。",
    }
    plan_b = {
        "id": "B", "name": "方案 B · 创意冲击版",
        "tagline": "强钩子开场、卖点可视化、节奏拉满，用冲击力换点击与完播。",
        "scenario": "信息流投放、种草短视频、需要前 2 秒抢注意力的场合；有额度试错、能接受多跑 1-2 条时选。",
        "risk": "风险高：大动作+快运镜会放大重绘，人物/产品一致性与文字稳定性更容易翻车，可能需多跑 1-2 条或后期修原字；成本约为 A 的 2-3 倍。收益是钩子与卖点记忆点显著更强。",
        "shots": [
            {"time": ts[0], "title": "强钩子", "visual": hook + f"，卖点「{selling}」的痛点/状态先行，{product}在画面边缘或手中预埋",
             "camera": "快速推近到特写，带轻微手持感", "audio": hook_audio.split("，")[0] + "，前 2 秒抓耳"},
            {"time": ts[1], "title": "卖点爆发", "visual": burst + f"，{product}成为画面中心，状态前后对比一镜完成",
             "camera": "跟随动作快速推近后骤停，关键瞬间慢动作", "audio": hook_audio},
            {"time": ts[2], "title": "回血定格", "visual": f"状态焕然一新，{product}特写定格占画面中心，一侧留白给文案与购买信息",
             "camera": "骤停定格，轻微呼吸式微动后静止", "audio": "音乐卡点收尾，产品音效作记忆点"},
        ],
        "first_frame_prompt": f"{ratio} 画幅，强钩子开场首帧：{hook}，{style['light']}。{product}已在画面内且比例真实，文字只保留大字、无小字，{locks}。表情与状态张力拉满，无水印。",
        "shot_prompts": [
            f"镜头 1（{ts[0]}）：{hook}，镜头快速推近，状态张力拉满，不提前展示完整产品全貌。",
            f"镜头 2（{ts[1]}）：{burst}；动作一气呵成，关键瞬间慢动作，产品文字尽量面朝镜头。",
            f"镜头 3（{ts[2]}）：状态焕然一新后骤停，{product}特写定格，留白给文案，最后 0.5 秒静止。",
        ],
        "audio": hook_audio + "。声音与动作严格卡点，卖点靠对比演出来不靠旁白念。",
        "negative": NEGATIVE + "额外禁止：动作拖沓、钩子延迟出现、卖点只靠字幕说明、定格前画面抖动。",
    }
    plans = [plan_a, plan_b]
    for p in plans:
        p["brief"], p["prompts"] = _plan_text(p, product, ratio, locks)

    comparison = [
        {"dim": "钩子强度", "A": "弱：静帧特写，靠质感与封面补点击", "B": "强：痛点/状态特写前 2 秒抢注意力"},
        {"dim": "一致性风险", "A": "低：低运动强锁定，重绘概率小", "B": "高：大动作快运镜，易换脸/变形"},
        {"dim": "文字风险", "A": "低：文字面朝镜头静止呈现", "B": "中高：运动中文字易闪烁乱码，需后期修原字"},
        {"dim": "推荐模型", "A": f"{model_name}（稳锁定）；精细交付优先首帧锁定强的模型", "B": "豆包快速验证节奏（已实测带音效）；定稿换动作/运镜强的模型实测"},
        {"dim": "适合投放目标", "A": "品牌交付、客户审片、详情页/官网展示", "B": "信息流投放、种草短视频、拉点击与完播"},
        {"dim": "成本与条数", "A": "低：通常 1 条可交付", "B": "中高：预留多跑 1-2 条与后期修复"},
    ]
    if style_key == "energy" or category in ("食品饮料", "数码产品", "服饰时尚"):
        rec_id, rec_why = "B", f"品类「{category}」与风格「{style['name']}」靠状态对比和节奏取胜，卖点可视化收益大于一致性风险；先跑 B 的 1 条验证钩子，翻车再退 A 保底。"
    elif style_key == "luxury" or category in ("香水 / 美妆", "腕表 / 珠宝"):
        rec_id, rec_why = "A", f"品类「{category}」与风格「{style['name']}」交付标准在质感与文字精确，A 的低运动强锁定一次成功率最高；B 可作投放版第二条再跑。"
    else:
        rec_id, rec_why = "B", f"风格「{style['name']}」需要情绪与状态弧线，B 的钩子-爆发-定格结构更完整；若额度只够 1 条且必须交付，改选 A。"
    recommendation = {"plan": rec_id, "reason": rec_why,
                      "text": f"默认推荐方案 {rec_id}：{rec_why}（可改选，导出按所选方案）"}
    rec = plan_a if rec_id == "A" else plan_b
    chosen_key = d.get("model") if d.get("model") in MODEL_PROFILES else "jimeng"
    advice_by_plan = {pid: recommend_model(category, style_key, pid, duration, ratio, locks, chosen_key)
                      for pid in ("A", "B")}
    test_by_plan = {pid: build_test_plan(pid, advice_by_plan[pid], product, duration, ratio)
                    for pid in ("A", "B")}
    model_advice = advice_by_plan[rec_id]
    test_plan = test_by_plan[rec_id]
    comparison[3] = {"dim": "推荐模型",
                     "A": f"{advice_by_plan['A']['primary']['name']}（{advice_by_plan['A']['primary']['label']}）；备选 "
                          + "、".join(a["name"] for a in advice_by_plan["A"]["alternatives"]),
                     "B": f"{advice_by_plan['B']['primary']['name']}（{advice_by_plan['B']['primary']['label']}）；备选 "
                          + "、".join(a["name"] for a in advice_by_plan["B"]["alternatives"])}

    brief = (
        "【需求拆解】\n"
        f"产品：{product}（{category}）\n核心卖点：{selling}\n目标人群：{audience}\n"
        f"风格：{style['name']}｜画幅：{ratio}｜时长：{duration} 秒｜目标模型：{model_name}\n"
        f"必须锁定：{locks}\n交付标准：首帧锁定、比例真实、文字稳定、动作自然、声音同步。\n"
        f"本次同步产出双方案：A 稳妥交付版 / B 创意冲击版。{recommendation['text']}\n\n"
        + rec["brief"])
    prompts = rec["prompts"]
    comp_text = "\n".join(f"- {c['dim']}：A｜{c['A']}；B｜{c['B']}" for c in comparison)
    qc = (
        f"【双方案对比】\n{comp_text}\n\n【推荐结论】\n{recommendation['text']}\n\n"
        f"【智能模型建议 · 方案 {rec_id}】首选 {model_advice['primary']['name']}（{model_advice['primary']['label']}）\n"
        f"推荐理由：{model_advice['reason']}\n"
        "优点：" + "；".join(model_advice['primary']['pros']) + "\n"
        "缺点：" + "；".join(model_advice['primary']['cons']) + "\n"
        f"适合：{model_advice['primary']['fit']}｜不适合：{model_advice['primary']['unfit']}\n"
        f"缺点规避：{model_advice['mitigation']}\n{model_advice['cost_advice']}\n"
        "备选：" + "、".join(a['name'] + "（" + a['label'] + "）" for a in model_advice['alternatives']) + "\n"
        f"你当前选择：{model_name}。{model_advice['chosen_diff']}\n\n"
        f"【同步测试计划 · 方案 {rec_id} + {test_plan['model']}】\n{test_plan['method']}\n"
        "必测项：\n" + "\n".join("- " + x for x in test_plan['must_test']) + "\n"
        "否决项：" + "；".join(test_plan['veto']) + "\n"
        f"{test_plan['pass_line']['text']}\n{test_plan['failure_layers']}\n{test_plan['cost_formula']}\n\n"
        "【验收清单】（不过不交付）\n"
        "□ 主体一致（人物、服装、产品）\n□ 产品与手比例真实\n□ 文字清晰稳定\n"
        "□ 动作自然、运镜符合分镜\n□ 肤色按参考校准\n□ 声音与动作同步\n"
        f"□ 时长 {duration}s、画幅 {ratio}、规格正确\n□ 结尾有记忆点并留文案空间")
    return {"brief": brief, "prompts": prompts, "qc": qc,
            "plans": plans, "comparison": comparison, "recommendation": recommendation,
            "model_advice": model_advice, "model_advice_by_plan": advice_by_plan,
            "test_plan": test_plan, "test_plan_by_plan": test_by_plan,
            "model_profiles": [public_profile(k) for k in MODEL_PROFILES]}


def score(scores):
    return round(sum(min(10, max(0, float(s))) / 10 * w for s, (_, w) in zip(scores, DIMS)), 1)


PAGE = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "page.html"), encoding="utf-8").read() \
    if os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), "page.html")) else "<h1>ShotSkill</h1><p>page.html missing</p>"


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self._send(200, PAGE, "text/html; charset=utf-8")
        elif self.path == "/health":
            self._send(200, json.dumps({"ok": True, "app": "ShotSkill", "version": "0.1"}))
        else:
            self._send(404, json.dumps({"error": "not found"}))

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", 0))
            data = json.loads(self.rfile.read(length) or b"{}")
        except Exception:
            return self._send(400, json.dumps({"error": "invalid json"}))
        if self.path == "/api/generate":
            self._send(200, json.dumps(generate(data), ensure_ascii=False))
        elif self.path in ("/api/score", "/api/evaluate"):
            self._send(200, json.dumps(evaluate_record(data), ensure_ascii=False))
        elif self.path == "/api/diagnose":
            self._send(200, json.dumps({"text": DIAG.get(data.get("symptom"), "")}, ensure_ascii=False))
        else:
            self._send(404, json.dumps({"error": "not found"}))

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8765"))
    print(f"ShotSkill running at http://127.0.0.1:{port}")
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
