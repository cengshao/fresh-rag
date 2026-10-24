"""大模型 Provider 抽象：通义 / DeepSeek / 智谱 / OpenAI 兼容，另有离线 Mock 实现。

业务层只依赖 LLMProvider 协议，切换厂商仅需改环境变量或后台配置。
Mock 实现使用字符 n-gram 特征哈希生成向量，并做抽取式回答，
保证在没有 API Key 的环境下整条 RAG 链路仍可演示与测试。
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import re
import time
from collections.abc import AsyncIterator, Sequence
from typing import Protocol

import httpx
import numpy as np

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

PROVIDER_DEFAULTS: dict[str, dict[str, str]] = {
    "dashscope": {
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "chat_model": "qwen-plus",
        "embedding_model": "text-embedding-v3",
    },
    "deepseek": {
        "base_url": "https://api.deepseek.com/v1",
        "chat_model": "deepseek-chat",
        "embedding_model": "",
    },
    "zhipu": {
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "chat_model": "glm-4-flash",
        "embedding_model": "embedding-3",
    },
    "openai": {
        "base_url": "https://api.openai.com/v1",
        "chat_model": "gpt-4o-mini",
        "embedding_model": "text-embedding-3-small",
    },
}


class LLMProvider(Protocol):
    name: str

    async def embed(self, texts: list[str]) -> list[list[float]]: ...

    # 返回异步迭代器而不是协程：实现方均为 async generator（含 yield）
    def chat_stream(
        self, messages: list[dict[str, str]], **kwargs
    ) -> AsyncIterator[str]: ...


# ---------------------------------------------------------------- 离线实现
_CJK = re.compile(r"[\u4e00-\u9fff]")
_TOKEN_RE = re.compile(r"[a-zA-Z0-9_]+|[\u4e00-\u9fff]")


def tokenize(text: str) -> list[str]:
    """中文按字 bigram、英文按词，兼顾召回与零依赖。"""
    text = text.lower()
    words = _TOKEN_RE.findall(text)
    tokens: list[str] = []
    cjk_run: list[str] = []
    for w in words:
        if _CJK.match(w):
            cjk_run.append(w)
        else:
            if len(cjk_run) >= 2:
                tokens.extend("".join(cjk_run[i : i + 2]) for i in range(len(cjk_run) - 1))
            elif cjk_run:
                tokens.extend(cjk_run)
            cjk_run = []
            if len(w) > 1:
                tokens.append(w)
    if len(cjk_run) >= 2:
        tokens.extend("".join(cjk_run[i : i + 2]) for i in range(len(cjk_run) - 1))
    elif cjk_run:
        tokens.extend(cjk_run)
    return tokens


def _hash_embed_one(text: str, dim: int) -> list[float]:
    vec = np.zeros(dim, dtype=np.float32)
    tokens = tokenize(text)
    if not tokens:
        return vec.tolist()
    counts: dict[str, int] = {}
    for t in tokens:
        counts[t] = counts.get(t, 0) + 1
    for tok, cnt in counts.items():
        digest = hashlib.md5(tok.encode("utf-8")).digest()
        idx = int.from_bytes(digest[:4], "little") % dim
        sign = 1.0 if digest[4] % 2 == 0 else -1.0
        vec[idx] += sign * (1.0 + np.log(cnt))
    norm = float(np.linalg.norm(vec))
    if norm > 0:
        vec /= norm
    return vec.tolist()


class MockProvider:
    """离线可跑：特征哈希向量 + 抽取式作答。"""

    name = "mock"

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [_hash_embed_one(t, settings.EMBEDDING_DIM) for t in texts]

    async def chat_stream(self, messages: list[dict[str, str]], **kwargs) -> AsyncIterator[str]:
        user_msg = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        contexts = kwargs.get("contexts") or []
        answer = self._compose(user_msg, contexts)
        # 模拟流式输出，便于前端验证打字机效果与 SSE 连接
        for i in range(0, len(answer), 6):
            await asyncio.sleep(0.01)
            yield answer[i : i + 6]

    @staticmethod
    def _compose(question: str, contexts: list[dict]) -> str:
        if not contexts:
            return (
                "抱歉，知识库中暂未找到与您问题直接相关的内容。"
                "建议您换一种问法，或点击下方「联系辅导员」获取人工帮助。"
            )
        q_tokens = set(tokenize(question))
        sentences: list[tuple[str, set[str], int]] = []
        for ctx in contexts:
            text = ctx.get("content") or ctx.get("snippet") or ""
            text = re.sub(r"[ \t]+", " ", text)
            for sent in re.split(r"[。\n！？；]", text):
                sent = sent.strip().lstrip("-·• ").strip()
                sent = re.sub(r"^\d+[.、]\s*", "", sent)
                if len(sent) < 6:
                    continue
                tokens = set(tokenize(sent))
                if tokens:
                    sentences.append((sent, tokens, ctx.get("index", 1)))

        # 逆文档频率加权：越少见的命中词越能代表这句话与问题相关
        df: dict[str, int] = {}
        for _, tokens, _ in sentences:
            for tok in tokens:
                df[tok] = df.get(tok, 0) + 1
        total = max(len(sentences), 1)

        def weight(tok: str) -> float:
            return math.log(1 + total / (1 + df.get(tok, 0)))

        best_sentences: list[tuple[float, str, int]] = []
        for sent, tokens, index in sentences:
            matched = q_tokens & tokens
            if not matched:
                continue
            gain = sum(weight(t) for t in matched)
            # 抑制超长句子，避免整段复述
            score = gain / (1 + len(tokens) / 40)
            best_sentences.append((score, sent, index))
        if not best_sentences:
            head = contexts[0]
            body = head.get("content") or head.get("snippet") or ""
            return (
                f"根据《{head.get('document_title', '知识库')}》的说明："
                f"{body[:220]} [1]"
            )
        best_sentences.sort(key=lambda x: -x[0])
        picked: list[tuple[float, str, int]] = []
        seen: set[str] = set()
        for item in best_sentences:
            if item[1] in seen:
                continue
            seen.add(item[1])
            picked.append(item)
            if len(picked) >= 3:
                break
        lines = ["根据学校知识库资料，为您整理如下：", ""]
        for i, (_, sent, idx) in enumerate(picked, start=1):
            lines.append(f"{i}. {sent}。[{idx}]")
        lines.append("")
        lines.append("以上信息来自学校官方文档，如仍有疑问可联系辅导员或拨打迎新热线。")
        return "\n".join(lines)


# ---------------------------------------------------------------- 在线实现
class OpenAICompatProvider:
    """通义 / DeepSeek / 智谱 / OpenAI 的 OpenAI 兼容接口。"""

    def __init__(self, provider: str, api_key: str, base_url: str = "", chat_model: str = "",
                 embedding_model: str = "") -> None:
        default = PROVIDER_DEFAULTS.get(provider, PROVIDER_DEFAULTS["openai"])
        self.name = provider
        self.api_key = api_key
        self.base_url = (base_url or default["base_url"]).rstrip("/")
        self.chat_model = chat_model or default["chat_model"]
        self.embedding_model = embedding_model or default["embedding_model"]

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not self.embedding_model:
            logger.warning("provider=%s 未配置 embedding 模型，回退特征哈希向量", self.name)
            return [_hash_embed_one(t, settings.EMBEDDING_DIM) for t in texts]
        out: list[list[float]] = []
        async with httpx.AsyncClient(timeout=settings.LLM_TIMEOUT) as client:
            for i in range(0, len(texts), settings.EMBED_BATCH_SIZE):
                batch = texts[i : i + settings.EMBED_BATCH_SIZE]
                resp = await self._post_with_retry(
                    client, "/embeddings", {"model": self.embedding_model, "input": batch}
                )
                data = resp.get("data", [])
                data.sort(key=lambda d: d.get("index", 0))
                out.extend([d["embedding"] for d in data])
        return out

    async def _post_with_retry(self, client: httpx.AsyncClient, path: str, payload: dict) -> dict:
        last_exc: Exception | None = None
        for attempt in range(settings.LLM_MAX_RETRIES + 1):
            try:
                resp = await client.post(f"{self.base_url}{path}", headers=self._headers(), json=payload)
                if resp.status_code >= 400:
                    raise RuntimeError(f"LLM 接口 {resp.status_code}: {resp.text[:300]}")
                return resp.json()
            except Exception as exc:  # 网络抖动重试
                last_exc = exc
                logger.warning("LLM 调用失败（第 %s 次）: %s", attempt + 1, exc)
                await asyncio.sleep(0.8 * (attempt + 1))
        raise RuntimeError(f"LLM 调用失败: {last_exc}")

    async def chat_stream(self, messages: list[dict[str, str]], **kwargs) -> AsyncIterator[str]:
        payload = {
            "model": kwargs.get("model") or self.chat_model,
            "messages": messages,
            "stream": True,
            "temperature": kwargs.get("temperature", 0.2),
            "max_tokens": kwargs.get("max_tokens", 1200),
        }
        async with (
            httpx.AsyncClient(timeout=settings.LLM_TIMEOUT) as client,
            client.stream(
                "POST", f"{self.base_url}/chat/completions",
                headers=self._headers(), json=payload,
            ) as resp,
        ):
                if resp.status_code >= 400:
                    body = (await resp.aread()).decode("utf-8", "ignore")
                    raise RuntimeError(f"LLM 流式接口 {resp.status_code}: {body[:300]}")
                async for line in resp.aiter_lines():
                    if not line or not line.startswith("data:"):
                        continue
                    chunk = line[5:].strip()
                    if chunk in ("", "[DONE]"):
                        continue
                    try:
                        obj = json.loads(chunk)
                    except json.JSONDecodeError:
                        continue
                    choices = obj.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    piece = delta.get("content")
                    if piece:
                        yield piece


class _CircuitBreaker:
    """连续失败后短路一段时间，避免每次请求都卡在超时上。"""

    def __init__(self, threshold: int = 3, cooldown_seconds: int = 60) -> None:
        self.threshold = threshold
        self.cooldown = cooldown_seconds
        self.failures = 0
        self.opened_at = 0.0
        self.last_error = ""

    def allow(self) -> bool:
        if self.failures < self.threshold:
            return True
        if time.time() - self.opened_at >= self.cooldown:
            # 冷却结束，放一个请求过去试探
            self.failures = self.threshold - 1
            return True
        return False

    def record_failure(self, error: str) -> None:
        self.failures += 1
        self.last_error = error[:200]
        if self.failures >= self.threshold:
            self.opened_at = time.time()

    def record_success(self) -> None:
        self.failures = 0
        self.last_error = ""
        self.opened_at = 0.0

    def snapshot(self) -> dict:
        return {
            "open": self.failures >= self.threshold,
            "failures": self.failures,
            "cooldown_left": max(0, int(self.cooldown - (time.time() - self.opened_at)))
            if self.failures >= self.threshold else 0,
            "last_error": self.last_error,
        }


_breaker = _CircuitBreaker()
_degraded = {"degraded": False, "reason": ""}


def _mark_degraded(reason: str) -> None:
    _degraded["degraded"] = True
    _degraded["reason"] = reason[:200]


def degraded_info() -> dict:
    """供问答 meta 帧与统计使用：是否降级、原因、熔断状态。"""
    return {
        "degraded": _degraded["degraded"],
        "reason": _degraded["reason"],
        "provider": _provider.name if _provider else "mock",
        "breaker": _breaker.snapshot(),
    }


class ResilientProvider:
    """真实模型 + 熔断降级。

    只对「模型调用失败」降级（超时/401/限流），不对「检索为空」降级——
    后者是业务兜底，两者含义完全不同。
    """

    def __init__(self, inner: LLMProvider) -> None:
        self.inner = inner
        self.name = inner.name
        self.fallback = MockProvider()

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not _breaker.allow():
            _mark_degraded("模型熔断中，向量使用本地哈希")
            return await self.fallback.embed(texts)
        try:
            vectors = await self.inner.embed(texts)
            _breaker.record_success()
            return vectors
        except Exception as exc:  # noqa: BLE001 - 外部依赖，失败即降级
            logger.warning("embedding 调用失败，降级本地向量: %s", exc)
            _breaker.record_failure(str(exc))
            _mark_degraded(f"向量服务不可用：{str(exc)[:120]}")
            return await self.fallback.embed(texts)

    async def chat_stream(self, messages: list[dict[str, str]], **kwargs) -> AsyncIterator[str]:
        if not _breaker.allow():
            _mark_degraded("模型熔断中，已切换为离线回答")
            async for piece in self.fallback.chat_stream(messages, **kwargs):
                yield piece
            return
        produced = False
        try:
            async for piece in self.inner.chat_stream(messages, **kwargs):
                produced = True
                yield piece
            _breaker.record_success()
        except Exception as exc:  # noqa: BLE001
            logger.warning("chat 调用失败，降级抽取式回答: %s", exc)
            _breaker.record_failure(str(exc))
            _mark_degraded(f"生成服务不可用：{str(exc)[:120]}")
            if not produced:
                async for piece in self.fallback.chat_stream(messages, **kwargs):
                    yield piece


_provider: LLMProvider | None = None


def build_provider(provider: str | None = None, api_key: str | None = None) -> LLMProvider:
    name = (provider or settings.LLM_PROVIDER or "mock").lower()
    key = api_key if api_key is not None else settings.LLM_API_KEY
    if name == "mock" or not key:
        if name != "mock":
            logger.warning("未配置 LLM_API_KEY，已回退到 mock provider")
        return MockProvider()
    inner = OpenAICompatProvider(
        name, key, settings.LLM_BASE_URL, settings.CHAT_MODEL, settings.EMBEDDING_MODEL
    )
    return ResilientProvider(inner)


def get_provider() -> LLMProvider:
    global _provider
    if _provider is None:
        _provider = build_provider()
    return _provider


def reset_provider() -> None:
    global _provider, _embedding_provider
    _provider = None
    _embedding_provider = None
    _degraded.update({"degraded": False, "reason": ""})
    _breaker.record_success()


_embedding_provider: LLMProvider | None = None


def get_embedding_provider() -> LLMProvider:
    """向量服务可与对话模型分属不同厂商。

    典型场景：对话用 DeepSeek（便宜、中文好），但 DeepSeek 没有 embedding 接口，
    向量改走通义/智谱。未配置 EMBEDDING_PROVIDER 时沿用对话模型，保持向后兼容。
    """
    global _embedding_provider
    if _embedding_provider is not None:
        return _embedding_provider

    name = (settings.EMBEDDING_PROVIDER or settings.LLM_PROVIDER or "mock").lower()
    key = settings.EMBEDDING_API_KEY or settings.LLM_API_KEY
    if name == "mock" or not key:
        _embedding_provider = MockProvider()
        return _embedding_provider

    default_model = PROVIDER_DEFAULTS.get(name, {}).get("embedding_model", "")
    inner = OpenAICompatProvider(
        name, key,
        settings.EMBEDDING_BASE_URL or settings.LLM_BASE_URL,
        settings.CHAT_MODEL,
        settings.EMBEDDING_MODEL or default_model,
    )
    _embedding_provider = ResilientProvider(inner)
    logger.info("向量服务 provider=%s model=%s", name, settings.EMBEDDING_MODEL or default_model)
    return _embedding_provider


async def embed_texts(texts: Sequence[str]) -> list[list[float]]:
    if not texts:
        return []
    provider = get_embedding_provider()
    vectors: list[list[float]] = []
    for i in range(0, len(texts), settings.EMBED_BATCH_SIZE):
        batch = list(texts[i : i + settings.EMBED_BATCH_SIZE])
        vectors.extend(await provider.embed(batch))
    return vectors
