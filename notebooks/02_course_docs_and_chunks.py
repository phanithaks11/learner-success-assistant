# Databricks notebook source
# MAGIC %md
# MAGIC # Course Documents and Chunks for RAG
# MAGIC
# MAGIC Writes synthetic Coursera course content (lecture transcripts, FAQs, policies, forum threads) to the `course_docs` volume and chunks it into a Delta table with Change Data Feed enabled for an AI Search Delta Sync index.

# COMMAND ----------

# DBTITLE 1,Define course documents
FQ = "phanitha_test_catalog.coursera_learner_success"
VOL = "/Volumes/phanitha_test_catalog/coursera_learner_success/course_docs"

DOCS = [
 # ---------- ML101 lectures ----------
 ("ml101_w1_lecture", "lecture", "ML101", 1, "Week 1: Linear Regression",
  """Linear regression models the relationship between input features and a continuous target by fitting a straight line (or hyperplane). The model predicts y_hat = w * x + b, where w is the weight (slope) and b is the bias (intercept).

In lecture 1.2 we plot house size against price and draw the line that best fits the points. The goal for the rest of the course is to learn how a computer finds the best w and b automatically.

Key takeaways: features are inputs, the target is what we predict, and parameters (w, b) are what the model learns. The Week 1 quiz checks that you can compute a prediction by hand."""),
 ("ml101_w2_lecture", "lecture", "ML101", 2, "Week 2: Cost Functions",
  """A cost function measures how wrong the model's predictions are. For linear regression we use mean squared error (MSE): the average of (y_hat - y)^2 across all training examples.

In lecture 2.1 we visualize the cost as a bowl-shaped surface over w and b. The lowest point of the bowl is the best set of parameters.

Lecture 2.3 explains why we square the errors: it penalizes large mistakes more and gives a smooth surface that is easy to optimize. Understanding this bowl shape is essential before Week 3, where gradient descent walks down the bowl."""),
 ("ml101_w3_lecture", "lecture", "ML101", 3, "Week 3: Gradient Descent",
  """Gradient descent is an iterative algorithm that finds the parameters that minimize the cost function. At each step it computes the gradient (the slope of the cost with respect to each parameter) and moves the parameters a small step in the opposite direction.

The update rule is: w = w - alpha * dJ/dw and b = b - alpha * dJ/db. Alpha is the learning rate, which controls the step size.

Lecture 3.2 (8 minutes) shows the intuition with a ball rolling downhill into the bottom of the bowl from Week 2. Lecture 3.3 covers choosing the learning rate: if alpha is too small, training is very slow; if alpha is too large, the updates overshoot and the cost can diverge.

Lecture 3.4 explains convergence: stop when the cost stops decreasing meaningfully. Common mistakes on the Week 3 quiz: forgetting the minus sign in the update rule, updating w before computing the gradient for b (use simultaneous updates), and confusing the gradient with the cost value."""),
 ("ml101_w3_practice", "lecture", "ML101", 3, "Week 3: Gradient Descent Practice Guide",
  """If you scored below 70 on the Week 3 quiz, follow this short recovery path. Step 1: rewatch lecture 3.2 (8 minutes) on the downhill intuition. Step 2: complete Practice Quiz 3B, which has 5 worked problems on the update rule with step-by-step solutions. Step 3: run the Week 3 lab notebook and change the learning rate to 0.001, 0.1, and 1.0 to see slow convergence, good convergence, and divergence.

Step 4: retake the graded Week 3 quiz. You can retake graded quizzes up to 3 times every 8 hours; your highest score counts.

Learners who prefer short videos can use the 3-minute recap video 'Gradient Descent in 3 Minutes' in the Week 3 resources tab."""),
 ("ml101_w4_lecture", "lecture", "ML101", 4, "Week 4: Logistic Regression",
  """Logistic regression is used for classification. It passes the linear model output through the sigmoid function to produce a probability between 0 and 1.

The cost function changes from MSE to log loss (cross-entropy), but the model is still trained with gradient descent from Week 3. Make sure you are comfortable with gradient descent before starting Week 4.

Lecture 4.3 covers the decision boundary: predict class 1 when the probability is above 0.5."""),
 # ---------- DA201 lectures ----------
 ("da201_w1_lecture", "lecture", "DA201", 1, "Week 1: SELECT and Filtering",
  """SQL queries start with SELECT to choose columns and FROM to choose the table. WHERE filters rows using conditions such as =, >, IN, and LIKE.

Lecture 1.3 shows how NULL behaves: comparisons with NULL return unknown, so use IS NULL or IS NOT NULL."""),
 ("da201_w2_lecture", "lecture", "DA201", 2, "Week 2: Joins",
  """Joins combine rows from two tables using a matching key. INNER JOIN keeps only matches; LEFT JOIN keeps all rows from the left table and fills unmatched columns with NULL.

Lecture 2.2 warns about duplicate keys: joining on a non-unique key multiplies rows and inflates totals."""),
 ("da201_w3_lecture", "lecture", "DA201", 3, "Week 3: Aggregations",
  """GROUP BY collapses rows into groups so you can compute COUNT, SUM, AVG, MIN, and MAX. HAVING filters groups after aggregation, while WHERE filters rows before aggregation."""),
 ("da201_w4_lecture", "lecture", "DA201", 4, "Week 4: Window Functions",
  """Window functions compute values across related rows without collapsing them. ROW_NUMBER, RANK, and running totals use OVER (PARTITION BY ... ORDER BY ...).

Lecture 4.2 compares GROUP BY with window functions using a sales leaderboard example."""),
 # ---------- FAQs ----------
 ("faq_certificates", "faq", None, None, "FAQ: Course Certificates",
  """You earn a shareable certificate when you pass all graded assignments in a course. Certificates appear in your Accomplishments page within 24 hours of completion. You can add them to LinkedIn directly from the certificate page."""),
 ("faq_subscription", "faq", None, None, "FAQ: Subscriptions and Billing",
  """Coursera Plus gives unlimited access to most courses for a monthly or annual fee. You can cancel anytime from Settings > Subscriptions; access continues until the end of the billing period."""),
 ("faq_study_tips", "faq", None, None, "FAQ: Study Tips and Getting Unstuck",
  """If you are stuck on a concept, try these steps: rewatch the specific lecture segment instead of the whole week, use the practice quizzes before the graded quiz, post in the course discussion forum with what you tried, and set a fixed study schedule using Learning Reminders in Settings.

Research-backed tip: short, frequent study sessions (20-30 minutes) are more effective than long cramming sessions."""),
 # ---------- Policies ----------
 ("policy_deadline_extension", "policy", None, None, "Policy: Deadlines and Extensions",
  """Coursera courses use flexible deadlines. If you miss a deadline, you can reset your deadlines from the course home page using the 'Reset deadlines' button; your progress is saved and all completed work carries over.

You can reset deadlines as many times as needed for self-paced courses. For instructor-led or degree courses, extension requests must be submitted to the course staff through the Help Center at least 24 hours before the deadline, and are granted at the instructor's discretion for documented reasons such as illness or emergencies.

Late submissions in instructor-led courses may receive a 10 percent penalty per day unless an extension was approved."""),
 ("policy_honor_code", "policy", None, None, "Policy: Honor Code",
  """All work you submit must be your own. Do not share quiz answers or copy code from other learners. You may discuss concepts in the forums, but do not post graded solutions. Violations can result in a zero score, removal of the certificate, or account suspension."""),
 ("policy_quiz_retakes", "policy", None, None, "Policy: Quiz Retakes",
  """Graded quizzes can be retaken up to 3 times every 8 hours. Your highest score is kept. The passing score for graded quizzes is 70 percent unless the course states otherwise."""),
 # ---------- Forum threads ----------
 ("forum_gd_learning_rate", "forum", "ML101", 3, "Forum: My cost goes up instead of down in gradient descent",
  """Question: My cost keeps increasing every iteration in the Week 3 lab. What am I doing wrong?

Top answer (Mentor): Your learning rate is too large, so each step overshoots the minimum. Try alpha = 0.01 and plot cost versus iteration. Also check that you subtract the gradient (w = w - alpha * gradient), not add it."""),
 ("forum_gd_simultaneous", "forum", "ML101", 3, "Forum: Why do we need simultaneous updates?",
  """Question: Why does the lecture insist on updating w and b at the same time?

Top answer (Mentor): Both gradients must be computed from the same old parameter values. If you update w first and then compute the gradient for b using the new w, you are no longer following the true gradient. Store temp_w and temp_b, then assign both."""),
 ("forum_cost_function", "forum", "ML101", 2, "Forum: Intuition for the cost function bowl",
  """Question: I don't get why the cost is a bowl.

Top answer (Learner): Plot MSE for many values of w with b fixed. You get a U-shape because errors grow as you move away from the best w in either direction."""),
 ("forum_sql_joins", "forum", "DA201", 2, "Forum: My totals doubled after a join",
  """Question: My revenue total doubled after joining orders to customers.

Top answer (Mentor): The customers table probably has duplicate customer_id rows. Deduplicate it first or aggregate before joining."""),
 ("forum_window_functions", "forum", "DA201", 4, "Forum: RANK vs ROW_NUMBER",
  """Question: When should I use RANK instead of ROW_NUMBER?

Top answer (Mentor): RANK gives ties the same rank and skips the next numbers; ROW_NUMBER always gives a unique sequence."""),
]
print(len(DOCS), "documents")

# COMMAND ----------

# DBTITLE 1,Write docs to volume
import os
for doc_id, doc_type, course_id, week, title, body in DOCS:
    with open(f"{VOL}/{doc_id}.md", "w") as f:
        f.write(f"# {title}\n\n{body}\n")
print(sorted(os.listdir(VOL)))

# COMMAND ----------

# DBTITLE 1,Chunk docs into Delta table with CDF
MAX_CHARS = 900
rows = []
for doc_id, doc_type, course_id, week, title, body in DOCS:
    paras = [p.strip() for p in body.split("\n\n") if p.strip()]
    chunks, cur = [], ""
    for p in paras:
        if cur and len(cur) + len(p) > MAX_CHARS:
            chunks.append(cur); cur = p
        else:
            cur = f"{cur}\n\n{p}" if cur else p
    if cur:
        chunks.append(cur)
    for i, c in enumerate(chunks):
        rows.append((f"{doc_id}__{i}", doc_id, doc_type, course_id, week, title,
                     f"{VOL}/{doc_id}.md", f"{title}\n\n{c}"))

spark.sql(f"""
CREATE OR REPLACE TABLE {FQ}.course_doc_chunks (
  chunk_id STRING NOT NULL, doc_id STRING, doc_type STRING, course_id STRING, week INT,
  title STRING, source_path STRING, content STRING,
  CONSTRAINT course_doc_chunks_pk PRIMARY KEY (chunk_id))
COMMENT 'Chunked course content for the Learner Success Assistant RAG index'
TBLPROPERTIES (delta.enableChangeDataFeed = true)
""")
spark.createDataFrame(rows, "chunk_id string, doc_id string, doc_type string, course_id string, week int, title string, source_path string, content string") \
    .write.mode("append").saveAsTable(f"{FQ}.course_doc_chunks")

# COMMAND ----------

# DBTITLE 1,Validate chunks
# MAGIC %sql
# MAGIC SELECT doc_type, count(DISTINCT doc_id) AS docs, count(*) AS chunks, max(length(content)) AS max_len
# MAGIC FROM phanitha_test_catalog.coursera_learner_success.course_doc_chunks
# MAGIC GROUP BY doc_type ORDER BY doc_type