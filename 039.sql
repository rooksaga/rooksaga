-- development-additive
-- The words of a guest go after 12 months: the message, what was said to it, and the part kept as evidence.
-- That it was sent, about what, and which stages it had stays. Members and the team are not touched.
-- The application cannot do this by itself. It can only ask for this one step, and cannot choose what goes.
CREATE FUNCTION forget_guest_words() RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
DECLARE
    old uuid[];
BEGIN
    -- What counts is the role at the time of sending, or the first one known after it.
    SELECT coalesce(array_agg(f.id),'{}') INTO old FROM public.feedback f
        WHERE f.recorded_at < now() - interval '12 months'
        AND (f.text<>'' OR EXISTS (SELECT 1 FROM public.feedback_stage s WHERE s.feedback=f.id AND s.said<>'')
             OR EXISTS (SELECT 1 FROM public.feedback_statement e WHERE e.feedback=f.id AND e.words<>''))
        AND 'guest' = (SELECT r.role FROM public.account_role r WHERE r.tenant=f.tenant AND r.account=f.sender
                       ORDER BY (r.recorded_at<=f.recorded_at) DESC, CASE WHEN r.recorded_at<=f.recorded_at THEN r.id END DESC, r.id LIMIT 1);
    UPDATE public.feedback SET text='' WHERE id=ANY(old);
    UPDATE public.feedback_stage SET said='' WHERE feedback=ANY(old);
    UPDATE public.feedback_statement SET words='',item='' WHERE feedback=ANY(old);
    RETURN cardinality(old);
END
$$;
REVOKE ALL ON FUNCTION forget_guest_words() FROM PUBLIC;
