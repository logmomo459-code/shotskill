#!/usr/bin/env python3
"""
模型 API 适配层（学习重点：提交 -> 轮询 -> 下载 -> 失败重试）

设计思想：主流程只认统一接口 generate_video(prompt, first_frame)，
每个模型一个 adapter。换模型不用改主流程——这就是 JD 说的「配置模型与工具调用」。

默认 mock 模式：不花额度、不需要 Key，跑通全流程并打印每一步。
接真实 API 时：设置环境变量 MODEL_API_KEY 与 MODEL_API_BASE，
把 submit/poll 里的请求体换成目标模型官方文档的字段即可。
注意：只接官方 API 或你确认过的服务，不要把 Key 写进代码或提交到 GitHub。
"""
import json
import os
import time
import urllib.request


class VideoModelAdapter:
    """统一接口：所有模型适配器都实现这三个方法。"""
    name = "base"

    def submit(self, prompt: str, first_frame_url: str = "") -> str:
        raise NotImplementedError

    def poll(self, task_id: str) -> dict:
        raise NotImplementedError

    def generate(self, prompt: str, first_frame_url: str = "",
                 max_wait_s: int = 600, interval_s: int = 5) -> dict:
        """端到端：提交后轮询到完成/失败/超时。失败不盲目重试，先返回原因。"""
        task_id = self.submit(prompt, first_frame_url)
        print(f"[{self.name}] 已提交 task_id={task_id}")
        waited = 0
        while waited < max_wait_s:
            result = self.poll(task_id)
            status = result.get("status")
            print(f"[{self.name}] 状态={status} 已等待={waited}s")
            if status == "succeeded":
                return result
            if status == "failed":
                # 异常处理：把失败原因原样返回上层，由上层决定降级还是重试
                return {"status": "failed", "reason": result.get("reason", "unknown"),
                        "task_id": task_id}
            time.sleep(interval_s)
            waited += interval_s
        return {"status": "timeout", "task_id": task_id,
                "reason": f"超过 {max_wait_s}s 未完成，先查任务状态，不要重复提交"}


class MockAdapter(VideoModelAdapter):
    """本地模拟：验证流程、日志与异常处理，不产生真实视频。"""
    name = "mock"

    def __init__(self):
        self._polls = 0

    def submit(self, prompt, first_frame_url=""):
        print(f"[mock] prompt 前 60 字：{prompt[:60]}…")
        print(f"[mock] 首帧：{first_frame_url or '（无，文生视频）'}")
        return "mock-task-001"

    def poll(self, task_id):
        self._polls += 1
        if self._polls < 3:
            return {"status": "running"}
        return {"status": "succeeded", "video_url": "mock://demo.mp4",
                "note": "这是模拟结果，不是真实生成"}


class HttpAdapter(VideoModelAdapter):
    """真实 HTTP API 模板：按目标模型官方文档改字段名即可。"""
    name = "http"

    def __init__(self):
        self.base = os.environ.get("MODEL_API_BASE", "").rstrip("/")
        self.key = os.environ.get("MODEL_API_KEY", "")
        if not self.base or not self.key:
            raise RuntimeError("缺少 MODEL_API_BASE / MODEL_API_KEY 环境变量，先用 mock 模式")

    def _request(self, method, path, payload=None):
        req = urllib.request.Request(
            self.base + path, method=method,
            data=json.dumps(payload).encode() if payload else None,
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {self.key}"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode())

    def submit(self, prompt, first_frame_url=""):
        # TODO: 字段名以目标模型官方文档为准（prompt / image_url / duration / ratio）
        data = self._request("POST", "/v1/video/generations",
                             {"prompt": prompt, "image_url": first_frame_url})
        return data["task_id"]

    def poll(self, task_id):
        data = self._request("GET", f"/v1/video/generations/{task_id}")
        # TODO: 把官方状态值映射为 running / succeeded / failed
        return {"status": data.get("status"), "video_url": data.get("video_url"),
                "reason": data.get("error")}


if __name__ == "__main__":
    adapter = MockAdapter()
    result = adapter.generate(
        prompt="锁定人物与瓶身，缓慢推近，光影扫过，文字稳定不变形",
        first_frame_url="https://example.com/first-frame.jpg",
        interval_s=1)
    print(json.dumps(result, ensure_ascii=False, indent=2))
