from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class TTSResult:
    wav_bytes: bytes
    sample_rate: int
    provider: str
    model: str
    voice_id: str
    latency_ms: int
    lexicon_applied: list[str]
    meta: dict[str, Any] | None = None
