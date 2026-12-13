# Power BI dashboard guide (Phase 12)

Power BI Desktop (Windows) reads the same MySQL database the pipeline fills: `retail_dwh` on `localhost`.

## Numbers to check your work against (no filters)
| Measure | Value |
|---|---|
| Total Sales | 2,296,919.49 |
| Total Profit | 286,409.08 |
| Total Orders | 5,009 |
| Profit Margin % | 12.5% |
| Sales by year | 2014 483,966.13 / 2015 470,532.51 / 2016 609,205.60 / 2017 733,215.26 |
| Sales YoY % | 2015 -2.8% / 2016 +29.5% / 2017 +20.4% |
| Avg sales per sales day | Holiday 2,457.80 / Non-holiday 1,839.86 |

## 1. Install the MySQL connector (once)
Power BI's MySQL connector needs Oracle's **MySQL Connector/NET** (a .NET driver). Power BI's own message says
"64-bit", but the download page only offers **"Windows (x86, 32-bit), MSI Installer"**. That is the right file:
Connector/NET is a fully managed .NET library, so the "32-bit" label does not matter, and people report in the
Microsoft community forum that it works with 64-bit Power BI Desktop.
1. Uninstall any newer Connector/NET and MySQL ODBC 9.x (Windows Settings -> Apps).
2. On the Connector/NET download page (dev.mysql.com) open the **Archives** tab, choose version **8.0.28**
   (operating system Microsoft Windows) and download the MSI. If 8.0.28 gives trouble, 8.0.32 is the second
   version people report as working. Avoid 8.0.29 and 8.0.33 (reported problems).
3. Run the installer (Typical setup), then restart Power BI Desktop.
Do not install the ODBC driver instead: this connector does not use it.

## 2. Connect and load
1. Make sure the MySQL service is running on Windows.
2. Power BI Desktop -> Home -> **Get data** -> **MySQL database** -> Connect.
3. Server: `localhost` (or `localhost:3306`). Database: `retail_dwh`. Mode: **Import**.
4. Credentials -> the **Database** tab (not Windows): the same MySQL user and password the pipeline uses (see `.env`). If asked about an
   unencrypted connection, accept (it is your own machine).
5. In the Navigator tick exactly these 5 tables: `dim_customer`, `dim_date`, `dim_product`, `dim_region`,
   `fact_sales`. Do NOT load `stg_sales_clean` or `audit_pipeline_runs`. Click **Load**.

## 3. Check the model (Model view, left icon)
First rename the tables: Power BI names them `retail_dwh dim_date` etc. Right-click each table in the Data pane ->
Rename and remove the `retail_dwh ` prefix, so the names are `dim_customer`, `dim_date`, `dim_product`,
`dim_region`, `fact_sales` (the DAX below uses those names).
You should see a star: `fact_sales` in the middle, 4 dimensions around it. Four relationships, each
**many (fact_sales) to one (dimension)**, single direction:

| fact_sales | dimension |
|---|---|
| date_key | dim_date[date_key] |
| product_key | dim_product[product_key] |
| customer_key | dim_customer[customer_key] |
| region_key | dim_region[region_key] |

If one is missing, drag the column from `fact_sales` onto the dimension's column. If extra or wrong lines
appear, delete them.
Then, in **Table view**:
- `dim_date`: select the table -> Table tools -> **Mark as date table** -> date column `full_date`.
- `dim_date[month_name]`: Column tools -> **Sort by column** -> `month`.
- Hide the key columns (right-click -> Hide in report view) in the fact table: `product_key`, `customer_key`,
  `region_key`, `date_key`, `sales_key`, `row_id`.

## 4. Two calculated columns in dim_date (Table view -> New column)
```DAX
year_month = FORMAT(dim_date[full_date], "yyyy-MM")
day_type = IF(dim_date[is_holiday], "Holiday", "Non-holiday")
```

Note: Power BI shows the MySQL `is_holiday` column as True/False, so `day_type` tests it directly (no `= 1`).

## 5. Measures (select fact_sales -> New measure; one at a time)
```DAX
Total Sales = SUM(fact_sales[sales_amount])
Total Profit = SUM(fact_sales[profit])
Total Orders = DISTINCTCOUNT(fact_sales[order_id])
Profit Margin % = DIVIDE([Total Profit], [Total Sales])
Sales PY = CALCULATE([Total Sales], SAMEPERIODLASTYEAR(dim_date[full_date]))
Sales YoY % = DIVIDE([Total Sales] - [Sales PY], [Sales PY])
Sales Days = DISTINCTCOUNT(fact_sales[date_key])
Avg Sales per Sales Day = DIVIDE([Total Sales], [Sales Days])
```
Formatting (Measure tools): Total Sales, Total Profit -> Currency `$` 0 decimals; Profit Margin % and
Sales YoY % -> Percentage 1 decimal; Total Orders -> whole number.
`Sales YoY %` is blank for 2014 (no 2013 data): that is correct.

## 6. Report layout (one page, 16:9)
```
[ Title: Retail Sales 2014-2017 ]                        [ Year slicer ] [ Category slicer ]
[ Total Sales ] [ Total Profit ] [ Total Orders ] [ Profit Margin % ]        <- 4 card visuals
[ Line: Total Sales + Total Profit by year_month ]  [ Bar: Sales + Profit by region ]
[ Bar: Top 10 products by Total Sales ] [ Bar: Total Sales by sub_category ] [ Bar: Avg Sales per Sales Day by day_type ]
```
| Visual | Fields |
|---|---|
| Cards (4) | Total Sales, Total Profit, Total Orders, Profit Margin % |
| Slicers | `dim_date[year]` (dropdown or tiles), `dim_product[category]` |
| Sales trend (Line chart) | X axis `dim_date[year_month]`; Y axis Total Sales, Total Profit |
| Regional performance (Clustered bar) | Y axis `dim_region[region]`; X axis Total Sales, Total Profit |
| Top 10 products (Bar) | Y axis `dim_product[product_name]`; X axis Total Sales. Filters pane -> product_name -> Filter type **Top N** -> Top 10 **By value** Total Sales -> Apply filter |
| Category split (Bar) | Y axis `dim_product[category]` then `sub_category` (drill down); X axis Total Sales; Legend optional |
| Holiday vs non-holiday (Bar) | Y axis `dim_date[day_type]`; X axis Avg Sales per Sales Day |
Optional: a Table with `dim_date[year]`, Total Sales, Sales YoY % to show the growth numbers.
Tip: Data labels on, titles short, one colour for Sales and one for Profit.

## 7. Checks
- With no slicer selected the cards match the table at the top.
- Pick year 2016: Total Sales 609,205.60, Total Orders 1,315.
- Top 10 products: first bar is "Canon imageCLASS 2200 Advanced Copier" (61,599.82).
- Holiday bar 2,457.80, Non-holiday bar 1,839.86.

## 8. If something goes wrong
| Problem | Fix |
|---|---|
| "This connector requires one or more additional components" | Install Connector/NET **8.0.28** (the x86 32-bit MSI is the right one); uninstall any 9.x Connector/NET and ODBC 9.x first; restart Power BI |
| Cannot connect / timeout | Check the MySQL service is running (Windows Services -> MySQL), server `localhost`, port 3306 |
| Access denied | User `retail_etl`, password from `.env`; same login as the pipeline |
| Authentication plugin error | Last resort, in MySQL Shell as admin: `ALTER USER 'retail_etl'@'%' IDENTIFIED WITH mysql_native_password BY '<password>';` (not available on newest MySQL versions) |
| Sales YoY % is blank everywhere | `dim_date` not marked as date table, or the date relationship is missing |
| Months in the wrong order | Set `month_name` to sort by `month` (step 3); `year_month` sorts correctly as text |
| New data was loaded | Home -> **Refresh** |

## 9. Save
- Screenshot of the finished page -> `docs/powerbi_dashboard.png`
- Optional: save the report as `powerbi/retail_dashboard.pbix` (about 1-2 MB, contains the data).
