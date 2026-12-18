# Databricks notebook source
# MAGIC %md
# MAGIC # Learner Success Assistant - Supervisor Agent
# MAGIC
# MAGIC LangGraph supervisor that coordinates three worker agents: **Progress** (UC functions via the managed MCP server), **Knowledge** (RAG over AI Search via the managed MCP server), and **Coach** (writes a study plan and logs an intervention). Long-term learner memory is recalled at the start of every session. MLflow 3 traces every call.
# MAGIC
# MAGIC `recall_memory -> supervisor <-> tools (progress_agent | knowledge_agent | coach_agent | save_learner_memory) -> END`

# COMMAND ----------

# DBTITLE 1,Install libraries
# MAGIC %pip install -q -U databricks-langchain databricks-mcp "langgraph==1.0.10" mlflow databricks-sdk nest_asyncio
# MAGIC %restart_python

# COMMAND ----------

# DBTITLE 1,Config and helpers
import nest_asyncio; nest_asyncio.apply()
import uuid, mlflow
from typing import Annotated, TypedDict
from databricks.sdk import WorkspaceClient
from databricks.sdk.service.sql import StatementParameterListItem
from databricks_mcp import DatabricksMCPClient
from databricks_langchain import ChatDatabricks
from langchain_core.tools import StructuredTool, tool
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage, ToolMessage
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages

CATALOG, SCHEMA = "phanitha_test_catalog", "coursera_learner_success"
FQ = f"{CATALOG}.{SCHEMA}"
WAREHOUSE_ID = "7ee75168ca5e635c"          # Serverless Starter Warehouse, used for tool writes
MODEL = "databricks-claude-sonnet-5-5"     # does not accept a temperature parameter

w = WorkspaceClient()
host = w.config.host.rstrip("/")
FN_MCP = f"{host}/api/2.0/mcp/functions/{CATALOG}/{SCHEMA}"      # managed MCP: UC functions
VS_MCP = f"{host}/api/2.0/mcp/vector-search/{CATALOG}/{SCHEMA}"  # managed MCP: AI Search index
LLM = ChatDatabricks(endpoint=MODEL, temperature=None)

def run_sql(stmt, params):
    """Parameterized SQL on the warehouse (no string interpolation of user values)."""
    r = w.statement_execution.execute_statement(warehouse_id=WAREHOUSE_ID, statement=stmt, wait_timeout="30s",
        parameters=[StatementParameterListItem(name=k, value=v) for k, v in params.items()])
    if r.status.state.value != "SUCCEEDED":
        raise RuntimeError(r.status.error.message if r.status.error else str(r.status.state))
    return (r.result.data_array or []) if r.result else []

run_sql(f"CREATE TABLE IF NOT EXISTS {FQ}.learner_memory (learner_id STRING, memory STRING, created_at TIMESTAMP) "
        "COMMENT 'Long-term learner memory written by the Learner Success Assistant'", {})

# COMMAND ----------

# DBTITLE 1,Tools: managed MCP, intervention log, memory
def mcp_tools(url):
    """Wrap every tool exposed by a Databricks-managed MCP server as a LangChain tool."""
    client = DatabricksMCPClient(server_url=url, workspace_client=w)
    out = []
    for t in client.list_tools():
        def _call(_n=t.name, **kwargs):
            res = client.call_tool(_n, kwargs)
            return "\n".join(c.text for c in res.content if hasattr(c, "text"))
        props = (t.inputSchema or {}).get("properties", {})
        out.append(StructuredTool.from_function(func=_call, name=t.name.split("__")[-1],
            description=(t.description or t.name)[:1000],
            args_schema={"type": "object", "properties": props, "required": list(props)}))
    return out

@tool
def log_intervention(learner_id: str, course_id: str, intervention_type: str, summary: str) -> str:
    """Log an intervention for a learner. intervention_type: study_plan, nudge, policy_answer, or escalation."""
    run_sql(f"INSERT INTO {FQ}.interventions VALUES (:id, :lid, :cid, :t, :s, current_timestamp())",
            {"id": str(uuid.uuid4()), "lid": learner_id, "cid": course_id, "t": intervention_type, "s": summary})
    return "logged"

@tool
def save_learner_memory(learner_id: str, memory: str) -> str:
    """Save one durable fact about the learner (a struggle, a preference, a commitment) for future sessions."""
    run_sql(f"INSERT INTO {FQ}.learner_memory VALUES (:lid, :m, current_timestamp())", {"lid": learner_id, "m": memory})
    return "saved"

def recall_memories(learner_id):
    rows = run_sql(f"SELECT memory, CAST(created_at AS STRING) FROM {FQ}.learner_memory "
                   "WHERE learner_id = :lid ORDER BY created_at DESC LIMIT 10", {"lid": learner_id})
    return "\n".join(f"- ({r[1][:16]}) {r[0]}" for r in rows) or "No prior memories."

progress_mcp, knowledge_mcp = mcp_tools(FN_MCP), mcp_tools(VS_MCP)
print("Progress tools:", [t.name for t in progress_mcp]); print("Knowledge tools:", [t.name for t in knowledge_mcp])

# COMMAND ----------

# DBTITLE 1,Worker agents
def text_of(content):
    """Return only the text parts of a message (drops reasoning blocks some models return)."""
    if isinstance(content, str):
        return content
    return "".join(p.get("text", "") for p in content if isinstance(p, dict) and p.get("type") == "text")

def run_tool_agent(system_prompt, tools, user_msg, max_steps=6):
    """Minimal tool-calling loop used by each worker agent."""
    llm = LLM.bind_tools(tools); by_name = {t.name: t for t in tools}
    msgs = [SystemMessage(system_prompt), HumanMessage(user_msg)]
    for _ in range(max_steps):
        ai = llm.invoke(msgs); msgs.append(ai)
        if not ai.tool_calls:
            return text_of(ai.content)
        for tc in ai.tool_calls:
            try: out = by_name[tc["name"]].invoke(tc["args"])
            except Exception as e: out = f"Tool error: {e}"
            msgs.append(ToolMessage(content=str(out), tool_call_id=tc["id"]))
    return text_of(msgs[-1].content)

PROGRESS_PROMPT = """You are the Progress agent for Coursera. Use get_learner_progress (and get_recent_interventions when useful) to report the learner's facts: courses, current week, days inactive, weak concepts (best score below 70), quiz attempts, and learning preferences. Report facts only; do not give advice."""
KNOWLEDGE_PROMPT = """You are the Knowledge agent for Coursera. Always search the course_doc_chunks_index before answering. Answer only from retrieved content, and cite each source by its title in square brackets, e.g. [Policy: Deadlines and Extensions]. If the content does not cover the question, say so."""
COACH_PROMPT = """You are the Coach agent for Coursera. Given the learner's progress facts and relevant course content, write a short, encouraging, personalized study plan (3-4 numbered steps) that respects their preferred learning style and study time. Keep the source citations you were given. Then call log_intervention once with intervention_type 'study_plan' and a one-sentence summary."""

@tool
def progress_agent(learner_id: str, question: str) -> str:
    """Ask the Progress agent for a learner's enrollment, quiz performance, inactivity, weak concepts and preferences."""
    return run_tool_agent(PROGRESS_PROMPT, progress_mcp, f"Learner ID: {learner_id}\n{question}")

@tool
def knowledge_agent(question: str) -> str:
    """Ask the Knowledge agent to answer from course lectures, practice guides, FAQs, policies and forum threads, with citations."""
    return run_tool_agent(KNOWLEDGE_PROMPT, knowledge_mcp, question)

@tool
def coach_agent(learner_id: str, course_id: str, progress_facts: str, course_content: str) -> str:
    """Ask the Coach agent to write a personalized study plan and log it as an intervention."""
    return run_tool_agent(COACH_PROMPT, [log_intervention],
        f"Learner ID: {learner_id}\nCourse ID: {course_id}\nProgress facts:\n{progress_facts}\nRelevant content:\n{course_content}")

# COMMAND ----------

# DBTITLE 1,Supervisor graph
SUPERVISOR_PROMPT = """You are the Coursera Learner Success Assistant, a supervisor that coordinates specialist agents to help one learner.
Routing rules:
- Learner is struggling, stuck, or asks what to do next: call progress_agent, then knowledge_agent about their weak concept, then coach_agent with both results.
- Policy, deadline, certificate, billing, or course-content questions: call knowledge_agent.
- Never invent progress data or policies; rely on agent results.
- When you learn a durable fact about the learner (a struggle, a preference, a commitment), call save_learner_memory once.
- If you remember the learner from past sessions, acknowledge it briefly.
- Escalate to a human (say so explicitly) for medical, financial hardship, or academic integrity cases.
Reply to the learner warmly and concisely, in the second person, keeping source citations."""

SUP_TOOLS = [progress_agent, knowledge_agent, coach_agent, save_learner_memory]
SUP_LLM = LLM.bind_tools(SUP_TOOLS); SUP_BY_NAME = {t.name: t for t in SUP_TOOLS}

class State(TypedDict):
    messages: Annotated[list, add_messages]
    learner_id: str

def recall_node(state):
    mem = recall_memories(state["learner_id"])
    return {"messages": [SystemMessage(f"{SUPERVISOR_PROMPT}\n\nLearner ID: {state['learner_id']}\n"
                                       f"What you remember about this learner from past sessions:\n{mem}")]}

def supervisor_node(state):
    return {"messages": [SUP_LLM.invoke(state["messages"])]}

def tools_node(state):
    outs = []
    for tc in state["messages"][-1].tool_calls:
        try: out = SUP_BY_NAME[tc["name"]].invoke(tc["args"])
        except Exception as e: out = f"Tool error: {e}"
        outs.append(ToolMessage(content=str(out), tool_call_id=tc["id"], name=tc["name"]))
    return {"messages": outs}

def route(state):
    return "tools" if getattr(state["messages"][-1], "tool_calls", None) else END

g = StateGraph(State)
g.add_node("recall_memory", recall_node); g.add_node("supervisor", supervisor_node); g.add_node("tools", tools_node)
g.add_edge(START, "recall_memory"); g.add_edge("recall_memory", "supervisor")
g.add_conditional_edges("supervisor", route, ["tools", END]); g.add_edge("tools", "supervisor")
graph = g.compile()

mlflow.set_experiment("/Users/phanitha.kommareddi@databricks.com/coursera_learner_success/learner_success_assistant")
mlflow.langchain.autolog()

def ask(learner_id, text):
    """One session = one fresh graph invocation; only long-term memory carries over."""
    res = graph.invoke({"learner_id": learner_id, "messages": [HumanMessage(text)]}, {"recursion_limit": 20})
    called = [tc["name"] for m in res["messages"] if isinstance(m, AIMessage) for tc in (m.tool_calls or [])]
    print("AGENTS CALLED:", called, "\n"); print(text_of(res["messages"][-1].content))

# COMMAND ----------

# DBTITLE 1,Reset demo state for hero learner
# Clears only the hero learner's demo-generated rows so each rehearsal starts clean
for t in ["interventions", "learner_memory"]:
    run_sql(f"DELETE FROM {FQ}.{t} WHERE learner_id = :lid", {"lid": "L0001"})
print(run_sql(f"SELECT (SELECT count(*) FROM {FQ}.interventions WHERE learner_id='L0001'), "
              f"(SELECT count(*) FROM {FQ}.learner_memory WHERE learner_id='L0001')", {}))

# COMMAND ----------

# DBTITLE 1,Demo 1: stuck and thinking of quitting
ask("L0001", "I'm stuck on Week 3 of the ML course and I'm thinking about quitting.")

# COMMAND ----------

# DBTITLE 1,Demo 2: deadline extension policy
ask("L0001", "Can I get an extension on my deadline?")

# COMMAND ----------

# DBTITLE 1,Demo 3: new session, memory recall
ask("L0001", "Hi, I'm back. What should I do next?")

# COMMAND ----------

# DBTITLE 1,Show what the agent wrote
# MAGIC %sql
# MAGIC SELECT 'intervention' AS kind, intervention_type AS type, summary AS detail, created_at FROM phanitha_test_catalog.coursera_learner_success.interventions WHERE learner_id = 'L0001'
# MAGIC UNION ALL
# MAGIC SELECT 'memory', NULL, memory, created_at FROM phanitha_test_catalog.coursera_learner_success.learner_memory WHERE learner_id = 'L0001'
# MAGIC ORDER BY created_at