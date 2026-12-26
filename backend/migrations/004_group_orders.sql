-- 004: group orders. Friends (no account) fill a separate list through an expiring share link; the host
-- then moves it into their own cart. Friends never touch the host's cart, address or confirmations.
CREATE TABLE IF NOT EXISTS group_orders (
    id             INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    token          VARCHAR(64) NOT NULL UNIQUE,              -- random; knowing it = having the link
    host_user_id   INTEGER     NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    restaurant_id  VARCHAR(10) NOT NULL REFERENCES restaurants(id),
    status         VARCHAR(10) NOT NULL CHECK (status IN ('open', 'closed', 'cancelled')),
    created_at     TIMESTAMPTZ NOT NULL,
    expires_at     TIMESTAMPTZ NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_group_open_per_host ON group_orders(host_user_id) WHERE status = 'open';

CREATE TABLE IF NOT EXISTS group_members (
    id           INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    group_id     INTEGER     NOT NULL REFERENCES group_orders(id) ON DELETE CASCADE,
    name         VARCHAR(40) NOT NULL,
    diet         VARCHAR(20) NOT NULL,
    allergens    TEXT[]      NOT NULL DEFAULT '{}',
    secret_hash  CHAR(64)    NOT NULL UNIQUE                 -- SHA-256 of the member's token
);
CREATE INDEX IF NOT EXISTS ix_group_members_group ON group_members(group_id);

CREATE TABLE IF NOT EXISTS group_items (
    member_id  INTEGER     NOT NULL REFERENCES group_members(id) ON DELETE CASCADE,
    dish_id    VARCHAR(10) NOT NULL REFERENCES dishes(id),
    quantity   INTEGER     NOT NULL CHECK (quantity BETWEEN 1 AND 10),
    PRIMARY KEY (member_id, dish_id)
);
