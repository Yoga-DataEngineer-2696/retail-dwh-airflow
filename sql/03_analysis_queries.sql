-- 03_analysis_queries.sql  (MySQL 8.0+)
-- Eight business questions answered from the star schema. Run the whole file in MySQL Workbench /
-- MySQL Shell (SQL mode), or one query at a time:  USE retail_dwh;
-- Every query reads fact_sales and joins to the dimensions on the surrogate keys.

USE retail_dwh;

-- Q1. Monthly sales trend: sales, profit and number of orders per month.
SELECT d.`year`, d.`month`, d.month_name,
       ROUND(SUM(f.sales_amount), 2) AS sales,
       ROUND(SUM(f.profit), 2)       AS profit,
       COUNT(DISTINCT f.order_id)    AS orders
FROM fact_sales f
JOIN dim_date d ON d.date_key = f.date_key
GROUP BY d.`year`, d.`month`, d.month_name
ORDER BY d.`year`, d.`month`;

-- Q2. Yearly sales with year-over-year growth (LAG looks at the previous year's row).
WITH yearly AS (
    SELECT d.`year` AS yr, SUM(f.sales_amount) AS sales, SUM(f.profit) AS profit
    FROM fact_sales f
    JOIN dim_date d ON d.date_key = f.date_key
    GROUP BY d.`year`
)
SELECT yr AS `year`,
       ROUND(sales, 2)  AS sales,
       ROUND(profit, 2) AS profit,
       ROUND(100 * (sales - LAG(sales) OVER (ORDER BY yr)) / LAG(sales) OVER (ORDER BY yr), 1) AS sales_growth_pct
FROM yearly
ORDER BY yr;

-- Q3. Top 10 products by sales.
SELECT p.product_name, p.category, p.sub_category,
       ROUND(SUM(f.sales_amount), 2) AS sales,
       ROUND(SUM(f.profit), 2)       AS profit,
       SUM(f.quantity)               AS units
FROM fact_sales f
JOIN dim_product p ON p.product_key = f.product_key
GROUP BY p.product_key, p.product_name, p.category, p.sub_category
ORDER BY SUM(f.sales_amount) DESC
LIMIT 10;

-- Q4. The 10 products that lose the most money.
SELECT p.product_name, p.category, p.sub_category,
       ROUND(SUM(f.sales_amount), 2) AS sales,
       ROUND(SUM(f.profit), 2)       AS profit
FROM fact_sales f
JOIN dim_product p ON p.product_key = f.product_key
GROUP BY p.product_key, p.product_name, p.category, p.sub_category
HAVING SUM(f.profit) < 0
ORDER BY SUM(f.profit) ASC
LIMIT 10;

-- Q5. Regional performance: sales, profit, margin, orders and customers per region.
SELECT r.region,
       ROUND(SUM(f.sales_amount), 2)                        AS sales,
       ROUND(SUM(f.profit), 2)                              AS profit,
       ROUND(100 * SUM(f.profit) / SUM(f.sales_amount), 1)  AS margin_pct,
       COUNT(DISTINCT f.order_id)                           AS orders,
       COUNT(DISTINCT f.customer_key)                       AS customers
FROM fact_sales f
JOIN dim_region r ON r.region_key = f.region_key
GROUP BY r.region
ORDER BY SUM(f.sales_amount) DESC;

-- Q6. Category and sub-category split, with each one's share of total sales.
SELECT p.category, p.sub_category,
       ROUND(SUM(f.sales_amount), 2)                                         AS sales,
       ROUND(100 * SUM(f.sales_amount) / SUM(SUM(f.sales_amount)) OVER (), 1) AS pct_of_total_sales,
       ROUND(SUM(f.profit), 2)                                               AS profit,
       ROUND(100 * SUM(f.profit) / SUM(f.sales_amount), 1)                   AS margin_pct
FROM fact_sales f
JOIN dim_product p ON p.product_key = f.product_key
GROUP BY p.category, p.sub_category
ORDER BY p.category, SUM(f.sales_amount) DESC;

-- Q7. Holiday vs non-holiday sales. Totals would be unfair (there are far more normal days), so this
-- compares the AVERAGE per day. Only days that have at least one sale are counted.
WITH daily AS (
    SELECT d.date_key, d.is_holiday,
           SUM(f.sales_amount)        AS sales,
           COUNT(DISTINCT f.order_id) AS orders
    FROM fact_sales f
    JOIN dim_date d ON d.date_key = f.date_key
    GROUP BY d.date_key, d.is_holiday
)
SELECT CASE WHEN is_holiday = 1 THEN 'Holiday' ELSE 'Non-holiday' END AS day_type,
       COUNT(*)                   AS days_with_sales,
       ROUND(SUM(sales), 2)       AS total_sales,
       ROUND(AVG(sales), 2)       AS avg_sales_per_day,
       ROUND(AVG(orders), 1)      AS avg_orders_per_day
FROM daily
GROUP BY is_holiday
ORDER BY is_holiday DESC;

-- Q8. Does discounting pay off? Profit margin by discount band.
SELECT band,
       COUNT(*)                                            AS order_lines,
       ROUND(SUM(sales_amount), 2)                         AS sales,
       ROUND(SUM(profit), 2)                               AS profit,
       ROUND(100 * SUM(profit) / SUM(sales_amount), 1)     AS margin_pct
FROM (
    SELECT sales_amount, profit,
           CASE WHEN discount = 0   THEN 1
                WHEN discount <= 0.2 THEN 2
                WHEN discount <= 0.4 THEN 3
                WHEN discount <= 0.6 THEN 4
                ELSE 5 END AS band_sort,
           CASE WHEN discount = 0   THEN 'no discount'
                WHEN discount <= 0.2 THEN 'up to 20%'
                WHEN discount <= 0.4 THEN '21-40%'
                WHEN discount <= 0.6 THEN '41-60%'
                ELSE 'over 60%' END AS band
    FROM fact_sales
) banded
GROUP BY band_sort, band
ORDER BY band_sort;
