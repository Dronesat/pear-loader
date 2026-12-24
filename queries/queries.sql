-- Run: psql -d egi-accounting -v table=egi_table -f queries/queries.sql
-- time is text holding nanoseconds; every value has 19 digits, so text comparison works for ranges
\timing on
\pset pager off

\echo '== 1. ATLAS CPU hours per month, 2023'
SELECT to_char(to_timestamp(time::bigint / 1e9) AT TIME ZONE 'UTC', 'YYYY-MM') AS month,
       round(SUM(raw_cpu_time::double precision)) AS cpu_hours
FROM :"table"
WHERE vo = 'ATLAS' AND time >= '1672531200000000000' AND time < '1704067200000000000'
GROUP BY month ORDER BY month;

\echo '== 2. Top 10 VOs by CPU hours'
SELECT vo, round(SUM(raw_cpu_time::double precision)) AS cpu_hours
FROM :"table" GROUP BY vo ORDER BY cpu_hours DESC LIMIT 10;

\echo '== 3. Jobs per country, 2025'
SELECT country, COALESCE(SUM(job_count::bigint), 0) AS jobs
FROM :"table"
WHERE time >= '1735689600000000000' AND time < '1767225600000000000'
GROUP BY country ORDER BY jobs DESC;

\echo '== 4. Records for site MWT2, VO ATLAS, month 2023-09'
SELECT time, site, vo, ce, benchmark, infra, federation, raw_cpu_time
FROM :"table"
WHERE time = '1693526400000000000' AND site = 'MWT2' AND vo = 'ATLAS';

\echo '== 5. CERN-PROD CPU hours per year'
SELECT to_char(to_timestamp(time::bigint / 1e9) AT TIME ZONE 'UTC', 'YYYY') AS year,
       round(SUM(raw_cpu_time::double precision)) AS cpu_hours
FROM :"table" WHERE site = 'CERN-PROD'
GROUP BY year ORDER BY year;

\echo '== 6. CPU hours per year and infra'
SELECT to_char(to_timestamp(time::bigint / 1e9) AT TIME ZONE 'UTC', 'YYYY') AS year, infra,
       round(SUM(raw_cpu_time::double precision)) AS cpu_hours
FROM :"table" GROUP BY year, infra ORDER BY year, infra;