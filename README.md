# Coursera Learner Success Assistant

A multi-agent demo on Databricks: a personal study coach that spots a struggling learner, finds the right help in course content, writes a personalized study plan, and remembers the learner across sessions.

## Architecture

```
recall_memory -> supervisor <-> tools -> END
                   |-- progress_agent   -> UC functions via Databricks-managed MCP
                   |-- knowledge_agent  -> AI Search index via Databricks-managed MCP (RAG)
                   |-- coach_agent      -> study plan + log_intervention
                   `-- save_learner_memory
```

| Component | Implementation |
| --- | --- |
| Supervisor | LangGraph `StateGraph` |
| Progress agent | UC SQL functions `get_learner_progress`, `get_recent_interventions` (managed MCP: `/api/2.0/mcp/functions/{catalog}/{schema}`) |
| Knowledge agent | Databricks AI Search Delta Sync index over course docs (managed MCP: `/api/2.0/mcp/vector-search/{catalog}/{schema}`) |
| Coach agent | Personalized plan, writes to `interventions` |
| Memory | `learner_memory` Delta table (planned: Lakebase) |
| Model | `databricks-claude-sonnet-5-5` via `ChatDatabricks` |
| Observability | MLflow 3 tracing (`mlflow.langchain.autolog`) |
| Governance | Unity Catalog for tables, functions, volume, and index |

## Notebooks (run in order)

1. `notebooks/01_synthetic_data` - learners, enrollments, quiz scores, interventions; hero learner L0001 (Maya Patel) stuck on Week 3 gradient descent
2. `notebooks/02_course_docs_and_chunks` - 20 docs (lectures, FAQs, policies, forum threads) to a UC volume and a chunk table with Change Data Feed
3. `notebooks/03_uc_function_tools` - UC function tools
4. `notebooks/04_supervisor_agent` - multi-agent graph and the 3 demo prompts

The AI Search index (`course_doc_chunks_index`, embedding model `databricks-gte-large-en`) was created through the REST API on an existing Standard endpoint; create one on your endpoint before running notebook 04.

## Configuration

Defaults: catalog `phanitha_test_catalog`, schema `coursera_learner_success`, SQL warehouse ID set in `04_supervisor_agent`. Change these constants for your workspace.

## Demo script

1. "I'm stuck on Week 3 of the ML course and I'm thinking about quitting." - progress lookup, RAG, study plan
2. "Can I get an extension on my deadline?" - cited policy answer
3. New session: "Hi, I'm back. What should I do next?" - memory recall
4. Show the MLflow traces and the interventions / memory tables

## Agent Bricks CLI project (`agent_bricks/`)

The notebook agent is migrated to an Agent Bricks CLI project, scaffolded with `agentbricks init --framework langgraph --disable-chat-app` (databricks-agentbricks 0.13.0, Beta).

| Notebook (04) | Agent Bricks project |
| --- | --- |
| Custom `StateGraph` supervisor | `langchain.agents.create_agent` supervisor in `agent/agent.py`, worker agents as tools |
| Hand-built MCP clients for UC functions | `[[tools]]` uc_function entries in `agent.toml` (`agentbricks tools add uc-function`) |
| AI Search MCP client | `DatabricksMCPServer` for `/api/2.0/mcp/vector-search/{catalog}/{schema}` in `agent/mcps.py` |
| Worker agents and prompts | `agent/learner.py` |
| `learner_memory` Delta table + `recall_memory` node | Managed memory store (`[memory_store]` in `agent.toml`), `remember` / `recall` tools |
| In-notebook sessions | Managed session store (`[session_store]`) |
| `mlflow.langchain.autolog` | `[tracing]` experiment in `agent.toml` |
| `databricks-claude-sonnet-5-5` endpoint | `system.ai.claude-sonnet-5-5` through Unity Gateway |

Run from `agent_bricks/`:

```bash
uv tool install databricks-agentbricks
agentbricks login --profile <profile>
cp .env.example .env
uv run pytest
agentbricks dev      # local test
```

Settings come from environment variables: `LSA_CATALOG`, `LSA_SCHEMA`, `LSA_WAREHOUSE_ID`, `LSA_LEARNER_ID` (demo mapping of the signed-in user to a learner, default `L0001`). Memory and session stores are off in local dev unless `AGENT_MEMORY_STORE` / `AGENT_SESSION_STORE` are set in `.env`.

All tools run as the app's service principal: the UC function tools in `agent.toml` use `auth = "app"`, and the AI Search server in `agent/mcps.py` uses the app's workspace client. (`auth = "user"` requires Databricks Apps user-authorization scopes and makes bearer-token calls such as `agentbricks endpoint invoke` fail with `MCP_USER_AUTH_REQUIRED`.)

## Deployment

The deployed app is `agent-bricks-learner-su-xwaytt` (from `deployment_name` in `agent.toml`).

### Prerequisites

- The Agent Memory Sessions preview is enabled in the workspace (otherwise deploy fails with `FEATURE_DISABLED`).
- Notebooks 01-03 have run and the `course_doc_chunks_index` index exists.

### Option A: workspaces that allow workspace-folder app deploys

```bash
cd agent_bricks
agentbricks deploy --no-wait
agentbricks deployments wait agent-bricks-learner-su-xwaytt
```

This creates the app, the memory and session stores, the Runtime Store, the tracing experiment, and the `EXECUTE` resources for the UC function tools, then uploads and deploys the source.

### Option B: workspaces that only allow Git-backed apps

If deploy fails with "Git repository is required for Databricks Apps" or "Apps in this workspace can only be deployed from Git", Agent Bricks CLI 0.13.0 can't do the rollout, because it only deploys from a workspace folder. Use it for provisioning and deploy the code from Git:

1. Create the app with this repo attached (public repo, or add a GitHub credential for the app's service principal for a private repo):

   ```bash
   databricks apps create --no-wait --json '{"name": "agent-bricks-learner-su-xwaytt", "git_repository": {"url": "https://github.com/phanithaks11/learner-success-assistant", "provider": "gitHub"}}'
   ```

2. Run `agentbricks deploy` from `agent_bricks/`. It provisions the stores, Runtime Store, tracing, and tool grants on the existing app and writes the final env into `app.yaml`, then fails only at the source rollout. That failure is expected.
3. Commit and push the updated `app.yaml`. The deployed app reads it from Git, so it must carry the generated env (tracing experiment ID, store names, Runtime Store settings). The values in this repo are for the original workspace; regenerate them for a new one.
4. Add the SQL warehouse as an app resource, keeping the existing resources (`databricks apps create-update <app> --json '{"update_mask": "resources", ...}'` with a `sql_warehouse` entry, `CAN_USE`).
5. Check that `databricks apps get agent-bricks-learner-su-xwaytt` shows `compute_status.state` = `ACTIVE`, then deploy:

   ```bash
   databricks apps deploy agent-bricks-learner-su-xwaytt --git-branch main --git-source-code-path agent_bricks
   ```

To ship code changes, push to `main` and rerun step 5. Rerun steps 2-3 only when `agent.toml` resources change.

### Grants for the app's service principal

Granted by deploy or app resources: `USE CATALOG` / `USE SCHEMA`, `EXECUTE` on `get_learner_progress` and `get_recent_interventions`, and `CAN USE` on the SQL warehouse (Option B step 4).

Grant manually (replace `<sp-client-id>` with `service_principal_client_id` from `databricks apps get`):

```sql
GRANT SELECT ON TABLE phanitha_test_catalog.coursera_learner_success.course_doc_chunks_index TO `<sp-client-id>`;
GRANT SELECT, MODIFY ON TABLE phanitha_test_catalog.coursera_learner_success.interventions TO `<sp-client-id>`;
```

### Test the deployed agent

Apps API routes require OAuth, so a personal access token profile can't call the app. Sign in with `databricks auth login`, then:

```bash
agentbricks endpoint invoke agent-bricks-learner-su-xwaytt --path /api/invocations \
  --json '{"id":"00000000-0000-4000-8000-000000000001","session_id":"demo-1","input":[{"role":"user","content":"Can I get an extension on my deadline?"}]}'
```

Traces land in the `/Shared/agentbricks_traces/learner-success-assistant-xwaytt` experiment.

## Roadmap

- Verify the deployed agent end to end and managed memory across sessions
- MLflow evaluation set and judges

All data is synthetic.
