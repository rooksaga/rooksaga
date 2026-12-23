-- development-additive
-- How long a call took. The list of calls is the only one that shrinks: it says who asked, never what was changed.
ALTER TABLE agent_call ADD COLUMN took_ms integer;
-- The application cannot delete. It can only ask for this one step, and cannot choose what goes.
-- The latest call of each caller stays, so that "last used" stays true.
CREATE FUNCTION forget_agent_calls() RETURNS bigint LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
    WITH gone AS (
        DELETE FROM public.agent_call c WHERE c.recorded_at < now() - interval '90 days'
            AND EXISTS (SELECT 1 FROM public.agent_call n WHERE n.tenant=c.tenant AND n.caller=c.caller AND (n.recorded_at,n.id)>(c.recorded_at,c.id))
        RETURNING 1)
    SELECT count(*) FROM gone
$$;
REVOKE ALL ON FUNCTION forget_agent_calls() FROM PUBLIC;
