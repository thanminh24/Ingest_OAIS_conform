"""
Temporal workflows for AIP processing (Fixty deferred).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import timedelta
from typing import List

from temporalio import workflow
from temporalio.common import RetryPolicy, WorkflowIDReusePolicy

from .aip_activities import AipActivityInput, process_aip_activity


@dataclass
class AipWorkflowInput:
    sip_paths: List[str]
    fpr_dsn: str = "dbname=sip user=sip password=sip host=localhost port=5432"
    es_url: str = "http://localhost:9200"
    es_index: str = "sipfiles"
    oais_root: str = "OAIS_ARCHIVE"
    zip_image: str = "alpine:latest"
    keep: bool = False


@workflow.defn
class AipWorkflow:
    """Top-level AIP workflow: fan out per SIP."""

    @workflow.run
    async def run(self, params: AipWorkflowInput) -> List[dict]:
        if not params.sip_paths:
            raise RuntimeError("No SIPs provided to workflow input")

        results: List[AipActivityResult] = []
        for sip_path in params.sip_paths:
            act_input = AipActivityInput(
                sip_path=str(sip_path),
                fpr_dsn=params.fpr_dsn,
                es_url=params.es_url,
                es_index=params.es_index,
                oais_root=params.oais_root,
                zip_image=params.zip_image,
                keep=params.keep,
                workdir="",
            )
            res = await workflow.execute_activity(
                process_aip_activity,
                act_input,
                start_to_close_timeout=timedelta(minutes=30),
                retry_policy=RetryPolicy(
                    initial_interval=timedelta(seconds=5),
                    maximum_interval=timedelta(minutes=2),
                    maximum_attempts=3,
                ),
            )
            results.append(res)
        return results
