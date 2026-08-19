"""集中保存 U6 真实模型生成且已经人工审核的八条 SQL 候选。"""


U6_FROZEN_SQL_CANDIDATES = {
    "new_lead_count": """SELECT COUNT(DISTINCT lead_id) AS new_lead_count
FROM analytics_safe.leads
WHERE established_at >= '2026-07-01T00:00:00+08:00'
  AND established_at < '2026-08-01T00:00:00+08:00'""",
    "current_stage_distribution": """WITH stage_domain(stage) AS (
  VALUES ('level_one'), ('wechat_guided'), ('wechat_added'), ('deep_consultation')
),
stage_counts AS (
  SELECT current_stage AS stage, count(DISTINCT lead_id) AS lead_count
  FROM analytics_safe.leads
  WHERE established_at >= TIMESTAMPTZ '2026-07-01T00:00:00+08:00'
    AND established_at < TIMESTAMPTZ '2026-08-01T00:00:00+08:00'
  GROUP BY current_stage
)
SELECT sd.stage,
       COALESCE(sc.lead_count, 0) AS lead_count
FROM stage_domain sd
LEFT JOIN stage_counts sc ON sc.stage = sd.stage
ORDER BY CASE sd.stage
           WHEN 'level_one' THEN 1
           WHEN 'wechat_guided' THEN 2
           WHEN 'wechat_added' THEN 3
           WHEN 'deep_consultation' THEN 4
         END""",
    "professional_follow_up_summary": """SELECT
  count(DISTINCT lead_id) AS total_count,
  count(DISTINCT lead_id) FILTER (WHERE need_professional_follow_up IS TRUE) AS review_count,
  (count(DISTINCT lead_id) FILTER (WHERE need_professional_follow_up IS TRUE))::numeric / NULLIF(count(DISTINCT lead_id), 0) AS review_rate
FROM analytics_safe.leads
WHERE established_at >= '2026-07-01T00:00:00+08:00'::timestamptz
  AND established_at < '2026-08-01T00:00:00+08:00'::timestamptz;""",
    "wechat_added_conversion_rate": """WITH cohort AS (
  SELECT DISTINCT lead_id
  FROM analytics_safe.leads
  WHERE established_at >= TIMESTAMPTZ '2026-07-01T00:00:00+08:00'
    AND established_at < TIMESTAMPTZ '2026-08-01T00:00:00+08:00'
),
converted AS (
  SELECT DISTINCT e.lead_id
  FROM analytics_safe.lead_stage_events e
  INNER JOIN cohort c ON e.lead_id = c.lead_id
  WHERE e.stage = 'wechat_added'
    AND e.occurred_at < TIMESTAMPTZ '2026-09-01T00:00:00+08:00'
)
SELECT
  COUNT(DISTINCT c.lead_id) AS total_count,
  COUNT(DISTINCT conv.lead_id) AS converted_count,
  CAST(COUNT(DISTINCT conv.lead_id) AS numeric) / NULLIF(COUNT(DISTINCT c.lead_id), 0) AS conversion_rate
FROM cohort c
LEFT JOIN converted conv ON c.lead_id = conv.lead_id;""",
    "deep_consultation_conversion_rate": """SELECT
  COUNT(DISTINCT l.lead_id) AS total_count,
  COUNT(DISTINCT CASE WHEN e.lead_id IS NOT NULL THEN l.lead_id END) AS converted_count,
  COUNT(DISTINCT CASE WHEN e.lead_id IS NOT NULL THEN l.lead_id END)::numeric / NULLIF(COUNT(DISTINCT l.lead_id), 0) AS conversion_rate
FROM analytics_safe.leads l
LEFT JOIN analytics_safe.lead_stage_events e
  ON l.lead_id = e.lead_id
 AND e.stage = 'deep_consultation'
 AND e.occurred_at < TIMESTAMPTZ '2026-09-01T00:00:00+08:00'
WHERE l.established_at >= TIMESTAMPTZ '2026-07-01T00:00:00+08:00'
  AND l.established_at < TIMESTAMPTZ '2026-08-01T00:00:00+08:00';""",
    "first_wechat_added_duration": """WITH cohort AS (
    SELECT lead_id, established_at
    FROM analytics_safe.leads
    WHERE established_at >= '2026-07-01T00:00:00+08:00'
      AND established_at < '2026-08-01T00:00:00+08:00'
),
first_reach AS (
    SELECT e.lead_id, min(e.occurred_at) AS first_reached_at
    FROM analytics_safe.lead_stage_events e
    JOIN cohort c ON e.lead_id = c.lead_id
    WHERE e.stage = 'wechat_added'
      AND e.occurred_at < '2026-09-01T00:00:00+08:00'
    GROUP BY e.lead_id
),
with_duration AS (
    SELECT c.lead_id, f.first_reached_at - c.established_at AS duration
    FROM cohort c
    LEFT JOIN first_reach f ON c.lead_id = f.lead_id
)
SELECT
    count(*) AS total_count,
    count(duration) AS valid_sample_count,
    percentile_cont(0.5) WITHIN GROUP (ORDER BY duration) AS median_duration
FROM with_duration;""",
    "first_deep_consultation_duration": """WITH cohort_leads AS (
    SELECT lead_id, established_at
    FROM analytics_safe.leads
    WHERE established_at >= TIMESTAMP WITH TIME ZONE '2026-07-01T00:00:00+08:00'
      AND established_at < TIMESTAMP WITH TIME ZONE '2026-08-01T00:00:00+08:00'
),
first_reaches AS (
    SELECT c.lead_id,
           c.established_at,
           MIN(e.occurred_at) AS first_reached_at
    FROM cohort_leads c
    LEFT JOIN analytics_safe.lead_stage_events e
      ON e.lead_id = c.lead_id
     AND e.stage = 'deep_consultation'
     AND e.occurred_at < TIMESTAMP WITH TIME ZONE '2026-09-01T00:00:00+08:00'
    GROUP BY c.lead_id, c.established_at
)
SELECT
    COUNT(*) AS total_count,
    COUNT(first_reached_at) AS valid_sample_count,
    percentile_cont(0.5) WITHIN GROUP (ORDER BY (first_reached_at - established_at)) AS median_duration
FROM first_reaches;""",
    "new_lead_count_by_content_top3": """WITH filtered_leads AS (
    SELECT lead_id, source_platform, source_content_id
    FROM analytics_safe.leads
    WHERE established_at >= '2026-07-01T00:00:00+08:00'::timestamptz
      AND established_at < '2026-08-01T00:00:00+08:00'::timestamptz
      AND source_platform = 'xiaohongshu'
),
grouped AS (
    SELECT l.source_content_id,
           pc.content_name,
           pc.platform,
           pc.published_at,
           count(DISTINCT l.lead_id) AS new_lead_count
    FROM filtered_leads l
    LEFT JOIN analytics_safe.published_contents pc
        ON l.source_content_id = pc.content_id
    GROUP BY l.source_content_id, pc.content_name, pc.platform, pc.published_at
)
SELECT source_content_id, content_name, platform, published_at, new_lead_count
FROM grouped
WHERE source_content_id IS NOT NULL
ORDER BY new_lead_count DESC NULLS LAST, source_content_id ASC
LIMIT 3""",
}
