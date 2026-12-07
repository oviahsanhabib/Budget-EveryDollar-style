-- Reference schema for the `budget` database (MariaDB / MySQL).
-- The add-on creates these automatically on first start; this file is for your own reference.

CREATE TABLE IF NOT EXISTS categories (
  id         INT AUTO_INCREMENT PRIMARY KEY,
  name       VARCHAR(80) NOT NULL,
  grp        VARCHAR(80) NOT NULL,
  kind       ENUM('income','expense') NOT NULL DEFAULT 'expense',
  sort_order INT NOT NULL DEFAULT 0,
  UNIQUE KEY uq_cat (grp, name)
);

CREATE TABLE IF NOT EXISTS budget_items (
  id          INT AUTO_INCREMENT PRIMARY KEY,
  month_key   CHAR(7) NOT NULL,              -- 'YYYY-MM'
  category_id INT NOT NULL,
  planned     DECIMAL(12,2) NOT NULL DEFAULT 0,
  UNIQUE KEY uq_bi (month_key, category_id),
  FOREIGN KEY (category_id) REFERENCES categories(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS recurring (
  id           INT AUTO_INCREMENT PRIMARY KEY,
  name         VARCHAR(120) NOT NULL,
  category_id  INT NOT NULL,
  amount       DECIMAL(12,2) NOT NULL,
  day_of_month TINYINT NOT NULL DEFAULT 1,
  FOREIGN KEY (category_id) REFERENCES categories(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS transactions (
  id           INT AUTO_INCREMENT PRIMARY KEY,
  tx_date      DATE NOT NULL,
  amount       DECIMAL(12,2) NOT NULL,
  merchant     VARCHAR(120) NOT NULL DEFAULT '',
  note         VARCHAR(255) NOT NULL DEFAULT '',
  category_id  INT NOT NULL,
  recurring_id INT NULL,
  created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  KEY ix_tx_date (tx_date),
  FOREIGN KEY (category_id) REFERENCES categories(id)
);
