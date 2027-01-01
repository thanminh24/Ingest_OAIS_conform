"""
Temporal worker entrypoint. Runs activities and workflows on the sip task queue.
"""

from __future__ import annotations

import asyncio
import os

from temporalio import worker
from temporalio.client import Client

from .aip_activities import process_aip_activity
from .aip_workflows import AipWorkflow


async def main() -> None:
    target = os.environ.get("TEMPORAL_TARGET", "localhost:7233")
    namespace = os.environ.get("TEMPORAL_NAMESPACE", "default")
    task_queue = os.environ.get("TEMPORAL_TASK_QUEUE", "sip-task-queue")

    client = await Client.connect(target, namespace=namespace)
    async with worker.Worker(
        client,
        task_queue=task_queue,
        workflows=[AipWorkflow],
        activities=[process_aip_activity],
    ):
        print(f"[worker] running on task queue={task_queue}, namespace={namespace}, target={target}")
        await asyncio.Future()  # run forever


if __name__ == "__main__":
    asyncio.run(main())
