"""
CLI to start the AIP Temporal workflow (Fixty deferred).
"""

from __future__ import annotations

import argparse
import asyncio
import uuid

from pathlib import Path

from temporalio.client import Client
from temporalio.common import WorkflowIDReusePolicy

from .aip_workflows import AipWorkflow, AipWorkflowInput


def parse_cli() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Start AIP workflow")
    p.add_argument("--ingest-dir", required=True, help="Directory containing SIPs (dirs or zip/7z)")
    p.add_argument("--fpr-dsn", default="dbname=sip user=sip password=sip host=localhost port=5432")
    p.add_argument("--es-url", default="http://localhost:9200")
    p.add_argument("--es-index", default="sipfiles")
    p.add_argument("--oais-root", default="OAIS_ARCHIVE")
    p.add_argument("--zip-image", default="alpine:latest")
    p.add_argument("--keep", action="store_true")
    p.add_argument("--target", default="localhost:7233")
    p.add_argument("--namespace", default="default")
    p.add_argument("--task-queue", default="sip-task-queue")
    return p.parse_args()


async def main_async() -> None:
    args = parse_cli()
    ingest_dir = Path(args.ingest_dir).expanduser()
    if not ingest_dir.is_dir():
        raise SystemExit(f"Ingest dir not found: {ingest_dir}")

    sip_paths = []
    if ingest_dir.name.startswith("sip_out_"):
        sip_paths.append(str(ingest_dir.resolve()))
    else:
        for p in ingest_dir.iterdir():
            if p.is_dir() and p.name.startswith("sip_out_"):
                sip_paths.append(str(p.resolve()))
            elif p.is_file() and (p.suffix.lower() in {".zip", ".7z"}) and p.name.startswith("sip_out_"):
                sip_paths.append(str(p.resolve()))

    if not sip_paths:
        raise SystemExit(f"No SIP inputs found under {ingest_dir}")

    client = await Client.connect(args.target, namespace=args.namespace)
    wf_id = f"aip-ingest-{ingest_dir.name}-{uuid.uuid4().hex[:8]}"
    handle = await client.start_workflow(
        AipWorkflow.run,
        AipWorkflowInput(
            sip_paths=sip_paths,
            fpr_dsn=args.fpr_dsn,
            es_url=args.es_url,
            es_index=args.es_index,
            oais_root=args.oais_root,
            zip_image=args.zip_image,
            keep=args.keep,
        ),
        id=wf_id,
        task_queue=args.task_queue,
        id_reuse_policy=WorkflowIDReusePolicy.ALLOW_DUPLICATE,
    )
    print(f"Started workflow: {handle.id} run_id={handle.run_id}")
    result = await handle.result()
    print(result)


if __name__ == "__main__":
    asyncio.run(main_async())
