import asyncio
import time
from typing import Any, Dict, List, Optional
from fastapi import WebSocket


class ProgressManager:
    def __init__(self) -> None:
        self._connections: Dict[str, List[WebSocket]] = {}
        self._last_state: Dict[str, Dict[str, Any]] = {}
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    async def connect(self, channel: str, ws: WebSocket) -> None:
        await ws.accept()
        self._connections.setdefault(channel, []).append(ws)
        if channel in self._last_state:
            await ws.send_json(self._last_state[channel])

    def disconnect(self, channel: str, ws: WebSocket) -> None:
        conns = self._connections.get(channel, [])
        if ws in conns:
            conns.remove(ws)

    async def broadcast(self, channel: str, payload: Dict[str, Any]) -> None:
        self._last_state[channel] = payload
        dead: List[WebSocket] = []
        for ws in list(self._connections.get(channel, [])):
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(channel, ws)

    def emit_sync(
        self,
        channel: str,
        stage: str,
        percent: float,
        message: str,
        status: str = "running",
        extra: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Gọi an toàn từ luồng xử lý AI đồng bộ (Demucs / WhisperX / FFmpeg)."""
        payload: Dict[str, Any] = {
            "channel": channel,
            "stage": stage,
            "percent": round(max(0.0, min(100.0, percent)), 1),
            "message": message,
            "status": status,
            "timestamp": time.time(),
        }
        if extra:
            payload.update(extra)

        self._last_state[channel] = payload
        if self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(self.broadcast(channel, payload), self._loop)


progress_manager = ProgressManager()
