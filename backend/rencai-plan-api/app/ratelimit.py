"""登录限流。

一期是单进程部署，计数放内存。

**上 `--workers N` 或多实例之前必须先换掉。** 计数会变成每个 worker 各一
份，实际阈值被放大 N 倍——8 次变 8N 次，限流基本等于没有。这不是"以后
优化一下"，是换部署方式的同时就得换，否则悄无声息地失效。

换法：把下面的 `_HITS` 换成 Redis（`INCR` + `EXPIRE` 就够），`check` /
`record_failure` / `reset` 三个函数的签名不用动，调用方无感。

为什么要有：没有限流的话，几十个专业负责人账号 + 一个可枚举的用户名
接口，等于给人留了一条慢慢撞密码的路。学校内网也不等于安全——真出事
多半是内部人干的。
"""

from __future__ import annotations

import os
import threading
import time

#: 同一个窗口内允许失败几次
MAX_FAILURES = int(os.getenv("LOGIN_MAX_FAILURES", "8"))
#: 窗口长度（秒）
WINDOW_SECONDS = int(os.getenv("LOGIN_WINDOW_SECONDS", "300"))
#: 触发后锁多久（秒）
LOCKOUT_SECONDS = int(os.getenv("LOGIN_LOCKOUT_SECONDS", "900"))

_LOCK = threading.Lock()
#: key -> (失败时间戳列表, 解锁时间)
_HITS: dict[str, tuple[list[float], float]] = {}


def _prune(now: float) -> None:
    """顺手清掉过期条目，免得内存一直涨。"""
    dead = [
        key
        for key, (stamps, until) in _HITS.items()
        if until < now and (not stamps or stamps[-1] < now - WINDOW_SECONDS)
    ]
    for key in dead:
        del _HITS[key]


def check(key: str) -> int:
    """还在锁定期就返回剩余秒数，否则返回 0。"""
    now = time.time()
    with _LOCK:
        _prune(now)
        _, until = _HITS.get(key, ([], 0.0))
        return max(0, int(until - now))


def record_failure(key: str) -> int:
    """记一次失败。达到阈值就上锁，返回剩余锁定秒数（没锁返回 0）。"""
    now = time.time()
    with _LOCK:
        stamps, until = _HITS.get(key, ([], 0.0))
        stamps = [t for t in stamps if t > now - WINDOW_SECONDS]
        stamps.append(now)
        if len(stamps) >= MAX_FAILURES:
            until = now + LOCKOUT_SECONDS
            stamps = []
        _HITS[key] = (stamps, until)
        return max(0, int(until - now))


def reset(key: str) -> None:
    """登录成功后清掉，别让之前几次手滑把人锁了。"""
    with _LOCK:
        _HITS.pop(key, None)


def clear_all() -> None:
    """测试用。"""
    with _LOCK:
        _HITS.clear()
