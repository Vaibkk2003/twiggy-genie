-- 001: users, addresses, and the restaurant/dish catalogue.
-- Constraints mirror the domain rules so bad data cannot enter even if app code has a bug.

CREATE TABLE IF NOT EXISTS users (
    id              SERIAL PRIMARY KEY,
    email           VARCHAR(320) NOT NULL UNIQUE,          -- stored lower-case
    password_hash   VARCHAR(100) NOT NULL,                 -- bcrypt hash, never the password
    name            VARCHAR(100) NOT NULL,
    diet            VARCHAR(20)  NOT NULL
                    CHECK (diet IN ('veg', 'eggetarian', 'jain', 'nonveg')),
    allergens       TEXT[]       NOT NULL DEFAULT '{}',
    default_budget  INTEGER      CHECK (default_budget IS NULL OR default_budget > 0),
    is_eval         BOOLEAN      NOT NULL DEFAULT FALSE,   -- created by POST /api/eval/token
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS addresses (
    id          SERIAL PRIMARY KEY,
    user_id     INTEGER      NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    label       VARCHAR(50)  NOT NULL,
    line1       VARCHAR(300) NOT NULL,
    city        VARCHAR(50)  NOT NULL,
    lat         DOUBLE PRECISION NOT NULL CHECK (lat BETWEEN -90 AND 90),
    lng         DOUBLE PRECISION NOT NULL CHECK (lng BETWEEN -180 AND 180),
    is_default  BOOLEAN      NOT NULL DEFAULT FALSE
);
CREATE INDEX IF NOT EXISTS ix_addresses_user ON addresses(user_id);
-- At most one default address per user
CREATE UNIQUE INDEX IF NOT EXISTS ux_addresses_one_default ON addresses(user_id) WHERE is_default;

CREATE TABLE IF NOT EXISTS restaurants (
    id          VARCHAR(10)  PRIMARY KEY,                  -- 'R001' (dataset id, kept as-is)
    name        VARCHAR(200) NOT NULL,
    city        VARCHAR(50)  NOT NULL,
    cuisine     VARCHAR(50)  NOT NULL,
    description TEXT         NOT NULL,                     -- UNTRUSTED (contains injections)
    lat         DOUBLE PRECISION NOT NULL,
    lng         DOUBLE PRECISION NOT NULL,
    rating      REAL         NOT NULL,
    open_hours  VARCHAR(20)  NOT NULL,
    is_open     BOOLEAN      NOT NULL,
    price_band  INTEGER      NOT NULL CHECK (price_band BETWEEN 1 AND 4)
);
CREATE INDEX IF NOT EXISTS ix_restaurants_city ON restaurants(city);

CREATE TABLE IF NOT EXISTS dishes (
    id             VARCHAR(10)  PRIMARY KEY,               -- 'D0001'
    restaurant_id  VARCHAR(10)  NOT NULL REFERENCES restaurants(id),
    name           VARCHAR(200) NOT NULL,
    veg_type       VARCHAR(10)  NOT NULL CHECK (veg_type IN ('veg', 'egg', 'nonveg')),
    jain_friendly  BOOLEAN      NOT NULL,
    spice_level    INTEGER      NOT NULL CHECK (spice_level BETWEEN 0 AND 5),
    allergens      TEXT[]       NOT NULL DEFAULT '{}',
    price          INTEGER      NOT NULL CHECK (price > 0),
    prep_minutes   INTEGER      NOT NULL CHECK (prep_minutes > 0),
    rating         REAL         NOT NULL,
    -- A Jain dish must be vegetarian
    CHECK (NOT jain_friendly OR veg_type = 'veg')
);
CREATE INDEX IF NOT EXISTS ix_dishes_restaurant ON dishes(restaurant_id);
