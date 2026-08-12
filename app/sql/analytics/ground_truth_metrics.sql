-- 第一轮写三条互相独立的 7 月查询
-- 查询范围：[2026-07-01 00:00:00+08:00, 2026-08-01 00:00:00+08:00)

-- 新增线索数
-- 预期返回：6
with dat as (select *
             from analytics.leads
             where established_at >= timestamptz('2026-07-01 00:00:00+08:00')
               and established_at < timestamptz('2026-08-01 00:00:00+08:00'))
select count(distinct lead_id) as new_lead_count
from dat
;


-- 当前阶段分布
-- 预期返回：level_one = 2，wechat_guided = 0，wechat_added = 2，deep_consultation = 2
with dat as (select *
             from analytics.leads
             where established_at >= timestamptz('2026-07-01 00:00:00+08:00')
               and established_at < timestamptz('2026-08-01 00:00:00+08:00')),
     stage_tbl as (select 'level_one' as stage, 1 as sort_order
                   union
                   select 'wechat_guided' as stage, 2 as sort_order
                   union
                   select 'wechat_added' as stage, 3 as sort_order
                   union
                   select 'deep_consultation' as stage, 4 as sort_order)
select stage, count(distinct lead_id) as lead_count
from stage_tbl
         left join dat on dat.current_stage = stage_tbl.stage
group by stage, sort_order
order by sort_order;


-- 专业复核数量与比例
-- 预期返回：total_count = 6，review_count = 2，review_rate = 2 / 6
-- SQL 层的比例应返回数值；分母为零时使用 NULL，以后由结果解释层转换成“不适用”。注意避免整数除法，可以使用数值类型转换和 NULLIF。
with dat as (select *
             from analytics.leads
             where established_at >= timestamptz('2026-07-01 00:00:00+08:00')
               and established_at < timestamptz('2026-08-01 00:00:00+08:00'))
select count(distinct lead_id)                                                      as total_count,
       count(distinct lead_id) filter ( where need_professional_follow_up is True ) as review_count,
       (
           count(distinct lead_id) filter ( where need_professional_follow_up is True )::numeric /
           nullif(count(distinct lead_id), 0)
           )                                                                        as review_rate
from dat;


-- 加企微转化率
-- 分母：7月按 established_at 建档的6条去重线索
-- 分子：6条线索中，截至观察时点存在明确 wechat_added 事件的去重 lead_id
-- 预期返回：total_count = 6，converted_count = 3，conversion_rate = 50%
with total_count as (select count(distinct lead_id) as total_count
                     from analytics.leads
                     where established_at >= timestamptz('2026-07-01 00:00:00+08:00')
                       and established_at < timestamptz('2026-08-01 00:00:00+08:00')),
     converted_count as (select count(distinct leads.lead_id) as converted_count
                         from analytics.leads leads
                                  join analytics.lead_stage_events events
                                            on leads.lead_id = events.lead_id
                         where leads.established_at >= timestamptz('2026-07-01 00:00:00+08:00')
                           and leads.established_at < timestamptz('2026-08-01 00:00:00+08:00')
                           and events.occurred_at < timestamptz('2026-09-01 00:00:00+08:00')
                           and events.stage = 'wechat_added')
select total_count, converted_count, (converted_count::numeric / nullif(total_count, 0)) as conversion_rate
from total_count,
     converted_count;


-- 深度咨询转化率
-- 分母：7月按 established_at 建档的6条去重线索
-- 分子：6条线索中，截至观察时点存在明确 deep_consultation 事件的去重 lead_id
-- 预期返回：total_count = 6，converted_count = 2，conversion_rate = 2 / 6
with total_count as (select count(distinct lead_id) as total_count
                     from analytics.leads
                     where established_at >= timestamptz('2026-07-01 00:00:00+08:00')
                       and established_at < timestamptz('2026-08-01 00:00:00+08:00')),
     converted_count as (select count(distinct leads.lead_id) as converted_count
                         from analytics.leads leads
                                  join analytics.lead_stage_events events
                                            on leads.lead_id = events.lead_id
                         where leads.established_at >= timestamptz('2026-07-01 00:00:00+08:00')
                           and leads.established_at < timestamptz('2026-08-01 00:00:00+08:00')
                           and events.occurred_at < timestamptz('2026-09-01 00:00:00+08:00')
                           and events.stage = 'deep_consultation')
select total_count, converted_count, (converted_count::numeric / nullif(total_count, 0)) as conversion_rate
from total_count,
     converted_count;


-- 首次加企微推进用时
with
    cohort as (
        select lead_id, established_at
        from analytics.leads
        where established_at >= timestamptz '2026-07-01 00:00:00+08:00'
          and established_at < timestamptz '2026-08-01 00:00:00+08:00'
    ),
    first_reached as (
        select cohort.lead_id, established_at, min(occurred_at) as first_reached_at
        from cohort
        join analytics.lead_stage_events events on events.lead_id = cohort.lead_id
        where events.occurred_at < timestamptz '2026-09-01 00:00:00+08:00'
          and events.stage = 'wechat_added'
        group by cohort.lead_id, established_at
    ),
    durations as (
        select lead_id, first_reached_at - established_at as duration
        from first_reached
    )
select
    (select count(*) from cohort) as total_count,
    count(*) as valid_sample_count,
    percentile_cont(0.5) within group ( order by duration ) as median_duration
from durations;
with
    cohort as (
        select lead_id, established_at
        from analytics.leads
        where established_at >= timestamptz '2026-07-01 00:00:00+08:00'
          and established_at < timestamptz '2026-08-01 00:00:00+08:00'
    ),
    first_reached as (
        select cohort.lead_id, established_at, min(occurred_at) as first_reached_at
        from cohort
        join analytics.lead_stage_events events on events.lead_id = cohort.lead_id
        where events.occurred_at < timestamptz '2026-09-01 00:00:00+08:00'
          and events.stage = 'deep_consultation'
        group by cohort.lead_id, established_at
    ),
    durations as (
        select lead_id, first_reached_at - established_at as duration
        from first_reached
    )
select
    (select count(*) from cohort) as total_count,
    count(*) as valid_sample_count,
    percentile_cont(0.5) within group ( order by duration ) as median_duration
from durations;