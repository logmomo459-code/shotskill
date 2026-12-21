#!/usr/bin/env python3
"""ShotSkill AI 视频 Skill 工坊 v0.1，零依赖：python3 app.py -> http://127.0.0.1:8765
输入需求 -> 需求拆解 -> 分镜 -> 首帧/逐镜头提示词 -> 模型选型 -> 验收清单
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
MODELS = {
    "jimeng": ("即梦 Seedance", "首帧锁定与人物一致性强，微动作和镜头稳定，适合固定机位与缓慢运镜；瓶身小字仍可能闪烁，需单列检查。（预期，未实测）"),
    "doubao": ("豆包", "已实测两例均 78 分：生成快、带同步音效，适合快速验证节奏；文字/logo 稳定性是短板，精细交付需后期或换模型。"),
    "kling": ("可灵 Kling", "动作幅度与物理感较好，适合人物大动作；人物长相跨镜头需参考图锁定。（预期，未实测）"),
    "sora": ("Sora", "长镜头与物理一致性强，适合复杂场景叙事；国内可用性与成本需确认。（预期，未实测）"),
    "veo": ("Veo", "音画同步生成强，适合同步音效与台词；成本高，先小批量验证。（预期，未实测）"),
    "runway": ("Runway", "运镜控制强，适合明确 camera movement；中文文字渲染弱，建议后期处理。（预期，未实测）"),
    "hailuo": ("海螺 Hailuo（MiniMax）", "人物表情与动作自然，适合真人出镜类内容。（预期，未实测）"),
    "luma": ("Luma Dream Machine", "镜头运动流畅，适合转场与氛围镜头。（预期，未实测）"),
    "pika": ("Pika", "特效与创意玩法多，适合趣味短视频与特效镜头。（预期，未实测）"),
    "pixverse": ("PixVerse", "模板与特效丰富，适合快速出种草短片。（预期，未实测）"),
    "wan": ("通义万相 Wan", "开源生态与本地部署友好，适合自建工作流。（预期，未实测）"),
    "vidu": ("Vidu", "角色一致性与多主体参考是卖点，适合 IP 角色类内容。（预期，未实测）"),
    "hunyuan": ("腾讯混元 Hunyuan", "中文理解与生态接入方便，适合国内平台分发链路。（预期，未实测）"),
}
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


def split_time(total):
    a = max(2, round(total * 0.3))
    b = max(2, round(total * 0.4))
    return [(0, a), (a, a + b), (a + b, total)]


def generate(d):
    product = (d.get("product") or "未命名产品").strip()
    category = d.get("category", "")
    selling = (d.get("selling") or "").strip()
    audience = (d.get("audience") or "").strip()
    style = STYLES.get(d.get("style"), STYLES["luxury"])
    model_name, model_why = MODELS.get(d.get("model"), MODELS["jimeng"])
    duration = min(30, max(5, int(d.get("duration") or 10)))
    ratio = d.get("ratio", "16:9")
    locks = (d.get("locks") or "").strip()
    t = split_time(duration)
    act, cat_audio = CATEGORY_ACT.get(category, (f"展示{product}，缓慢匀速", style["audio"]))
    brief = (
        "【需求拆解】\n"
        f"产品：{product}（{category}）\n核心卖点：{selling}\n目标人群：{audience}\n"
        f"风格：{style['name']}｜画幅：{ratio}｜时长：{duration} 秒｜目标模型：{model_name}\n"
        f"必须锁定：{locks}\n交付标准：首帧锁定、比例真实、文字稳定、动作自然、声音同步。\n\n"
        "【分镜表】\n"
        f"镜头 1（{t[0][0]}-{t[0][1]}s）钩子特写：局部特写，{style['light']}，先抓住注意力。\n"
        f"镜头 2（{t[1][0]}-{t[1][1]}s）主体呈现：{style['camera']}，完整展示{product}，卖点可视化。\n"
        f"镜头 3（{t[2][0]}-{t[2][1]}s）记忆点收尾：拉全景或定格，留文案空间，情绪：{style['mood']}。"
    )
    prompts = (
        "【首帧提示词】（先定首帧，再图生视频）\n"
        f"{ratio} 画幅，{product}，{style['name']}风格，{style['light']}。构图留白，产品与手比例真实，{locks}。无多余文字、无水印，杂志级质感。\n\n"
        "【逐镜头图生视频提示词】\n"
        f"锁定句（每条都带）：严格保持首帧中的{locks}，不换脸、不变形、不改变产品外观与文字。\n"
        f"镜头 1（{t[0][0]}-{t[0][1]}s）：特写开场，{style['camera']}，光影缓慢变化，细微自然动作（眨眼、呼吸、视线）。\n"
        f"镜头 2（{t[1][0]}-{t[1][1]}s）：{act}，文字/logo 面朝镜头且稳定。\n"
        f"镜头 3（{t[2][0]}-{t[2][1]}s）：拉全景后静止，定格同框，留白给文案。\n\n"
        f"【声音设计】\n{cat_audio}。卖点只出现一次，不与画面重复。\n\n"
        "【负面约束】\n不要换脸、服装漂移、产品变形、文字乱码闪烁、多余手指、比例夸张、肤色发红过橙、水印。"
    )
    qc = (
        f"【模型选型】{model_name}\n{model_why}\n"
        "原则：先只跑 1 条验证锁定与文字，通过后再批量；失败先定位层级（指令/流程/工具/模型）。\n\n"
        "【验收清单】（不过不交付）\n"
        "□ 主体一致（人物、服装、产品）\n□ 产品与手比例真实\n□ 文字清晰稳定\n"
        "□ 动作自然、运镜符合分镜\n□ 肤色按参考校准\n□ 声音与动作同步\n"
        f"□ 时长 {duration}s、画幅 {ratio}、规格正确\n□ 结尾有记忆点并留文案空间"
    )
    return {"brief": brief, "prompts": prompts, "qc": qc}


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
        elif self.path == "/api/score":
            self._send(200, json.dumps({"total": score(data.get("scores", []))}))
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
