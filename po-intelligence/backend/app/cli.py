"""CLI entrypoint: python -m app.cli"""

from __future__ import annotations

from pathlib import Path

import typer

from app.services.pipeline import compare_models_on_folder, ingest_folder_cli, run_extract_folder

app = typer.Typer(help="PO Intelligence extraction and ingestion CLI (local Ollama only).")

COMPARE_MODELS = [
    "qwen3:14b",
    "gemma3:27b",
    "mistral-small3.2:24b",
]


@app.command("extract")
def extract_command(
    input_dir: Path = typer.Argument(..., help="Folder containing sample PDFs"),
    out: Path = typer.Option(..., "--out", help="Output directory for JSON + Excel"),
    model: str | None = typer.Option(None, "--model", help="Override Ollama extraction model"),
) -> None:
    """Run full extraction pipeline → per-PDF JSON + combined Excel."""
    result = run_extract_folder(input_dir, out, model=model)
    typer.echo(
        f"Processed {result['processed']} PDF(s), failed {result['failed']}. "
        f"Excel: {result.get('excel')}"
    )


@app.command("compare")
def compare_command(
    input_dir: Path = typer.Argument(..., help="Folder containing sample PDFs"),
    truth: Path = typer.Option(..., "--truth", help="Ground truth JSON path"),
    out: Path = typer.Option(..., "--out", help="Output directory for comparison report"),
) -> None:
    """Benchmark extraction models against ground truth."""
    report = compare_models_on_folder(input_dir, truth, out, COMPARE_MODELS)
    typer.echo(f"Report written to {report.get('report_path')}")


@app.command("ingest")
def ingest_command(
    input_dir: Path = typer.Argument(..., help="Folder containing PDFs to ingest"),
    resume: bool = typer.Option(False, "--resume", help="Resume from state file"),
) -> None:
    """Bulk ingest PDFs into Postgres with resume + dead-letter support."""
    result = ingest_folder_cli(input_dir, resume=resume)
    typer.echo(
        f"Ingested {result['ingested']}, skipped {result['skipped']}, failed {result['failed']}. "
        f"State: {result['state_path']}"
    )


def main() -> None:
    """Typer main."""
    app()


if __name__ == "__main__":
    main()