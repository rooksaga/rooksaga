-- development-additive
-- How long history is kept is a choice of the administrator. Without one nothing changes.
CREATE TABLE keep_choice (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    -- Days. Empty: forever.
    logs integer CHECK (logs IN (30,90,365)),
    versions integer CHECK (versions IN (365,730,1825)),
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX keep_choice_latest ON keep_choice(tenant,id DESC);
CREATE TABLE keep_run (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    gone jsonb NOT NULL CHECK (jsonb_typeof(gone)='object'),
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX keep_run_latest ON keep_run(tenant,id DESC);

-- Without these every removed entry would search the whole table that points at it.
CREATE INDEX ci_fact_reading ON ci_fact(reading);
CREATE INDEX discovery_finding_run ON discovery_finding(run_id);
CREATE INDEX discovery_schedule_run ON discovery_schedule(run_id);
CREATE INDEX autopilot_change_run ON autopilot_change(run_id);

-- The one rule for what is old, used by the look before and by the step itself. The newest entry about each thing always stays,
-- and so does everything that something else still points to. Of the versions of a record the newest one before the limit
-- stays too, so every day inside the limit still has its answer.
CREATE FUNCTION old_history(t text, logs integer, versions integer) RETURNS TABLE(part text, id bigint, at timestamptz)
LANGUAGE sql STABLE AS $$
    SELECT 'ci_fact'::text, f.id, f.recorded_at FROM public.ci_fact f WHERE f.tenant=t AND f.recorded_at < now()-logs*interval '1 day'
        AND EXISTS (SELECT 1 FROM public.ci_fact n WHERE n.tenant=f.tenant AND n.item=f.item AND n.attribute=f.attribute AND n.source=f.source AND n.value=f.value AND n.id>f.id)
    UNION ALL
    SELECT 'fact_reading', r.id, r.recorded_at FROM public.fact_reading r WHERE r.tenant=t AND r.recorded_at < now()-logs*interval '1 day'
        -- What points here and goes itself does not hold it.
        AND NOT EXISTS (SELECT 1 FROM public.ci_fact f WHERE f.reading=r.id AND (f.recorded_at >= now()-logs*interval '1 day' OR NOT EXISTS (
            SELECT 1 FROM public.ci_fact n WHERE n.tenant=f.tenant AND n.item=f.item AND n.attribute=f.attribute AND n.source=f.source AND n.value=f.value AND n.id>f.id)))
        AND EXISTS (SELECT 1 FROM public.fact_reading n WHERE n.tenant=t AND n.id>r.id)
    UNION ALL
    -- When something was seen first stays.
    SELECT 'discovery_finding', f.id, f.recorded_at FROM public.discovery_finding f WHERE f.tenant=t AND f.recorded_at < now()-logs*interval '1 day'
        AND EXISTS (SELECT 1 FROM public.discovery_finding n WHERE n.tenant=f.tenant AND n.provider=f.provider AND n.connection=f.connection AND n.ref=f.ref AND n.id>f.id)
        AND EXISTS (SELECT 1 FROM public.discovery_finding n WHERE n.tenant=f.tenant AND n.provider=f.provider AND n.connection=f.connection AND n.ref=f.ref AND n.id<f.id)
    UNION ALL
    -- The newest run stays, also the newest complete one, and for each record that is missing now the last run that still saw it.
    SELECT 'discovery_run', r.id, r.finished_at FROM public.discovery_run r WHERE r.tenant=t AND r.finished_at < now()-logs*interval '1 day'
        AND NOT EXISTS (SELECT 1 FROM public.discovery_schedule s WHERE s.run_id=r.id)
        AND NOT EXISTS (SELECT 1 FROM public.discovery_finding f WHERE f.run_id=r.id AND (f.recorded_at >= now()-logs*interval '1 day'
            OR NOT EXISTS (SELECT 1 FROM public.discovery_finding n WHERE n.tenant=f.tenant AND n.provider=f.provider AND n.connection=f.connection AND n.ref=f.ref AND n.id>f.id)
            OR NOT EXISTS (SELECT 1 FROM public.discovery_finding n WHERE n.tenant=f.tenant AND n.provider=f.provider AND n.connection=f.connection AND n.ref=f.ref AND n.id<f.id)))
        AND NOT EXISTS (SELECT 1 FROM public.autopilot_change c WHERE c.run_id=r.id)
        AND EXISTS (SELECT 1 FROM public.discovery_run n WHERE n.tenant=r.tenant AND n.provider=r.provider AND n.connection=r.connection AND n.id>r.id)
        AND (r.outcome<>'complete' OR r.trigger='agent' OR (
            EXISTS (SELECT 1 FROM public.discovery_run n WHERE n.tenant=r.tenant AND n.provider=r.provider AND n.connection=r.connection
                AND n.outcome='complete' AND n.trigger<>'agent' AND n.id>r.id)
            AND NOT EXISTS (SELECT 1 FROM jsonb_array_elements_text((SELECT l.missing FROM public.discovery_run l WHERE l.tenant=r.tenant AND l.provider=r.provider
                    AND l.connection=r.connection AND l.outcome='complete' AND l.trigger<>'agent' ORDER BY l.id DESC LIMIT 1)) AS m(ref)
                WHERE NOT r.missing ? m.ref AND NOT EXISTS (SELECT 1 FROM public.discovery_run n WHERE n.tenant=r.tenant AND n.provider=r.provider
                    AND n.connection=r.connection AND n.outcome='complete' AND n.trigger<>'agent' AND n.id>r.id AND NOT n.missing ? m.ref))))
    UNION ALL
    SELECT 'agent_call', c.id, c.recorded_at FROM public.agent_call c WHERE c.tenant=t AND c.recorded_at < now()-logs*interval '1 day'
        AND EXISTS (SELECT 1 FROM public.agent_call n WHERE n.tenant=c.tenant AND n.caller=c.caller AND (n.recorded_at,n.id)>(c.recorded_at,c.id))
    UNION ALL
    SELECT 'name_answer', a.id, a.recorded_at FROM public.name_answer a WHERE a.tenant=t AND a.recorded_at < now()-logs*interval '1 day'
        AND EXISTS (SELECT 1 FROM public.name_answer n WHERE n.tenant=a.tenant AND n.name=a.name AND n.id>a.id)
        AND (a.problem<>'' OR EXISTS (SELECT 1 FROM public.name_answer n WHERE n.tenant=a.tenant AND n.name=a.name AND n.problem='' AND n.id>a.id))
    UNION ALL
    SELECT 'app_answer', a.id, a.recorded_at FROM public.app_answer a WHERE a.tenant=t AND a.recorded_at < now()-logs*interval '1 day'
        AND EXISTS (SELECT 1 FROM public.app_answer n WHERE n.tenant=a.tenant AND n.name=a.name AND n.id>a.id)
        AND (a.problem<>'' OR EXISTS (SELECT 1 FROM public.app_answer n WHERE n.tenant=a.tenant AND n.name=a.name AND n.problem='' AND n.id>a.id))
    UNION ALL
    SELECT 'software_answer', a.id, a.recorded_at FROM public.software_answer a WHERE a.tenant=t AND a.recorded_at < now()-logs*interval '1 day'
        AND EXISTS (SELECT 1 FROM public.software_answer n WHERE n.tenant=a.tenant AND n.product=a.product AND n.id>a.id)
        AND (a.problem<>'' OR EXISTS (SELECT 1 FROM public.software_answer n WHERE n.tenant=a.tenant AND n.product=a.product AND n.problem='' AND n.id>a.id))
    UNION ALL
    SELECT 'container_reading', c.id, c.recorded_at FROM public.container_reading c WHERE c.tenant=t AND c.recorded_at < now()-logs*interval '1 day'
        AND EXISTS (SELECT 1 FROM public.container_reading n WHERE n.tenant=c.tenant AND n.source=c.source AND n.id>c.id)
        AND (c.problem<>'' OR EXISTS (SELECT 1 FROM public.container_reading n WHERE n.tenant=c.tenant AND n.source=c.source AND n.problem='' AND n.id>c.id))
    UNION ALL
    SELECT 'device_list', l.id, l.recorded_at FROM public.device_list l WHERE l.tenant=t AND l.recorded_at < now()-logs*interval '1 day'
        AND EXISTS (SELECT 1 FROM public.device_list n WHERE n.tenant=l.tenant AND n.id>l.id)
        AND (l.body IS NULL OR EXISTS (SELECT 1 FROM public.device_list n WHERE n.tenant=l.tenant AND n.body IS NOT NULL AND n.id>l.id))
    UNION ALL
    SELECT 'own_report', o.id, o.recorded_at FROM public.own_report o WHERE o.tenant=t AND o.recorded_at < now()-logs*interval '1 day'
        AND EXISTS (SELECT 1 FROM public.own_report n WHERE n.tenant=o.tenant AND n.item=o.item AND n.id>o.id)
    UNION ALL
    SELECT 'inventory_revision', v.revision::bigint, v.recorded_at FROM public.inventory_revision v WHERE v.tenant=t AND v.recorded_at < now()-versions*interval '1 day'
        AND EXISTS (SELECT 1 FROM public.inventory_revision n WHERE n.tenant=v.tenant AND n.kind=v.kind AND n.ref=v.ref AND n.revision>v.revision
            AND n.recorded_at < now()-versions*interval '1 day')
$$;

-- The application cannot delete. It can only ask for this step. What goes is decided by the saved choice, which has no value below
-- 30 days for logs and one year for versions. In small steps, so that nobody waits for it.
CREATE FUNCTION forget_history() RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
DECLARE
    c record; p record; n bigint; total bigint := 0; gone jsonb;
BEGIN
    FOR c IN SELECT DISTINCT ON (k.tenant) k.* FROM public.keep_choice k ORDER BY k.tenant, k.id DESC LOOP
        gone := '{}';
        FOR p IN SELECT x.name, x.key, coalesce(x.free,'') AS free FROM (VALUES ('ci_fact','id',NULL),
                -- After a small step something may still point here. Then it goes with the next one.
                ('fact_reading','id','AND NOT EXISTS (SELECT 1 FROM public.ci_fact f WHERE f.reading=d.id)'),('discovery_finding','id',NULL),
                ('discovery_run','id','AND NOT EXISTS (SELECT 1 FROM public.discovery_finding f WHERE f.run_id=d.id)'),('agent_call','id',NULL),('name_answer','id',NULL),
                ('app_answer','id',NULL),('software_answer','id',NULL),('container_reading','id',NULL),('device_list','id',NULL),('own_report','id',NULL),('inventory_revision','revision',NULL)) AS x(name,key,free) LOOP
            EXECUTE format('DELETE FROM public.%1$I d WHERE d.tenant=$1 AND d.%2$I IN (SELECT o.id FROM public.old_history($1,$2,$3) o WHERE o.part=%1$L LIMIT 20000) %3$s',p.name,p.key,p.free)
                USING c.tenant, c.logs, c.versions;
            GET DIAGNOSTICS n = ROW_COUNT;
            IF n > 0 THEN gone := gone || jsonb_build_object(p.name,n); total := total+n; END IF;
        END LOOP;
        IF gone <> '{}' THEN INSERT INTO public.keep_run(tenant,gone) VALUES (c.tenant,gone); END IF;
    END LOOP;
    RETURN total;
END
$$;
REVOKE ALL ON FUNCTION forget_history() FROM PUBLIC;

-- Calls of assistants went after 90 days until now. That stays, until somebody chooses.
CREATE OR REPLACE FUNCTION forget_agent_calls() RETURNS bigint LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
    WITH gone AS (
        DELETE FROM public.agent_call c WHERE c.recorded_at < now() - interval '90 days'
            AND NOT EXISTS (SELECT 1 FROM public.keep_choice k WHERE k.tenant=c.tenant)
            AND EXISTS (SELECT 1 FROM public.agent_call n WHERE n.tenant=c.tenant AND n.caller=c.caller AND (n.recorded_at,n.id)>(c.recorded_at,c.id))
        RETURNING 1)
    SELECT count(*) FROM gone
$$;
