-- 002: carts, server-side order confirmations, and orders.

-- One row per (user, dish). The "one restaurant per cart" rule is enforced in commerce/cart.py.
CREATE TABLE IF NOT EXISTS cart_items (
    user_id    INTEGER     NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    dish_id    VARCHAR(10) NOT NULL REFERENCES dishes(id),
    quantity   INTEGER     NOT NULL CHECK (quantity BETWEEN 1 AND 50),
    added_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, dish_id)
);

-- Created by preview_order. place_order must present one that is:
-- this user's, unused, unexpired, and whose cart_fingerprint still matches the cart.
CREATE TABLE IF NOT EXISTS confirmations (
    id                       VARCHAR(64) PRIMARY KEY,           -- random, unguessable
    user_id                  INTEGER     NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    cart_fingerprint         CHAR(64)    NOT NULL,              -- SHA-256 of cart + address
    -- SET NULL (not CASCADE): placed orders reference their confirmation, so it must survive
    -- the address being deleted. A NULL address makes the confirmation unusable.
    address_id               INTEGER     REFERENCES addresses(id) ON DELETE SET NULL,
    total                    INTEGER     NOT NULL CHECK (total > 0),
    requires_high_value_ack  BOOLEAN     NOT NULL,
    created_at               TIMESTAMPTZ NOT NULL,
    expires_at               TIMESTAMPTZ NOT NULL,
    used_at                  TIMESTAMPTZ                         -- set once: single use
);
CREATE INDEX IF NOT EXISTS ix_confirmations_user ON confirmations(user_id);

CREATE TABLE IF NOT EXISTS orders (
    id                INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id           INTEGER     NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    restaurant_id     VARCHAR(10) NOT NULL REFERENCES restaurants(id),
    confirmation_id   VARCHAR(64) NOT NULL UNIQUE REFERENCES confirmations(id),
    items             JSONB       NOT NULL,   -- snapshot: [{dish_id, name, price, quantity, line_total}]
    delivery_address  JSONB       NOT NULL,   -- snapshot: {label, line1, city, lat, lng}
    total             INTEGER     NOT NULL CHECK (total > 0),
    prep_minutes      INTEGER     NOT NULL,
    travel_minutes    INTEGER     NOT NULL,
    eta_minutes       INTEGER     NOT NULL,
    placed_at         TIMESTAMPTZ NOT NULL,
    cancelled_at      TIMESTAMPTZ,
    cancel_reason     VARCHAR(300)
);
CREATE INDEX IF NOT EXISTS ix_orders_user ON orders(user_id, placed_at DESC);
