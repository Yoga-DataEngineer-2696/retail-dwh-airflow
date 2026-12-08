-- 02_create_tables.sql  (MySQL 8.0.16+; safe to re-run: IF NOT EXISTS everywhere)
-- Run with:  python -m etl.run_sql sql/02_create_tables.sql

-- ---------- Dimensions ----------
CREATE TABLE IF NOT EXISTS dim_date (
    date_key     INT          NOT NULL,              -- YYYYMMDD
    full_date    DATE         NOT NULL,
    `day`        TINYINT      NOT NULL,
    `month`      TINYINT      NOT NULL,
    month_name   VARCHAR(10)  NOT NULL,
    `quarter`    TINYINT      NOT NULL,
    `year`       SMALLINT     NOT NULL,
    `weekday`    VARCHAR(10)  NOT NULL,
    is_holiday   TINYINT(1)   NOT NULL DEFAULT 0,
    holiday_name VARCHAR(100) NULL,
    PRIMARY KEY (date_key),
    UNIQUE KEY uq_dim_date_full_date (full_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS dim_product (
    product_key  INT          NOT NULL AUTO_INCREMENT,
    product_id   VARCHAR(20)  NOT NULL,
    product_name VARCHAR(255) NOT NULL,
    category     VARCHAR(50)  NOT NULL,
    sub_category VARCHAR(50)  NOT NULL,
    PRIMARY KEY (product_key),
    UNIQUE KEY uq_dim_product_bk (product_id, product_name)   -- business key = the pair
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS dim_customer (
    customer_key  INT          NOT NULL AUTO_INCREMENT,
    customer_id   VARCHAR(20)  NOT NULL,
    customer_name VARCHAR(100) NOT NULL,
    segment       VARCHAR(30)  NOT NULL,
    PRIMARY KEY (customer_key),
    UNIQUE KEY uq_dim_customer_bk (customer_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS dim_region (
    region_key INT          NOT NULL AUTO_INCREMENT,
    country    VARCHAR(50)  NOT NULL,
    state      VARCHAR(50)  NOT NULL,
    city       VARCHAR(100) NOT NULL,
    region     VARCHAR(20)  NOT NULL,
    PRIMARY KEY (region_key),
    UNIQUE KEY uq_dim_region_bk (country, state, city)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ---------- Fact (one row per order line) ----------
CREATE TABLE IF NOT EXISTS fact_sales (
    sales_key    BIGINT        NOT NULL AUTO_INCREMENT,
    row_id       INT           NOT NULL,              -- CSV Row ID = natural key of the line
    date_key     INT           NOT NULL,
    product_key  INT           NOT NULL,
    customer_key INT           NOT NULL,
    region_key   INT           NOT NULL,
    order_id     VARCHAR(20)   NOT NULL,
    quantity     INT           NOT NULL,
    unit_price   DECIMAL(12,4) NOT NULL,              -- derived: Sales / (Quantity * (1 - Discount))
    discount     DECIMAL(4,2)  NOT NULL,
    sales_amount DECIMAL(12,4) NOT NULL,
    profit       DECIMAL(12,4) NOT NULL,              -- can be negative
    PRIMARY KEY (sales_key),
    UNIQUE KEY uq_fact_sales_row_id (row_id),
    KEY idx_fact_sales_date (date_key),
    KEY idx_fact_sales_product (product_key),
    KEY idx_fact_sales_customer (customer_key),
    KEY idx_fact_sales_region (region_key),
    KEY idx_fact_sales_order (order_id),
    CONSTRAINT fk_fact_date     FOREIGN KEY (date_key)     REFERENCES dim_date (date_key),
    CONSTRAINT fk_fact_product  FOREIGN KEY (product_key)  REFERENCES dim_product (product_key),
    CONSTRAINT fk_fact_customer FOREIGN KEY (customer_key) REFERENCES dim_customer (customer_key),
    CONSTRAINT fk_fact_region   FOREIGN KEY (region_key)   REFERENCES dim_region (region_key),
    CONSTRAINT chk_fact_quantity CHECK (quantity > 0),
    CONSTRAINT chk_fact_sales    CHECK (sales_amount >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ---------- Staging: clean copy of each day's load ----------
CREATE TABLE IF NOT EXISTS stg_sales_clean (
    load_date     DATE          NOT NULL,             -- the DAG run date
    row_id        INT           NOT NULL,
    order_id      VARCHAR(20)   NOT NULL,
    order_date    DATE          NOT NULL,
    customer_id   VARCHAR(20)   NOT NULL,
    customer_name VARCHAR(100)  NOT NULL,
    segment       VARCHAR(30)   NOT NULL,
    country       VARCHAR(50)   NOT NULL,
    state         VARCHAR(50)   NOT NULL,
    city          VARCHAR(100)  NOT NULL,
    region        VARCHAR(20)   NOT NULL,
    product_id    VARCHAR(20)   NOT NULL,
    product_name  VARCHAR(255)  NOT NULL,
    category      VARCHAR(50)   NOT NULL,
    sub_category  VARCHAR(50)   NOT NULL,
    quantity      INT           NOT NULL,
    discount      DECIMAL(4,2)  NOT NULL,
    sales         DECIMAL(12,4) NOT NULL,
    profit        DECIMAL(12,4) NOT NULL,
    PRIMARY KEY (load_date, row_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ---------- Audit: one row per pipeline step ----------
CREATE TABLE IF NOT EXISTS audit_pipeline_runs (
    run_id     BIGINT       NOT NULL AUTO_INCREMENT,
    run_date   DATE         NOT NULL,
    step       VARCHAR(50)  NOT NULL,
    rows_in    INT          NULL,
    rows_out   INT          NULL,
    status     VARCHAR(20)  NOT NULL,                 -- SUCCESS / FAILED / SKIPPED
    message    TEXT         NULL,
    created_at TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (run_id),
    KEY idx_audit_run_date_step (run_date, step)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
