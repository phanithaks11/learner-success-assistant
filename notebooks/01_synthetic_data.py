# Databricks notebook source
# MAGIC %md
# MAGIC # Coursera Learner Success Assistant - Synthetic Data
# MAGIC
# MAGIC Generates the learner, enrollment, quiz score, and intervention tables in `phanitha_test_catalog.coursera_learner_success`, including the hero learner L0001 (Maya Patel) who is stuck on Week 3 (gradient descent) of Machine Learning Foundations.

# COMMAND ----------

# DBTITLE 1,Config
CATALOG = "phanitha_test_catalog"
SCHEMA = "coursera_learner_success"
FQ = f"{CATALOG}.{SCHEMA}"
spark.sql(f"USE {FQ}")

import random, datetime
random.seed(42)
TODAY = datetime.date.today()

COURSES = {
    "ML101": {"title": "Machine Learning Foundations",
              "weeks": {1: "linear regression", 2: "cost functions", 3: "gradient descent", 4: "logistic regression"}},
    "DA201": {"title": "Data Analytics with SQL",
              "weeks": {1: "select and filtering", 2: "joins", 3: "aggregations", 4: "window functions"}},
}

# COMMAND ----------

# DBTITLE 1,Generate learners, enrollments, quiz scores
FIRST = ["Maya","Liam","Aisha","Diego","Chen","Sofia","Arjun","Emma","Kenji","Zara","Noah","Priya","Lucas","Fatima","Omar","Hana","Mateo","Ava","Ravi","Lena"]
LAST = ["Patel","Smith","Khan","Garcia","Wang","Rossi","Sharma","Brown","Sato","Ali","Miller","Iyer","Silva","Haddad","Nasser","Kim","Lopez","Jones","Rao","Muller"]
STYLES = ["short videos", "reading notes", "hands-on labs", "practice quizzes"]
SCHEDULES = ["weekday evenings", "weekends", "early mornings", "lunch breaks"]
TZ = ["America/New_York", "America/Los_Angeles", "Europe/London", "Asia/Kolkata", "Asia/Tokyo"]

learners, enrollments, quizzes = [], [], []
for i in range(1, 201):
    lid = f"L{i:04d}"
    if i == 1:  # hero learner
        name, style, sched, tz = "Maya Patel", "short videos", "weekends", "America/New_York"
    else:
        name = f"{random.choice(FIRST)} {random.choice(LAST)}"
        style, sched, tz = random.choice(STYLES), random.choice(SCHEDULES), random.choice(TZ)
    learners.append((lid, name, f"{name.lower().replace(' ', '.')}{i}@example.com", style, sched, tz,
                     TODAY - datetime.timedelta(days=random.randint(30, 400))))

    course_ids = ["ML101"] if i == 1 else random.sample(list(COURSES), k=random.choice([1, 1, 2]))
    for cid in course_ids:
        if i == 1:
            cur_week, inactive = 3, 5
        else:
            cur_week, inactive = random.randint(1, 4), random.choice([0, 0, 1, 2, 3, 7, 14, 21])
        status = "active" if inactive < 14 else "at_risk"
        enrollments.append((lid, cid, COURSES[cid]["title"], TODAY - datetime.timedelta(days=random.randint(20, 60)),
                            cur_week, TODAY - datetime.timedelta(days=inactive), status))
        for wk in range(1, cur_week + 1):
            concept = COURSES[cid]["weeks"][wk]
            if i == 1:
                attempts_scores = [(1, 88)] if wk == 1 else [(1, 79)] if wk == 2 else [(1, 42), (2, 48)]
            else:
                n = random.choice([1, 1, 2])
                attempts_scores = [(a, random.randint(35, 100)) for a in range(1, n + 1)]
            for att, sc in attempts_scores:
                quizzes.append((lid, cid, f"{cid}-W{wk}-Q", wk, concept, att, sc, sc >= 70,
                                TODAY - datetime.timedelta(days=(cur_week - wk) * 7 + 5 - att)))

print(len(learners), len(enrollments), len(quizzes))

# COMMAND ----------

# DBTITLE 1,Write Delta tables
spark.createDataFrame(learners, "learner_id string, name string, email string, preferred_learning_style string, preferred_study_time string, timezone string, signup_date date") \
    .write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(f"{FQ}.learners")

spark.createDataFrame(enrollments, "learner_id string, course_id string, course_title string, enrolled_date date, current_week int, last_active_date date, status string") \
    .write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(f"{FQ}.enrollments")

spark.createDataFrame(quizzes, "learner_id string, course_id string, quiz_id string, week int, concept string, attempt int, score int, passed boolean, taken_date date") \
    .write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(f"{FQ}.quiz_scores")

spark.sql(f"""
CREATE TABLE IF NOT EXISTS {FQ}.interventions (
  intervention_id STRING, learner_id STRING, course_id STRING, intervention_type STRING,
  summary STRING, created_at TIMESTAMP)
COMMENT 'Interventions logged by the Learner Success Assistant'
""")

for t, c in [("learners", "Learner profiles with learning preferences"),
             ("enrollments", "Course enrollments with current week and last activity"),
             ("quiz_scores", "Quiz attempts by learner, week, and concept; passed = score >= 70")]:
    spark.sql(f"COMMENT ON TABLE {FQ}.{t} IS '{c}'")

# COMMAND ----------

# DBTITLE 1,Validate hero learner and row counts
# MAGIC %sql
# MAGIC SELECT 'learners' t, count(*) n FROM phanitha_test_catalog.coursera_learner_success.learners
# MAGIC UNION ALL SELECT 'enrollments', count(*) FROM phanitha_test_catalog.coursera_learner_success.enrollments
# MAGIC UNION ALL SELECT 'quiz_scores', count(*) FROM phanitha_test_catalog.coursera_learner_success.quiz_scores
# MAGIC UNION ALL SELECT 'interventions', count(*) FROM phanitha_test_catalog.coursera_learner_success.interventions
# MAGIC UNION ALL SELECT 'hero_failed_gd_attempts', count(*) FROM phanitha_test_catalog.coursera_learner_success.quiz_scores
# MAGIC   WHERE learner_id = 'L0001' AND concept = 'gradient descent' AND NOT passed
# MAGIC UNION ALL SELECT 'hero_days_inactive', datediff(current_date(), last_active_date) FROM phanitha_test_catalog.coursera_learner_success.enrollments
# MAGIC   WHERE learner_id = 'L0001'