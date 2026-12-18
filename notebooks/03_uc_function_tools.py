# Databricks notebook source
# MAGIC %md
# MAGIC # UC Function Tools for the Learner Success Assistant
# MAGIC
# MAGIC Registers governed Unity Catalog SQL functions that the Progress agent calls (directly or through the Databricks-managed UC functions MCP server): learner progress with weak concepts, and recent interventions.

# COMMAND ----------

# DBTITLE 1,get_learner_progress function
# MAGIC %sql
# MAGIC CREATE OR REPLACE FUNCTION phanitha_test_catalog.coursera_learner_success.get_learner_progress(
# MAGIC   learner_id_input STRING COMMENT 'Learner ID, for example L0001'
# MAGIC )
# MAGIC RETURNS TABLE (
# MAGIC   learner_id STRING, name STRING, preferred_learning_style STRING, preferred_study_time STRING,
# MAGIC   course_id STRING, course_title STRING, current_week INT, days_inactive INT, status STRING,
# MAGIC   weak_concepts STRING, quiz_summary STRING
# MAGIC )
# MAGIC COMMENT 'Returns a learner''s profile preferences and progress per enrolled course: current week, days since last activity, status, weak concepts (best quiz score below 70), and a per-week quiz summary. Use this before giving a learner personalized study advice.'
# MAGIC RETURN
# MAGIC   WITH best AS (
# MAGIC     SELECT learner_id, course_id, week, concept, max(score) AS best_score, max(attempt) AS attempts
# MAGIC     FROM phanitha_test_catalog.coursera_learner_success.quiz_scores
# MAGIC     WHERE learner_id = learner_id_input
# MAGIC     GROUP BY learner_id, course_id, week, concept
# MAGIC   )
# MAGIC   SELECT l.learner_id, l.name, l.preferred_learning_style, l.preferred_study_time,
# MAGIC          e.course_id, e.course_title, e.current_week,
# MAGIC          datediff(current_date(), e.last_active_date) AS days_inactive, e.status,
# MAGIC          coalesce(array_join(array_sort(collect_list(CASE WHEN b.best_score < 70 THEN b.concept END)), ', '), '') AS weak_concepts,
# MAGIC          array_join(array_sort(collect_list(concat('W', b.week, ' ', b.concept, ': best ', b.best_score, ' in ', b.attempts, ' attempt(s)'))), '; ') AS quiz_summary
# MAGIC   FROM phanitha_test_catalog.coursera_learner_success.learners l
# MAGIC   JOIN phanitha_test_catalog.coursera_learner_success.enrollments e ON l.learner_id = e.learner_id
# MAGIC   LEFT JOIN best b ON b.learner_id = e.learner_id AND b.course_id = e.course_id
# MAGIC   WHERE l.learner_id = learner_id_input
# MAGIC   GROUP BY l.learner_id, l.name, l.preferred_learning_style, l.preferred_study_time,
# MAGIC            e.course_id, e.course_title, e.current_week, e.last_active_date, e.status

# COMMAND ----------

# DBTITLE 1,get_recent_interventions function
# MAGIC %sql
# MAGIC CREATE OR REPLACE FUNCTION phanitha_test_catalog.coursera_learner_success.get_recent_interventions(
# MAGIC   learner_id_input STRING COMMENT 'Learner ID, for example L0001'
# MAGIC )
# MAGIC RETURNS TABLE (intervention_type STRING, course_id STRING, summary STRING, created_at TIMESTAMP)
# MAGIC COMMENT 'Returns the 5 most recent interventions (study plans, nudges, escalations) logged for a learner, newest first.'
# MAGIC RETURN
# MAGIC   SELECT intervention_type, course_id, summary, created_at
# MAGIC   FROM phanitha_test_catalog.coursera_learner_success.interventions
# MAGIC   WHERE learner_id = learner_id_input
# MAGIC   ORDER BY created_at DESC
# MAGIC   LIMIT 5

# COMMAND ----------

# DBTITLE 1,Test functions for hero learner
# MAGIC %sql
# MAGIC SELECT * FROM phanitha_test_catalog.coursera_learner_success.get_learner_progress('L0001')