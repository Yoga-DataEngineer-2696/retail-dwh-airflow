-- 01_create_database.sql
-- Run ONCE as a MySQL admin (root) in Workbench or mysql.exe on Windows.
-- One database holds everything: dim_*, fact_sales, stg_* (staging), audit_* (monitoring).
CREATE DATABASE IF NOT EXISTS retail_dwh CHARACTER SET utf8mb4;

-- The project user is NOT created here, so no password is stored in git.
-- Create it by hand (pick your own password, put the same one in .env):
--   CREATE USER IF NOT EXISTS 'retail_etl'@'%' IDENTIFIED BY 'YOUR_PASSWORD';
--   GRANT ALL PRIVILEGES ON retail_dwh.* TO 'retail_etl'@'%';
--   FLUSH PRIVILEGES;
