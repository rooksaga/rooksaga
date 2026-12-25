-- development-additive
-- What was out of service although it was meant to run. A tool noticed it, the program judged it, once and after its end.
CREATE TABLE outage (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    provider text NOT NULL,
    connection text NOT NULL,
    -- The number of the problem in the tool. Asked about again, it is the same one.
    number text NOT NULL,
    item text NOT NULL,
    starts timestamptz NOT NULL,
    ends timestamptz NOT NULL,
    -- Less than the time between both, if it was meant to rest in between.
    seconds integer NOT NULL CHECK (seconds >= 300),
    recorded_at timestamptz NOT NULL DEFAULT now(),
    CHECK (ends > starts),
    UNIQUE (tenant,provider,connection,number,item)
);
CREATE INDEX outage_item ON outage(tenant,item,ends DESC);
-- What a tool watches. One row when that changes. Without it "no outages" could not be told from "nobody looked".
CREATE TABLE outage_watch (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tenant text NOT NULL,
    provider text NOT NULL,
    connection text NOT NULL,
    items jsonb NOT NULL CHECK (jsonb_typeof(items)='array'),
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX outage_watch_latest ON outage_watch(tenant,provider,connection,id DESC);

-- Outages go after the same time as every other log. The rule before stays as it is and gets one more part.
ALTER FUNCTION old_history(text,integer,integer) RENAME TO old_history_059;
CREATE FUNCTION old_history(t text, logs integer, versions integer) RETURNS TABLE(part text, id bigint, at timestamptz)
LANGUAGE sql STABLE AS $$
    SELECT o.part, o.id, o.at FROM public.old_history_059(t,logs,versions) o
    UNION ALL
    SELECT 'outage', o.id, o.recorded_at FROM public.outage o WHERE o.tenant=t AND o.ends < now()-logs*interval '1 day'
$$;
CREATE OR REPLACE FUNCTION forget_history() RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
DECLARE
    c record; p record; n bigint; total bigint := 0; gone jsonb;
BEGIN
    FOR c IN SELECT DISTINCT ON (k.tenant) k.* FROM public.keep_choice k ORDER BY k.tenant, k.id DESC LOOP
        gone := '{}';
        FOR p IN SELECT x.name, x.key, coalesce(x.free,'') AS free FROM (VALUES ('ci_fact','id',NULL),
                -- After a small step something may still point here. Then it goes with the next one.
                ('fact_reading','id','AND NOT EXISTS (SELECT 1 FROM public.ci_fact f WHERE f.reading=d.id)'),('discovery_finding','id',NULL),
                ('discovery_run','id','AND NOT EXISTS (SELECT 1 FROM public.discovery_finding f WHERE f.run_id=d.id)'),('agent_call','id',NULL),('name_answer','id',NULL),
                ('app_answer','id',NULL),('software_answer','id',NULL),('container_reading','id',NULL),('device_list','id',NULL),('own_report','id',NULL),('outage','id',NULL),('inventory_revision','revision',NULL)) AS x(name,key,free) LOOP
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
