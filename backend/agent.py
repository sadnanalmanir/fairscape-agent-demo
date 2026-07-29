"""
Groq agent harness for the Fairscape-CLI complete workflow demo.

Implements the observe → reason → act loop with Fairscape tools.
"""

from __future__ import annotations

import json
import os
import socket
from dataclasses import dataclass
from typing import Any

from openai import OpenAI

from tools import TOOLS, WORKSPACE_ROOT, ensure_workspace, execute_tool


@dataclass(frozen=True)
class ProviderConfig:
    name: str
    api_key: str
    base_url: str
    model: str


def resolve_config() -> ProviderConfig:
    """Build Groq config from environment variables.

    Env vars
    --------
    GROQ_API_KEY   (required)
    GROQ_BASE_URL  (default: https://api.groq.com/openai/v1)
    GROQ_MODEL     (default: llama-3.3-70b-versatile)
    """
    return ProviderConfig(
        name="groq",
        api_key=os.environ["GROQ_API_KEY"],
        base_url=os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1"),
        model=os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
    )


SYSTEM_PROMPT = f"""You are a Fairscape research-data agent. You demonstrate the
fairscape-cli complete workflow using tools that wrap the real CLI.

Your workspace is: {WORKSPACE_ROOT}
All paths you pass to tools are relative to that workspace.

Harness behavior:
1. OBSERVE — read the user goal and prior tool results.
2. REASON — decide the next fairscape-cli step (or final answer).
3. ACT — call one or more tools; never invent GUIDs or file contents.

Guidelines:
- When the user asks for the full / complete demo, prefer
  `run_complete_demo_script` (fast, deterministic). Then summarize results
  with `list_workspace` / `extract_guids` / `read_workspace_file`.
- When the user wants step-by-step, call `get_workflow_guide` first, then
  execute tools one phase at a time. ALWAYS reuse GUIDs returned by
  register_dataset / register_software / register_computation.
- If a crate already exists and create fails, either `reset_workspace`
  (confirm='yes') or use a new directory name.
- After finishing, give a clear summary: crate path, key GUIDs, generated
  artifacts (preview, croissant, evidence graph, merkle tree), and what
  each fairscape-cli command did.
- Do not claim you published to Fairscape/Dataverse unless you actually ran
  a publish tool (not available in this demo).
- Keep intermediate reasoning brief; put detail in the final answer.
"""


class AgentHarness:
    """Observe–reason–act loop over Fairscape-CLI tools via Groq."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
        max_steps: int | None = None,
    ):
        config = resolve_config()
        api_key = api_key or config.api_key
        base_url = base_url or config.base_url
        model = model or config.model

        if not api_key:
            raise ValueError("No API key provided. Set GROQ_API_KEY.")

        self.client = OpenAI(
            api_key=api_key,
            base_url=base_url,
            timeout=60,
            max_retries=2,
        )
        self.model = model
        self.provider = config.name
        # Full demo may take many tool rounds if not using the script tool
        self.max_steps = max_steps or int(os.getenv("AGENT_MAX_STEPS", "40"))
        ensure_workspace()

    def run(self, goal: str) -> dict[str, Any]:
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": goal},
        ]
        transcript: list[dict[str, Any]] = []

        for step_num in range(1, self.max_steps + 1):
            try:
                response = self.client.chat.completions.create(
                    model=self.model,
                    messages=messages,
                    tools=TOOLS,
                    tool_choice="auto",
                    temperature=0.1,
                )
            except Exception as exc:
                raise RuntimeError(self._friendly_llm_error(exc)) from exc

            msg = response.choices[0].message
            assistant_entry: dict[str, Any] = {
                "step": step_num,
                "role": "assistant",
                "content": msg.content or "",
                "tool_calls": [],
            }

            if msg.tool_calls:
                for tc in msg.tool_calls:
                    assistant_entry["tool_calls"].append(
                        {
                            "id": tc.id,
                            "name": tc.function.name,
                            "arguments": tc.function.arguments,
                        }
                    )

            transcript.append(assistant_entry)

            if not msg.tool_calls:
                return {
                    "success": True,
                    "final_answer": msg.content or "",
                    "steps_taken": step_num,
                    "model": self.model,
                    "provider": self.provider,
                    "workspace": str(WORKSPACE_ROOT),
                    "transcript": transcript,
                }

            messages.append(
                {
                    "role": "assistant",
                    "content": msg.content,
                    "tool_calls": [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.function.name,
                                "arguments": tc.function.arguments,
                            },
                        }
                        for tc in msg.tool_calls
                    ],
                }
            )

            for tc in msg.tool_calls:
                name = tc.function.name
                try:
                    args = json.loads(tc.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {}

                result = execute_tool(name, args)

                transcript.append(
                    {
                        "step": step_num,
                        "role": "tool",
                        "name": name,
                        "arguments": args,
                        "result": result,
                    }
                )
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": result,
                    }
                )

        return {
            "success": False,
            "final_answer": (
                "Maximum number of steps reached without a final answer. "
                "Try run_complete_demo_script for a one-shot path, or raise AGENT_MAX_STEPS."
            ),
            "steps_taken": self.max_steps,
            "model": self.model,
            "provider": self.provider,
            "workspace": str(WORKSPACE_ROOT),
            "transcript": transcript,
        }

    def _friendly_llm_error(self, exc: Exception) -> str:
        url = str(getattr(self.client, "_base_url", "unknown"))
        chain: list[BaseException] = []
        root: BaseException | None = exc
        while root is not None:
            chain.append(root)
            root = root.__cause__

        def _has_gaierror(e: BaseException) -> bool:
            if isinstance(e, socket.gaierror):
                return True
            for arg in getattr(e, "args", ()):
                if isinstance(arg, Exception) and isinstance(arg, socket.gaierror):
                    return True
            return False

        if any(_has_gaierror(e) for e in chain):
            return (
                f"DNS resolution failed for {url}. "
                "Check network / Docker DNS settings."
            )
        if any(isinstance(e, TimeoutError) for e in chain):
            return f"Connection timed out connecting to {url}."
        return f"Failed to contact {url}: {exc}"
