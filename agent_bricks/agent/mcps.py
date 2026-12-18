"""MCP servers the agent builds itself, joined with the ones declared in ``agent.toml``.

The UC function tools are declared in agent.toml (``agentbricks tools add uc-function``). The AI
Search index is exposed through the Databricks-managed vector-search MCP server, added here.
"""

from databricks_langchain import DatabricksMCPServer

from agent.learner import CATALOG, SCHEMA
from databricks_agentkit import workspace_client, workspace_headers


def build_mcp_servers() -> list[DatabricksMCPServer]:
    client = workspace_client()
    host = client.config.host.rstrip("/")
    return [
        DatabricksMCPServer(
            name="course-knowledge",
            url=f"{host}/api/2.0/mcp/vector-search/{CATALOG}/{SCHEMA}",
            headers=workspace_headers() or None,
            workspace_client=client,
        ),
    ]
