-- 创建 analytics_safe Schema
create schema if not exists analytics_safe;

-- 撤销 PUBLIC 对该 Schema 的权限
revoke all on schema analytics_safe from public;

-- 使用 CREATE OR REPLACE VIEW 创建三个同名安全视图：
create or replace view analytics_safe.published_contents as
    select content_id
         , content_name
         , platform
         , published_at
    from analytics.published_contents;

create or replace view analytics_safe.leads as
    select lead_id,
           established_at,
           source_platform,
           source_content_id,
           current_stage,
           need_professional_follow_up
    from analytics.leads;

create or replace view analytics_safe.lead_stage_events as
    select lead_id,
           stage,
           occurred_at
    from analytics.lead_stage_events;
