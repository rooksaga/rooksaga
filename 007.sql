-- development-additive
CREATE TABLE graph_revision (
    tenant text NOT NULL,
    id uuid NOT NULL,
    revision integer NOT NULL CHECK (revision > 0),
    body jsonb NOT NULL,
    actor text NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant,id,revision)
);
CREATE INDEX graph_activity ON graph_revision(tenant,recorded_at DESC);

-- The original assignment remains the source of the service and offering name.
-- Materialize exactly one inventory item per offering, even after reassignment.
INSERT INTO inventory_revision(tenant,kind,ref,body,actor)
SELECT tenant,'item',replace(id::text,'-',''),
       jsonb_build_object('name',offering,'category','service-offering','service',service,
                          'place','','fields','{}'::jsonb,'reason','Service offering'),
       actor
FROM (SELECT DISTINCT ON (tenant,id) * FROM knowledge_scope
      WHERE offering<>'' ORDER BY tenant,id,revision DESC) latest;

ALTER TABLE knowledge_revision
  ADD COLUMN delegation uuid,
  ADD COLUMN delegation_revision integer,
  ADD CONSTRAINT article_delegation FOREIGN KEY(tenant,delegation,delegation_revision)
    REFERENCES graph_revision(tenant,id,revision);
