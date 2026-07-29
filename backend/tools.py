"""
Fairscape-CLI tools for the Groq agent harness.

Each tool wraps one or more `fairscape-cli` commands (or a small helper) used
in the official complete workflow demo:

  https://fairscape.github.io/fairscape-cli/workflows/complete-demo/

All file paths are jailed under WORKSPACE_ROOT so the agent cannot write
outside the demo workspace.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import textwrap
from pathlib import Path
from typing import Any, Callable

import pandas as pd

# ---------------------------------------------------------------------------
# Workspace jail
# ---------------------------------------------------------------------------

WORKSPACE_ROOT = Path(
    os.getenv("FAIRSCAPE_WORKSPACE", Path(__file__).resolve().parent / "workspace")
).resolve()

CLI = os.getenv("FAIRSCAPE_CLI", "fairscape-cli")
CMD_TIMEOUT = int(os.getenv("FAIRSCAPE_CMD_TIMEOUT", "120"))
MAX_OUTPUT_CHARS = 12_000

SOFTWARE_PY = textwrap.dedent(
    """\
    import pandas as pd
    import sys

    def process_data(input_file, output_file):
        data = pd.read_csv(input_file)
        data['sum'] = data['value1'] + data['value2']
        data['product'] = data['value1'] * data['value2']
        data.to_csv(output_file, index=False)
        print(f"Processing complete. Results saved to {output_file}")

    if __name__ == "__main__":
        if len(sys.argv) >= 3:
            process_data(sys.argv[1], sys.argv[2])
        else:
            print("Usage: python software.py input.csv output.csv")
    """
)

WORKFLOW_GUIDE = textwrap.dedent(
    """\
    # Fairscape-CLI Complete Workflow Demo (agent edition)

    Follow these steps in order for the simple-computation demo. Paths are
    relative to the agent workspace root.

    ## Step 1 — Local files + computation RO-Crate

    1. setup_computation_files(crate_dir="simple-computation")
       Creates simple-computation/input.csv and software.py.

    2. rocrate_create(
         path="simple-computation",
         name="Simple Computation Example",
         organization_name="Example Organization",
         project_name="Data Processing Demo",
         description="A simple demonstration of data processing in an RO-Crate",
         keywords="computation,demo,rocrate",
         date_published="2025-04-16")

    3. register_dataset(
         crate_path="simple-computation",
         name="Input Dataset",
         author="Example Author",
         version="1.0",
         date_published="2025-04-16",
         description="Input data for computation example",
         keywords="data,input",
         data_format="csv",
         filepath="input.csv")
       → SAVE the returned GUID as INPUT_GUID

    4. register_software(
         crate_path="simple-computation",
         name="Data Processing Software",
         author="Example Developer",
         version="1.0",
         description="Software that computes sum and product of two columns",
         keywords="software,processing",
         file_format="py",
         filepath="software.py",
         date_modified="2025-04-16")
       → SAVE the returned GUID as SOFTWARE_GUID

    5. schema_create_tabular(
         schema_file="simple-computation/input_schema.json",
         name="Input Dataset Schema",
         description="Schema for the input data used in the computation example",
         separator=",")

    6. schema_add_property(
         schema_file="simple-computation/input_schema.json",
         prop_type="integer", name="value1", index=0, description="Column value1")
       schema_add_property(
         schema_file="simple-computation/input_schema.json",
         prop_type="integer", name="value2", index=1, description="Column value2")

    7. schema_add_to_crate(
         crate_path="simple-computation",
         schema_file="simple-computation/input_schema.json")

    8. schema_validate(
         schema_file="simple-computation/input_schema.json",
         data_file="simple-computation/input.csv")

    9. run_python_script(
         script_path="simple-computation/software.py",
         args="simple-computation/input.csv simple-computation/output.csv")

    10. register_computation(
          crate_path="simple-computation",
          name="Data Processing Computation",
          run_by="Example Researcher",
          date_created="2025-04-16",
          description="Computation that generates sum and product of input values",
          keywords="computation,processing",
          used_software="<SOFTWARE_GUID>",
          used_dataset="<INPUT_GUID>",
          command="python software.py input.csv output.csv")
        → SAVE COMPUTATION_GUID

    11. register_dataset(
          crate_path="simple-computation",
          name="Output Dataset",
          author="Example Author",
          version="1.0",
          date_published="2025-04-16",
          description="Output data from computation example",
          keywords="data,output",
          data_format="csv",
          filepath="output.csv",
          generated_by="<COMPUTATION_GUID>")
        → SAVE OUTPUT_GUID

    12. schema_infer(
          input_file="simple-computation/output.csv",
          schema_file="simple-computation/output_schema.json",
          name="Output Dataset Schema",
          description="Schema for the output data used in the computation example",
          rocrate_path="simple-computation")

    13. schema_validate(
          schema_file="simple-computation/output_schema.json",
          data_file="simple-computation/output.csv")

    14. build_subcrate(crate_path="simple-computation")
        Generates preview HTML, Croissant, evidence graph, Merkle tree.

    ## Step 2 (optional) — External BioProject import

    import_bioproject(accession="PRJDB2884", output_dir="sra-crate",
                      author="Demo Author")

    ## Step 3 (optional) — Unified release

    Place subcrates under a release folder (or use workspace root that already
    contains simple-computation), then:
    build_release(release_dir=".", name=..., organization_name=..., ...)
    build_datasheet(crate_path=".")

    ## Inspection helpers

    - list_workspace(path=".")
    - read_workspace_file(path="simple-computation/ro-crate-metadata.json")
    - extract_guids(crate_path="simple-computation")
    - get_workflow_guide()  (this document)

    Always use the exact GUIDs returned by register_* tools in later steps.
    After finishing, summarize what was created and list key output files.
    """
)


def ensure_workspace() -> Path:
    WORKSPACE_ROOT.mkdir(parents=True, exist_ok=True)
    return WORKSPACE_ROOT


def resolve_path(rel: str | None, *, must_exist: bool = False) -> Path:
    """Resolve a relative path inside the workspace jail."""
    ensure_workspace()
    if rel is None or str(rel).strip() in ("", ".", "./"):
        path = WORKSPACE_ROOT
    else:
        raw = str(rel).strip().lstrip("/")
        path = (WORKSPACE_ROOT / raw).resolve()

    try:
        path.relative_to(WORKSPACE_ROOT)
    except ValueError as exc:
        raise ValueError(f"Path escapes workspace jail: {rel}") from exc

    if must_exist and not path.exists():
        raise FileNotFoundError(f"Path does not exist: {rel}")
    return path


def workspace_rel(path: Path) -> str:
    """Return a path relative to WORKSPACE_ROOT for fairscape-cli.

    fairscape-cli schema validation rejects absolute paths as 'not safe'.
    Running the CLI with cwd=WORKSPACE_ROOT and relative path args avoids that.
    """
    path = path.resolve()
    try:
        rel = path.relative_to(WORKSPACE_ROOT)
    except ValueError as exc:
        raise ValueError(f"Path outside workspace: {path}") from exc
    return "." if str(rel) == "." else str(rel)


def _truncate(text: str, limit: int = MAX_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n... [truncated, {len(text) - limit} more chars]"


def run_cli(args: list[str], *, cwd: Path | None = None) -> dict[str, Any]:
    """Run fairscape-cli and capture output (cwd defaults to workspace root)."""
    ensure_workspace()
    cmd = [CLI, *args]
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd or WORKSPACE_ROOT),
            capture_output=True,
            text=True,
            timeout=CMD_TIMEOUT,
            env={**os.environ, "PYTHONUNBUFFERED": "1"},
        )
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "command": " ".join(cmd),
            "stdout": "",
            "stderr": f"Command timed out after {CMD_TIMEOUT}s",
            "returncode": -1,
            "guid": None,
        }
    except FileNotFoundError:
        return {
            "ok": False,
            "command": " ".join(cmd),
            "stdout": "",
            "stderr": (
                f"Executable not found: {CLI}. "
                "Install with: pip install fairscape-cli"
            ),
            "returncode": -1,
            "guid": None,
        }

    stdout = (proc.stdout or "").strip()
    stderr = (proc.stderr or "").strip()
    # fairscape-cli often prints the GUID alone on stdout for register_* cmds
    guid = None
    for line in reversed(stdout.splitlines()):
        line = line.strip()
        if line.startswith("ark:"):
            guid = line
            break
        m = re.search(r"(ark:[^\s]+)", line)
        if m and "ark:59852" in m.group(1):
            guid = m.group(1)
            break

    return {
        "ok": proc.returncode == 0,
        "command": " ".join(cmd),
        "stdout": _truncate(stdout),
        "stderr": _truncate(stderr),
        "returncode": proc.returncode,
        "guid": guid,
    }


def _format_cli_result(result: dict[str, Any]) -> str:
    parts = [f"$ {result['command']}", f"exit={result['returncode']}"]
    if result.get("guid"):
        parts.append(f"GUID: {result['guid']}")
    if result.get("stdout"):
        parts.append("--- stdout ---\n" + result["stdout"])
    if result.get("stderr"):
        parts.append("--- stderr ---\n" + result["stderr"])
    if not result["ok"]:
        parts.insert(0, "ERROR: command failed")
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Tool implementations
# ---------------------------------------------------------------------------

def tool_get_workflow_guide() -> str:
    return WORKFLOW_GUIDE


def tool_setup_computation_files(crate_dir: str = "simple-computation") -> str:
    """Create sample input.csv and software.py for the simple computation demo."""
    crate = resolve_path(crate_dir)
    crate.mkdir(parents=True, exist_ok=True)

    input_csv = crate / "input.csv"
    software = crate / "software.py"

    df = pd.DataFrame(
        {
            "value1": [10, 20, 30, 40, 50],
            "value2": [5, 15, 25, 35, 45],
        }
    )
    df.to_csv(input_csv, index=False)
    software.write_text(SOFTWARE_PY)

    rel = crate.relative_to(WORKSPACE_ROOT)
    return (
        f"Created computation workspace at {rel}/\n"
        f"  - {rel}/input.csv  (5 rows, value1 + value2)\n"
        f"  - {rel}/software.py  (computes sum and product)\n"
        f"Next: rocrate_create(path=\"{rel}\", ...)"
    )


def tool_rocrate_create(
    path: str,
    name: str,
    organization_name: str,
    project_name: str,
    description: str,
    keywords: str = "demo,rocrate",
    date_published: str = "2025-04-16",
    author: str = "",
    version: str = "1.0",
) -> str:
    crate = resolve_path(path)
    crate.mkdir(parents=True, exist_ok=True)
    args = [
        "rocrate",
        "create",
        "--name",
        name,
        "--organization-name",
        organization_name,
        "--project-name",
        project_name,
        "--date-published",
        date_published,
        "--description",
        description,
        "--version",
        version,
    ]
    for kw in keywords.split(","):
        kw = kw.strip()
        if kw:
            args.extend(["--keywords", kw])
    if author:
        args.extend(["--author", author])
    # fairscape-cli expects the path as a trailing argument (relative to workspace)
    args.append(workspace_rel(crate))
    return _format_cli_result(run_cli(args))


def tool_register_dataset(
    crate_path: str,
    name: str,
    author: str,
    description: str,
    filepath: str,
    data_format: str = "csv",
    version: str = "1.0",
    date_published: str = "2025-04-16",
    keywords: str = "data",
    generated_by: str = "",
) -> str:
    crate = resolve_path(crate_path, must_exist=True)
    # filepath is relative to the crate (as in the official demo)
    args = [
        "rocrate",
        "register",
        "dataset",
        workspace_rel(crate),
        "--name",
        name,
        "--author",
        author,
        "--version",
        version,
        "--date-published",
        date_published,
        "--description",
        description,
        "--data-format",
        data_format,
        "--filepath",
        filepath if filepath.startswith("./") else f"./{filepath.lstrip('./')}",
    ]
    for kw in keywords.split(","):
        kw = kw.strip()
        if kw:
            args.extend(["--keywords", kw])
    if generated_by:
        args.extend(["--generated-by", generated_by])
    return _format_cli_result(run_cli(args))


def tool_register_software(
    crate_path: str,
    name: str,
    author: str,
    description: str,
    filepath: str,
    file_format: str = "py",
    version: str = "1.0",
    date_modified: str = "2025-04-16",
    keywords: str = "software",
) -> str:
    crate = resolve_path(crate_path, must_exist=True)
    args = [
        "rocrate",
        "register",
        "software",
        workspace_rel(crate),
        "--name",
        name,
        "--author",
        author,
        "--version",
        version,
        "--description",
        description,
        "--file-format",
        file_format,
        "--filepath",
        filepath if filepath.startswith("./") else f"./{filepath.lstrip('./')}",
        "--date-modified",
        date_modified,
    ]
    for kw in keywords.split(","):
        kw = kw.strip()
        if kw:
            args.extend(["--keywords", kw])
    return _format_cli_result(run_cli(args))


def tool_register_computation(
    crate_path: str,
    name: str,
    run_by: str,
    description: str,
    used_software: str,
    used_dataset: str,
    command: str,
    date_created: str = "2025-04-16",
    keywords: str = "computation",
) -> str:
    crate = resolve_path(crate_path, must_exist=True)
    args = [
        "rocrate",
        "register",
        "computation",
        workspace_rel(crate),
        "--name",
        name,
        "--run-by",
        run_by,
        "--date-created",
        date_created,
        "--description",
        description,
        "--used-software",
        used_software,
        "--used-dataset",
        used_dataset,
        "--command",
        command,
    ]
    for kw in keywords.split(","):
        kw = kw.strip()
        if kw:
            args.extend(["--keywords", kw])
    return _format_cli_result(run_cli(args))


def tool_schema_create_tabular(
    schema_file: str,
    name: str,
    description: str,
    separator: str = ",",
    header: bool = True,
) -> str:
    path = resolve_path(schema_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    args = [
        "schema",
        "create-tabular",
        "--name",
        name,
        "--description",
        description,
        "--separator",
        separator,
        workspace_rel(path),
    ]
    # --header is a flag defaulting to True in the CLI; only pass when True is fine
    # (CLI uses is_flag default True). We leave default as-is.
    if not header:
        # CLI has --header as flag default True; no --no-header, so we skip.
        # Documented demo always uses header=true for CSV.
        pass
    return _format_cli_result(run_cli(args))


def tool_schema_add_property(
    schema_file: str,
    prop_type: str,
    name: str,
    index: int,
    description: str,
    pattern: str = "",
    minimum: float | None = None,
    maximum: float | None = None,
) -> str:
    path = resolve_path(schema_file, must_exist=True)
    prop_type = prop_type.lower().strip()
    allowed = {"string", "integer", "number", "boolean"}
    if prop_type not in allowed:
        return f"Error: prop_type must be one of {sorted(allowed)}"

    args = [
        "schema",
        "add-property",
        prop_type,
        "--name",
        name,
        "--index",
        str(int(index)),
        "--description",
        description,
        workspace_rel(path),
    ]
    if pattern and prop_type == "string":
        # insert pattern option before path
        args = args[:-1] + ["--pattern", pattern, args[-1]]
    if prop_type in ("integer", "number"):
        extra: list[str] = []
        if minimum is not None:
            extra.extend(["--minimum", str(minimum)])
        if maximum is not None:
            extra.extend(["--maximum", str(maximum)])
        if extra:
            args = args[:-1] + extra + [args[-1]]
    return _format_cli_result(run_cli(args))


def tool_schema_add_to_crate(crate_path: str, schema_file: str) -> str:
    crate = resolve_path(crate_path, must_exist=True)
    schema = resolve_path(schema_file, must_exist=True)
    return _format_cli_result(
        run_cli(
            [
                "schema",
                "add-to-crate",
                workspace_rel(crate),
                workspace_rel(schema),
            ]
        )
    )


def tool_schema_validate(schema_file: str, data_file: str) -> str:
    schema = resolve_path(schema_file, must_exist=True)
    data = resolve_path(data_file, must_exist=True)
    return _format_cli_result(
        run_cli(
            [
                "schema",
                "validate",
                "--schema",
                workspace_rel(schema),
                "--data",
                workspace_rel(data),
            ]
        )
    )


def tool_schema_infer(
    input_file: str,
    schema_file: str,
    name: str,
    description: str,
    rocrate_path: str = "",
) -> str:
    data = resolve_path(input_file, must_exist=True)
    schema = resolve_path(schema_file)
    schema.parent.mkdir(parents=True, exist_ok=True)
    args = [
        "schema",
        "infer",
        "--name",
        name,
        "--description",
        description,
    ]
    if rocrate_path:
        crate = resolve_path(rocrate_path, must_exist=True)
        args.extend(["--rocrate-path", workspace_rel(crate)])
    args.extend([workspace_rel(data), workspace_rel(schema)])
    return _format_cli_result(run_cli(args))


def tool_run_python_script(script_path: str, args: str = "") -> str:
    script = resolve_path(script_path, must_exist=True)
    argv = [a for a in args.split() if a]
    # Keep path args relative to workspace so scripts and jail stay consistent
    resolved_argv: list[str] = []
    for a in argv:
        if a.startswith("-"):
            resolved_argv.append(a)
            continue
        try:
            resolved_argv.append(workspace_rel(resolve_path(a)))
        except (ValueError, FileNotFoundError):
            resolved_argv.append(a)

    cmd = ["python3", workspace_rel(script), *resolved_argv]
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(WORKSPACE_ROOT),
            capture_output=True,
            text=True,
            timeout=CMD_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return f"Error: script timed out after {CMD_TIMEOUT}s"
    out = [
        f"$ {' '.join(cmd)}",
        f"exit={proc.returncode}",
    ]
    if proc.stdout:
        out.append("--- stdout ---\n" + _truncate(proc.stdout.strip()))
    if proc.stderr:
        out.append("--- stderr ---\n" + _truncate(proc.stderr.strip()))
    if proc.returncode != 0:
        out.insert(0, "ERROR: script failed")
    return "\n".join(out)


def tool_build_subcrate(crate_path: str) -> str:
    crate = resolve_path(crate_path, must_exist=True)
    return _format_cli_result(run_cli(["build", "subcrate", workspace_rel(crate)]))


def tool_build_evidence_graph(
    crate_path: str,
    ark_id: str,
    output_file: str = "",
) -> str:
    crate = resolve_path(crate_path, must_exist=True)
    args = ["build", "evidence-graph", workspace_rel(crate), ark_id]
    if output_file:
        out = resolve_path(output_file)
        out.parent.mkdir(parents=True, exist_ok=True)
        args.extend(["--output-file", workspace_rel(out)])
    return _format_cli_result(run_cli(args))


def tool_build_release(
    release_dir: str,
    name: str,
    organization_name: str,
    project_name: str,
    description: str,
    keywords: str = "release,demo",
    version: str = "1.0",
    guid: str = "",
    publisher: str = "Example Publisher",
    principal_investigator: str = "Dr. Example PI",
    contact_email: str = "example@example.org",
    license_url: str = "https://creativecommons.org/licenses/by/4.0/",
    human_subject: str = "No",
) -> str:
    release = resolve_path(release_dir)
    release.mkdir(parents=True, exist_ok=True)
    args = [
        "build",
        "release",
        workspace_rel(release),
        "--name",
        name,
        "--organization-name",
        organization_name,
        "--project-name",
        project_name,
        "--description",
        description,
        "--version",
        version,
        "--license",
        license_url,
        "--publisher",
        publisher,
        "--principal-investigator",
        principal_investigator,
        "--contact-email",
        contact_email,
        "--human-subject",
        human_subject,
    ]
    for kw in keywords.split(","):
        kw = kw.strip()
        if kw:
            args.extend(["--keywords", kw])
    if guid:
        args.extend(["--guid", guid])
    return _format_cli_result(run_cli(args))


def tool_build_datasheet(crate_path: str) -> str:
    crate = resolve_path(crate_path, must_exist=True)
    return _format_cli_result(run_cli(["build", "datasheet", workspace_rel(crate)]))


def tool_import_bioproject(
    accession: str,
    output_dir: str,
    author: str = "Demo Author",
    api_key: str = "",
) -> str:
    out = resolve_path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    args = [
        "import",
        "bioproject",
        "--accession",
        accession,
        "--output-dir",
        workspace_rel(out),
        "--author",
        author,
    ]
    if api_key:
        args.extend(["--api-key", api_key])
    else:
        args.extend(["--api-key", ""])
    return _format_cli_result(run_cli(args))


def tool_list_workspace(path: str = ".") -> str:
    root = resolve_path(path)
    if not root.exists():
        return f"Path does not exist: {path}"
    if root.is_file():
        return f"File: {root.relative_to(WORKSPACE_ROOT)} ({root.stat().st_size} bytes)"

    lines: list[str] = [f"Workspace listing for {path or '.'}:"]
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(WORKSPACE_ROOT)
        if p.is_dir():
            lines.append(f"  dir  {rel}/")
        else:
            lines.append(f"  file {rel}  ({p.stat().st_size} bytes)")
    if len(lines) == 1:
        lines.append("  (empty)")
    return _truncate("\n".join(lines))


def tool_read_workspace_file(path: str, max_chars: int = 6000) -> str:
    file_path = resolve_path(path, must_exist=True)
    if not file_path.is_file():
        return f"Error: not a file: {path}"
    try:
        text = file_path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return f"Error reading file: {exc}"
    limit = max(500, min(int(max_chars or 6000), 20_000))
    header = f"=== {file_path.relative_to(WORKSPACE_ROOT)} ({len(text)} chars) ===\n"
    return header + _truncate(text, limit)


def tool_extract_guids(crate_path: str) -> str:
    """Parse @id GUIDs and types from ro-crate-metadata.json."""
    crate = resolve_path(crate_path, must_exist=True)
    meta = crate / "ro-crate-metadata.json"
    if not meta.exists():
        return f"Error: no ro-crate-metadata.json in {crate_path}"
    try:
        data = json.loads(meta.read_text())
    except json.JSONDecodeError as exc:
        return f"Error parsing metadata: {exc}"

    graph = data.get("@graph") or []
    rows: list[str] = [f"GUIDs in {crate_path}:"]
    for node in graph:
        if not isinstance(node, dict):
            continue
        nid = node.get("@id")
        ntype = node.get("@type")
        name = node.get("name", "")
        if not nid or nid in ("./," , "ro-crate-metadata.json"):
            continue
        if isinstance(ntype, list):
            ntype = ", ".join(str(t) for t in ntype)
        rows.append(f"  - {nid}")
        rows.append(f"      type: {ntype}  name: {name}")
    if len(rows) == 1:
        rows.append("  (none found)")
    return "\n".join(rows)


def tool_reset_workspace(confirm: str = "") -> str:
    """Dangerous: wipe the demo workspace. Requires confirm='yes'."""
    if confirm.strip().lower() != "yes":
        return "Refused. Pass confirm='yes' to wipe the workspace."
    ensure_workspace()
    for child in WORKSPACE_ROOT.iterdir():
        if child.name.startswith("."):
            continue
        if child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()
    return f"Workspace wiped: {WORKSPACE_ROOT}"


def tool_run_complete_demo_script() -> str:
    """
    Run the entire simple-computation demo non-interactively via the same
    tool sequence (deterministic path for demos / tests).
    """
    steps: list[str] = []

    def step(label: str, fn: Callable[[], str]) -> None:
        steps.append(f"\n===== {label} =====")
        try:
            steps.append(fn())
        except Exception as exc:  # noqa: BLE001 — surface tool errors to agent
            steps.append(f"ERROR in {label}: {exc}")

    step("1. setup files", lambda: tool_setup_computation_files("simple-computation"))
    step(
        "2. create rocrate",
        lambda: tool_rocrate_create(
            path="simple-computation",
            name="Simple Computation Example",
            organization_name="Example Organization",
            project_name="Data Processing Demo",
            description="A simple demonstration of data processing in an RO-Crate",
            keywords="computation,demo,rocrate",
            date_published="2025-04-16",
        ),
    )

    input_out = tool_register_dataset(
        crate_path="simple-computation",
        name="Input Dataset",
        author="Example Author",
        description="Input data for computation example",
        filepath="input.csv",
        keywords="data,input",
    )
    steps.append("\n===== 3. register input dataset =====\n" + input_out)
    input_guid = _extract_guid_line(input_out)

    software_out = tool_register_software(
        crate_path="simple-computation",
        name="Data Processing Software",
        author="Example Developer",
        description="Software that computes sum and product of two columns",
        filepath="software.py",
        keywords="software,processing",
    )
    steps.append("\n===== 4. register software =====\n" + software_out)
    software_guid = _extract_guid_line(software_out)

    step(
        "5. create input schema",
        lambda: tool_schema_create_tabular(
            schema_file="simple-computation/input_schema.json",
            name="Input Dataset Schema",
            description="Schema for the input data used in the computation example",
        ),
    )
    step(
        "6a. add value1 property",
        lambda: tool_schema_add_property(
            schema_file="simple-computation/input_schema.json",
            prop_type="integer",
            name="value1",
            index=0,
            description="Column value1",
        ),
    )
    step(
        "6b. add value2 property",
        lambda: tool_schema_add_property(
            schema_file="simple-computation/input_schema.json",
            prop_type="integer",
            name="value2",
            index=1,
            description="Column value2",
        ),
    )
    step(
        "7. schema add-to-crate",
        lambda: tool_schema_add_to_crate(
            "simple-computation", "simple-computation/input_schema.json"
        ),
    )
    step(
        "8. validate input",
        lambda: tool_schema_validate(
            "simple-computation/input_schema.json",
            "simple-computation/input.csv",
        ),
    )
    step(
        "9. run computation",
        lambda: tool_run_python_script(
            "simple-computation/software.py",
            "simple-computation/input.csv simple-computation/output.csv",
        ),
    )

    if not input_guid or not software_guid:
        steps.append(
            "ERROR: missing GUIDs from register steps; cannot register computation."
        )
        return _truncate("\n".join(steps))

    comp_out = tool_register_computation(
        crate_path="simple-computation",
        name="Data Processing Computation",
        run_by="Example Researcher",
        description="Computation that generates sum and product of input values",
        used_software=software_guid,
        used_dataset=input_guid,
        command="python software.py input.csv output.csv",
        keywords="computation,processing",
    )
    steps.append("\n===== 10. register computation =====\n" + comp_out)
    computation_guid = _extract_guid_line(comp_out)

    out_ds = tool_register_dataset(
        crate_path="simple-computation",
        name="Output Dataset",
        author="Example Author",
        description="Output data from computation example",
        filepath="output.csv",
        keywords="data,output",
        generated_by=computation_guid or "",
    )
    steps.append("\n===== 11. register output dataset =====\n" + out_ds)

    step(
        "12. infer output schema",
        lambda: tool_schema_infer(
            input_file="simple-computation/output.csv",
            schema_file="simple-computation/output_schema.json",
            name="Output Dataset Schema",
            description="Schema for the output data used in the computation example",
            rocrate_path="simple-computation",
        ),
    )
    step(
        "13. validate output",
        lambda: tool_schema_validate(
            "simple-computation/output_schema.json",
            "simple-computation/output.csv",
        ),
    )
    step("14. build subcrate", lambda: tool_build_subcrate("simple-computation"))
    step("15. list workspace", lambda: tool_list_workspace("simple-computation"))
    steps.append(
        "\n===== DONE =====\n"
        "Simple computation RO-Crate is ready under simple-computation/.\n"
        f"INPUT_GUID={input_guid}\n"
        f"SOFTWARE_GUID={software_guid}\n"
        f"COMPUTATION_GUID={computation_guid}\n"
    )
    return _truncate("\n".join(steps), 20_000)


def _extract_guid_line(tool_output: str) -> str | None:
    m = re.search(r"GUID:\s*(ark:\S+)", tool_output)
    if m:
        return m.group(1)
    m = re.search(r"(ark:59852/[^\s]+)", tool_output)
    return m.group(1) if m else None


# ---------------------------------------------------------------------------
# OpenAI-compatible tool schemas + dispatch
# ---------------------------------------------------------------------------

TOOL_HANDLERS: dict[str, Callable[..., str]] = {
    "get_workflow_guide": lambda **_: tool_get_workflow_guide(),
    "setup_computation_files": lambda **kw: tool_setup_computation_files(
        kw.get("crate_dir", "simple-computation")
    ),
    "rocrate_create": lambda **kw: tool_rocrate_create(
        path=kw["path"],
        name=kw["name"],
        organization_name=kw["organization_name"],
        project_name=kw["project_name"],
        description=kw["description"],
        keywords=kw.get("keywords", "demo,rocrate"),
        date_published=kw.get("date_published", "2025-04-16"),
        author=kw.get("author", ""),
        version=kw.get("version", "1.0"),
    ),
    "register_dataset": lambda **kw: tool_register_dataset(
        crate_path=kw["crate_path"],
        name=kw["name"],
        author=kw["author"],
        description=kw["description"],
        filepath=kw["filepath"],
        data_format=kw.get("data_format", "csv"),
        version=kw.get("version", "1.0"),
        date_published=kw.get("date_published", "2025-04-16"),
        keywords=kw.get("keywords", "data"),
        generated_by=kw.get("generated_by", ""),
    ),
    "register_software": lambda **kw: tool_register_software(
        crate_path=kw["crate_path"],
        name=kw["name"],
        author=kw["author"],
        description=kw["description"],
        filepath=kw["filepath"],
        file_format=kw.get("file_format", "py"),
        version=kw.get("version", "1.0"),
        date_modified=kw.get("date_modified", "2025-04-16"),
        keywords=kw.get("keywords", "software"),
    ),
    "register_computation": lambda **kw: tool_register_computation(
        crate_path=kw["crate_path"],
        name=kw["name"],
        run_by=kw["run_by"],
        description=kw["description"],
        used_software=kw["used_software"],
        used_dataset=kw["used_dataset"],
        command=kw["command"],
        date_created=kw.get("date_created", "2025-04-16"),
        keywords=kw.get("keywords", "computation"),
    ),
    "schema_create_tabular": lambda **kw: tool_schema_create_tabular(
        schema_file=kw["schema_file"],
        name=kw["name"],
        description=kw["description"],
        separator=kw.get("separator", ","),
        header=bool(kw.get("header", True)),
    ),
    "schema_add_property": lambda **kw: tool_schema_add_property(
        schema_file=kw["schema_file"],
        prop_type=kw["prop_type"],
        name=kw["name"],
        index=int(kw["index"]),
        description=kw["description"],
        pattern=kw.get("pattern", ""),
        minimum=kw.get("minimum"),
        maximum=kw.get("maximum"),
    ),
    "schema_add_to_crate": lambda **kw: tool_schema_add_to_crate(
        kw["crate_path"], kw["schema_file"]
    ),
    "schema_validate": lambda **kw: tool_schema_validate(
        kw["schema_file"], kw["data_file"]
    ),
    "schema_infer": lambda **kw: tool_schema_infer(
        input_file=kw["input_file"],
        schema_file=kw["schema_file"],
        name=kw["name"],
        description=kw["description"],
        rocrate_path=kw.get("rocrate_path", ""),
    ),
    "run_python_script": lambda **kw: tool_run_python_script(
        kw["script_path"], kw.get("args", "")
    ),
    "build_subcrate": lambda **kw: tool_build_subcrate(kw["crate_path"]),
    "build_evidence_graph": lambda **kw: tool_build_evidence_graph(
        kw["crate_path"], kw["ark_id"], kw.get("output_file", "")
    ),
    "build_release": lambda **kw: tool_build_release(
        release_dir=kw["release_dir"],
        name=kw["name"],
        organization_name=kw["organization_name"],
        project_name=kw["project_name"],
        description=kw["description"],
        keywords=kw.get("keywords", "release,demo"),
        version=kw.get("version", "1.0"),
        guid=kw.get("guid", ""),
        publisher=kw.get("publisher", "Example Publisher"),
        principal_investigator=kw.get("principal_investigator", "Dr. Example PI"),
        contact_email=kw.get("contact_email", "example@example.org"),
        license_url=kw.get("license_url", "https://creativecommons.org/licenses/by/4.0/"),
        human_subject=kw.get("human_subject", "No"),
    ),
    "build_datasheet": lambda **kw: tool_build_datasheet(kw["crate_path"]),
    "import_bioproject": lambda **kw: tool_import_bioproject(
        accession=kw["accession"],
        output_dir=kw["output_dir"],
        author=kw.get("author", "Demo Author"),
        api_key=kw.get("api_key", ""),
    ),
    "list_workspace": lambda **kw: tool_list_workspace(kw.get("path", ".")),
    "read_workspace_file": lambda **kw: tool_read_workspace_file(
        kw["path"], int(kw.get("max_chars") or 6000)
    ),
    "extract_guids": lambda **kw: tool_extract_guids(kw["crate_path"]),
    "reset_workspace": lambda **kw: tool_reset_workspace(kw.get("confirm", "")),
    "run_complete_demo_script": lambda **_: tool_run_complete_demo_script(),
}


def _fn(
    name: str,
    description: str,
    properties: dict[str, Any],
    required: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required or [],
            },
        },
    }


TOOLS: list[dict[str, Any]] = [
    _fn(
        "get_workflow_guide",
        "Return the step-by-step fairscape-cli complete demo workflow guide. "
        "Call this first when the user asks to run the demo or you need the plan.",
        {},
    ),
    _fn(
        "setup_computation_files",
        "Create sample input.csv and software.py for the simple computation demo.",
        {
            "crate_dir": {
                "type": "string",
                "description": "Directory under workspace (default simple-computation)",
            }
        },
    ),
    _fn(
        "rocrate_create",
        "Create a new RO-Crate directory with fairscape-cli rocrate create.",
        {
            "path": {"type": "string", "description": "Crate directory path"},
            "name": {"type": "string"},
            "organization_name": {"type": "string"},
            "project_name": {"type": "string"},
            "description": {"type": "string"},
            "keywords": {
                "type": "string",
                "description": "Comma-separated keywords",
            },
            "date_published": {"type": "string"},
            "author": {"type": "string"},
            "version": {"type": "string"},
        },
        ["path", "name", "organization_name", "project_name", "description"],
    ),
    _fn(
        "register_dataset",
        "Register a dataset in an RO-Crate. Returns a GUID — save it for later steps.",
        {
            "crate_path": {"type": "string"},
            "name": {"type": "string"},
            "author": {"type": "string"},
            "description": {"type": "string"},
            "filepath": {
                "type": "string",
                "description": "Path relative to crate, e.g. input.csv",
            },
            "data_format": {"type": "string"},
            "version": {"type": "string"},
            "date_published": {"type": "string"},
            "keywords": {"type": "string"},
            "generated_by": {
                "type": "string",
                "description": "Optional computation GUID that produced this dataset",
            },
        },
        ["crate_path", "name", "author", "description", "filepath"],
    ),
    _fn(
        "register_software",
        "Register software metadata in an RO-Crate. Returns a GUID.",
        {
            "crate_path": {"type": "string"},
            "name": {"type": "string"},
            "author": {"type": "string"},
            "description": {"type": "string"},
            "filepath": {"type": "string"},
            "file_format": {"type": "string"},
            "version": {"type": "string"},
            "date_modified": {"type": "string"},
            "keywords": {"type": "string"},
        },
        ["crate_path", "name", "author", "description", "filepath"],
    ),
    _fn(
        "register_computation",
        "Register a computation linking used software + dataset GUIDs. Returns a GUID.",
        {
            "crate_path": {"type": "string"},
            "name": {"type": "string"},
            "run_by": {"type": "string"},
            "description": {"type": "string"},
            "used_software": {"type": "string", "description": "Software GUID (ark:...)"},
            "used_dataset": {"type": "string", "description": "Dataset GUID (ark:...)"},
            "command": {"type": "string"},
            "date_created": {"type": "string"},
            "keywords": {"type": "string"},
        },
        [
            "crate_path",
            "name",
            "run_by",
            "description",
            "used_software",
            "used_dataset",
            "command",
        ],
    ),
    _fn(
        "schema_create_tabular",
        "Create an empty tabular schema JSON file (fairscape-cli schema create-tabular).",
        {
            "schema_file": {"type": "string"},
            "name": {"type": "string"},
            "description": {"type": "string"},
            "separator": {"type": "string"},
            "header": {"type": "boolean"},
        },
        ["schema_file", "name", "description"],
    ),
    _fn(
        "schema_add_property",
        "Add a column property to a tabular schema (string|integer|number|boolean).",
        {
            "schema_file": {"type": "string"},
            "prop_type": {
                "type": "string",
                "description": "string | integer | number | boolean",
            },
            "name": {"type": "string"},
            "index": {"type": "integer"},
            "description": {"type": "string"},
            "pattern": {"type": "string"},
            "minimum": {"type": "number"},
            "maximum": {"type": "number"},
        },
        ["schema_file", "prop_type", "name", "index", "description"],
    ),
    _fn(
        "schema_add_to_crate",
        "Register a schema file with an RO-Crate.",
        {
            "crate_path": {"type": "string"},
            "schema_file": {"type": "string"},
        },
        ["crate_path", "schema_file"],
    ),
    _fn(
        "schema_validate",
        "Validate a data file against a schema.",
        {
            "schema_file": {"type": "string"},
            "data_file": {"type": "string"},
        },
        ["schema_file", "data_file"],
    ),
    _fn(
        "schema_infer",
        "Infer a schema from a data file; optionally append to an RO-Crate.",
        {
            "input_file": {"type": "string"},
            "schema_file": {"type": "string"},
            "name": {"type": "string"},
            "description": {"type": "string"},
            "rocrate_path": {"type": "string"},
        },
        ["input_file", "schema_file", "name", "description"],
    ),
    _fn(
        "run_python_script",
        "Run a Python script inside the workspace (e.g. the computation software).",
        {
            "script_path": {"type": "string"},
            "args": {
                "type": "string",
                "description": "Space-separated arguments (paths resolved in jail)",
            },
        },
        ["script_path"],
    ),
    _fn(
        "build_subcrate",
        "Build subcrate artifacts: inverse links, evidence graph, Croissant, preview, Merkle tree.",
        {"crate_path": {"type": "string"}},
        ["crate_path"],
    ),
    _fn(
        "build_evidence_graph",
        "Generate a provenance evidence graph for a specific ARK id in a crate.",
        {
            "crate_path": {"type": "string"},
            "ark_id": {"type": "string"},
            "output_file": {"type": "string"},
        },
        ["crate_path", "ark_id"],
    ),
    _fn(
        "build_release",
        "Build a unified release RO-Crate that links subcrates with rich metadata.",
        {
            "release_dir": {"type": "string"},
            "name": {"type": "string"},
            "organization_name": {"type": "string"},
            "project_name": {"type": "string"},
            "description": {"type": "string"},
            "keywords": {"type": "string"},
            "version": {"type": "string"},
            "guid": {"type": "string"},
            "publisher": {"type": "string"},
            "principal_investigator": {"type": "string"},
            "contact_email": {"type": "string"},
            "license_url": {"type": "string"},
            "human_subject": {"type": "string"},
        },
        [
            "release_dir",
            "name",
            "organization_name",
            "project_name",
            "description",
        ],
    ),
    _fn(
        "build_datasheet",
        "Generate an HTML datasheet for an RO-Crate or release.",
        {"crate_path": {"type": "string"}},
        ["crate_path"],
    ),
    _fn(
        "import_bioproject",
        "Import an NCBI BioProject into a new RO-Crate (needs network).",
        {
            "accession": {"type": "string", "description": "e.g. PRJDB2884"},
            "output_dir": {"type": "string"},
            "author": {"type": "string"},
            "api_key": {"type": "string"},
        },
        ["accession", "output_dir"],
    ),
    _fn(
        "list_workspace",
        "List files under a workspace path.",
        {"path": {"type": "string"}},
    ),
    _fn(
        "read_workspace_file",
        "Read a text file from the workspace (metadata JSON, CSV, HTML, etc.).",
        {
            "path": {"type": "string"},
            "max_chars": {"type": "integer"},
        },
        ["path"],
    ),
    _fn(
        "extract_guids",
        "List entity @id GUIDs and types from an RO-Crate's metadata.",
        {"crate_path": {"type": "string"}},
        ["crate_path"],
    ),
    _fn(
        "reset_workspace",
        "Wipe the demo workspace. Requires confirm='yes'.",
        {"confirm": {"type": "string"}},
        ["confirm"],
    ),
    _fn(
        "run_complete_demo_script",
        "Run the entire simple-computation fairscape-cli demo in one shot "
        "(deterministic sequence of all steps). Prefer this when the user wants "
        "the full demo without hand-holding each step.",
        {},
    ),
]


def execute_tool(name: str, args: dict[str, Any]) -> str:
    handler = TOOL_HANDLERS.get(name)
    if handler is None:
        return f"Unknown tool: {name}. Available: {', '.join(sorted(TOOL_HANDLERS))}"
    try:
        return handler(**(args or {}))
    except TypeError as exc:
        return f"Error: bad arguments for {name}: {exc}"
    except (ValueError, FileNotFoundError, OSError) as exc:
        return f"Error: {exc}"
    except Exception as exc:  # noqa: BLE001
        return f"Error executing {name}: {exc}"
