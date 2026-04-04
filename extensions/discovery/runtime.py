"""In-memory discovery job runtime controls."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field


@dataclass
class DiscoveryJobRuntimeState:
    pause_requested: bool = False
    stop_requested: bool = False
    page_boundary_event: asyncio.Event = field(default_factory=asyncio.Event)

    def request_pause(self) -> None:
        self.pause_requested = True

    def request_resume(self) -> None:
        self.pause_requested = False
        self.page_boundary_event.set()

    def request_stop(self) -> None:
        self.stop_requested = True
        self.page_boundary_event.set()

    async def wait_until_resumed(self) -> None:
        while self.pause_requested and not self.stop_requested:
            self.page_boundary_event.clear()
            await self.page_boundary_event.wait()


@dataclass
class DiscoveryRunningJob:
    job_id: str
    task: asyncio.Task
    state: DiscoveryJobRuntimeState


class DiscoveryRuntimeRegistry:
    def __init__(self) -> None:
        self._jobs: dict[str, DiscoveryRunningJob] = {}
        self._lock = asyncio.Lock()

    def peek(self, job_id: str) -> DiscoveryRunningJob | None:
        return self._jobs.get(job_id)

    async def register(self, job_id: str, task: asyncio.Task, state: DiscoveryJobRuntimeState) -> DiscoveryRunningJob:
        async with self._lock:
            running = DiscoveryRunningJob(job_id=job_id, task=task, state=state)
            self._jobs[job_id] = running
            return running

    async def unregister(self, job_id: str) -> None:
        async with self._lock:
            self._jobs.pop(job_id, None)

    async def get(self, job_id: str) -> DiscoveryRunningJob | None:
        async with self._lock:
            return self._jobs.get(job_id)

    async def require(self, job_id: str) -> DiscoveryRunningJob:
        running = await self.get(job_id)
        if running is None:
            raise ValueError(f"Discovery job is not running: {job_id}")
        return running


runtime_registry = DiscoveryRuntimeRegistry()
