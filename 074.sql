-- development-additive
-- In which of the groups that open an application here somebody was at the latest sign-in. It only puts services first and gives no right.
CREATE TABLE signin_member (
    tenant text NOT NULL,
    account text NOT NULL,
    groups text[] NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant,account)
);
