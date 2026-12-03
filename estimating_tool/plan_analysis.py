"""Connect local page preparation to validated local model inference."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, Sequence

from estimating_tool.model_adapter import (
    DEFAULT_LOCAL_MODEL_TIMEOUT_SECONDS,
    LocalModelAdapter,
    LocalModelTimeoutError,
    ModelOutputValidationError,
    PreparedPageUnavailableError,
)
from estimating_tool.observations import CandidateObservation
from estimating_tool.plan_preprocessing import (
    PageFailure,
    PreparedPage,
    prepare_plan_pages,
)
from estimating_tool.qwen_runtime import DEFAULT_MODEL_PATH, Qwen3VLRuntime


class PageAnalyzer(Protocol):
    def analyze_page(
        self,
        page: PreparedPage,
    ) -> tuple[CandidateObservation, ...]: ...


@dataclass(frozen=True)
class PlanAnalysisResult:
    prepared_pages: tuple[PreparedPage, ...]
    candidates: tuple[CandidateObservation, ...]
    failures: tuple[PageFailure, ...]


def analyze_prepared_pages(
    pages: Sequence[PreparedPage],
    analyzer: PageAnalyzer,
) -> PlanAnalysisResult:
    """Analyze pages independently, retaining successes if another page fails."""
    candidates: list[CandidateObservation] = []
    failures: list[PageFailure] = []
    for page in pages:
        try:
            candidates.extend(analyzer.analyze_page(page))
        except (
            LocalModelTimeoutError,
            ModelOutputValidationError,
            PreparedPageUnavailableError,
        ) as error:
            failures.append(
                PageFailure(
                    source_path=page.source_path,
                    source_page=page.source_page,
                    message=str(error),
                )
            )
    return PlanAnalysisResult(tuple(pages), tuple(candidates), tuple(failures))


def analyze_plan_files(
    sources: Sequence[Path],
    prepared_output_dir: Path,
    model_path: Path = DEFAULT_MODEL_PATH,
    timeout_seconds: float = DEFAULT_LOCAL_MODEL_TIMEOUT_SECONDS,
) -> PlanAnalysisResult:
    """Prepare files and analyze pages with the pinned local Qwen3-VL runtime."""
    preprocessing = prepare_plan_pages(sources, prepared_output_dir)
    if not preprocessing.pages:
        return PlanAnalysisResult((), (), preprocessing.failures)

    runtime = Qwen3VLRuntime(model_path)
    adapter = LocalModelAdapter(runtime, timeout_seconds=timeout_seconds)
    analysis = analyze_prepared_pages(preprocessing.pages, adapter)
    return PlanAnalysisResult(
        prepared_pages=analysis.prepared_pages,
        candidates=analysis.candidates,
        failures=preprocessing.failures + analysis.failures,
    )
