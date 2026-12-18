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

## Roadmap

- Move memory to Lakebase
- MLflow evaluation set and judges
- Deploy to a serving endpoint and add a Databricks App UI

All data is synthetic.
