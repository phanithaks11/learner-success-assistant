"""Coursera Learner Success Assistant: prompts, worker agents, and the intervention-log tool.

The supervisor in ``agent.py`` calls three worker agents as tools:

* progress_agent  - UC functions get_learner_progress / get_recent_interventions (declared in agent.toml)
* knowledge_agent - RAG over the AI Search index course_doc_chunks_index (managed MCP, see mcps.py)
* coach_agent     - writes a personalized study plan and logs it to the interventions table
"""

import asyncio
import os
import uuid
from typing import Any

from databricks.sdk import WorkspaceClient
from databricks.sdk.service.sql import StatementParameterListItem
from langchain.agents import create_agent
from langchain_core.tools import BaseTool, tool

CATALOG = os.getenv("LSA_CATALOG", "phanitha_test_catalog")
SCHEMA = os.getenv("LSA_SCHEMA", "coursera_learner_success")
FQ = f"{CATALOG}.{SCHEMA}"
WAREHOUSE_ID = os.getenv("LSA_WAREHOUSE_ID", "7ee75168ca5e635c")
# Demo mapping from the signed-in user to a learner record. Replace with a real identity lookup.
LEARNER_ID = os.getenv("LSA_LEARNER_ID", "L0001")
VECTOR_INDEX = "course_doc_chunks_index"
PROGRESS_TOOLS = ("get_learner_progress", "get_recent_interventions")

PROGRESS_PROMPT = """You are the Progress agent for Coursera. Use get_learner_progress (and get_recent_interventions when useful) to report the learner's facts: courses, current week, days inactive, weak concepts (best score below 70), quiz attempts, and learning preferences. Report facts only; do not give advice."""

KNOWLEDGE_PROMPT = """You are the Knowledge agent for Coursera. Always search the course_doc_chunks_index before answering. Answer only from retrieved content, and cite each source by its title in square brackets, e.g. [Policy: Deadlines and Extensions]. If the content does not cover the question, say so."""

COACH_PROMPT = """You are the Coach agent for Coursera. Given the learner's progress facts and relevant course content, write a short, encouraging, personalized study plan (3-4 numbered steps) that respects their preferred learning style and study time. Keep the source citations you were given. Then call log_intervention once with intervention_type 'study_plan' and a one-sentence summary."""

SUPERVISOR_PROMPT = """You are the Coursera Learner Success Assistant, a supervisor that coordinates specialist agents to help one learner.
The signed-in learner's ID is {learner_id}.
Memory:
- If the recall tool is available, call it once at the start of the conversation to retrieve what you remember about this learner, and acknowledge relevant memories briefly.
- When you learn a durable fact about the learner (a struggle, a preference, a commitment), call remember once.
Routing rules:
- Learner is struggling, stuck, or asks what to do next: call progress_agent, then knowledge_agent about their weak concept, then coach_agent with both results.
- Policy, deadline, certificate, billing, or course-content questions: call knowledge_agent.
- Never invent progress data or policies; rely on agent results.
- Escalate to a human (say so explicitly) for medical, financial hardship, or academic integrity cases.
Reply to the learner warmly and concisely, in the second person, keeping source citations."""


def supervisor_prompt() -> str:
    return SUPERVISOR_PROMPT.format(learner_id=LEARNER_ID)


def text_of(content: Any) -> str:
    """Return only the text parts of a message (drops reasoning blocks some models return)."""
    if isinstance(content, str):
        return content
    return "".join(
        p.get("text", "") for p in content if isinstance(p, dict) and p.get("type") == "text"
    )


def run_sql(client: WorkspaceClient, statement: str, params: dict[str, str]) -> list:
    """Parameterized SQL on the warehouse (user values are never interpolated into SQL)."""
    r = client.statement_execution.execute_statement(
        warehouse_id=WAREHOUSE_ID,
        statement=statement,
        wait_timeout="30s",
        parameters=[StatementParameterListItem(name=k, value=v) for k, v in params.items()],
    )
    if r.status.state.value != "SUCCEEDED":
        raise RuntimeError(r.status.error.message if r.status.error else str(r.status.state))
    return (r.result.data_array or []) if r.result else []


def make_log_intervention(client: WorkspaceClient) -> BaseTool:
    @tool
    async def log_intervention(
        learner_id: str, course_id: str, intervention_type: str, summary: str
    ) -> str:
        """Log an intervention for a learner. intervention_type: study_plan, nudge, policy_answer, or escalation."""
        await asyncio.to_thread(
            run_sql,
            client,
            f"INSERT INTO {FQ}.interventions VALUES (:id, :lid, :cid, :t, :s, current_timestamp())",
            {"id": str(uuid.uuid4()), "lid": learner_id, "cid": course_id,
             "t": intervention_type, "s": summary},
        )
        return "logged"

    return log_intervention


async def _ask(agent: Any, message: str) -> str:
    result = await agent.ainvoke({"messages": [{"role": "user", "content": message}]})
    return text_of(result["messages"][-1].content)


def build_worker_tools(model: Any, mcp: list[BaseTool], client: WorkspaceClient) -> list[BaseTool]:
    """Build the three worker agents and expose each to the supervisor as a tool."""
    progress_tools = [t for t in mcp if any(n in t.name for n in PROGRESS_TOOLS)]
    knowledge_tools = [t for t in mcp if VECTOR_INDEX in t.name]
    missing = [n for n, ts in (("UC function", progress_tools), ("AI Search", knowledge_tools)) if not ts]
    if missing:
        raise RuntimeError(
            f"Missing {' and '.join(missing)} tools; found {[t.name for t in mcp]}. "
            "Check agent.toml and agent/mcps.py."
        )

    progress = create_agent(model=model, tools=progress_tools, system_prompt=PROGRESS_PROMPT)
    knowledge = create_agent(model=model, tools=knowledge_tools, system_prompt=KNOWLEDGE_PROMPT)
    coach = create_agent(
        model=model, tools=[make_log_intervention(client)], system_prompt=COACH_PROMPT
    )

    @tool
    async def progress_agent(learner_id: str, question: str) -> str:
        """Ask the Progress agent for a learner's enrollment, quiz performance, inactivity, weak concepts and preferences."""
        return await _ask(progress, f"Learner ID: {learner_id}\n{question}")

    @tool
    async def knowledge_agent(question: str) -> str:
        """Ask the Knowledge agent to answer from course lectures, practice guides, FAQs, policies and forum threads, with citations."""
        return await _ask(knowledge, question)

    @tool
    async def coach_agent(
        learner_id: str, course_id: str, progress_facts: str, course_content: str
    ) -> str:
        """Ask the Coach agent to write a personalized study plan and log it as an intervention."""
        return await _ask(
            coach,
            f"Learner ID: {learner_id}\nCourse ID: {course_id}\n"
            f"Progress facts:\n{progress_facts}\nRelevant content:\n{course_content}",
        )

    return [progress_agent, knowledge_agent, coach_agent]
