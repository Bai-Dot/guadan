"""Risk controls: backoff, random interval, consecutive failure pause."""

from __future__ import annotations

import random
import time
from dataclasses import dataclass, field


@dataclass
class RiskState:
    consecutive_failures: int = 0
    paused_until: float = 0.0
    last_action_at: float = 0.0
    cooldown_sec: float = 8.0
    max_failures: int = 5
    pause_sec: float = 300.0

    def can_run(self) -> tuple[bool, str]:
        now = time.time()
        if now < self.paused_until:
            left = int(self.paused_until - now)
            return False, f"连续失败暂停中，剩余 {left}s"
        if now - self.last_action_at < self.cooldown_sec:
            return False, "操作冷却中"
        return True, ""

    def mark_success(self) -> None:
        self.consecutive_failures = 0
        self.last_action_at = time.time()

    def mark_failure(self) -> None:
        self.consecutive_failures += 1
        self.last_action_at = time.time()
        if self.consecutive_failures >= self.max_failures:
            self.paused_until = time.time() + self.pause_sec
            self.consecutive_failures = 0

    def next_interval(self, min_sec: int = 0, max_sec: int = 0) -> float:
        """间隔秒数；min=max=0 表示不等待。非零时在 [min,max] 随机。"""
        lo = max(0, int(min(min_sec, max_sec)))
        hi = max(lo, int(max(min_sec, max_sec)))
        if hi <= 0:
            return 0.0
        if lo == hi:
            return float(lo)
        return float(random.randint(lo, hi))


@dataclass
class RiskManager:
    platforms: dict[str, RiskState] = field(default_factory=dict)

    def for_platform(self, platform: str) -> RiskState:
        if platform not in self.platforms:
            self.platforms[platform] = RiskState()
        return self.platforms[platform]
