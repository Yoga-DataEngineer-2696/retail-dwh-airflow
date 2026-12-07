# Resume Entry (fill the [brackets] with your real numbers after you finish)

**Retail Sales Data Warehouse with Airflow-Orchestrated ETL (Star Schema + Power BI)**

- Built an automated daily ETL pipeline orchestrated with Apache Airflow (DAGs, task dependencies, retries, scheduling) that ingests retail sales files and public REST API data, transforms them with Python/Pandas, and loads them into a PostgreSQL data warehouse.
- Modeled the warehouse as a star schema (fact_sales + date, product, customer, region dimensions) and added data validation checks for nulls, duplicates and referential integrity, processing [X] rows across [N] daily runs.
- Added logging, audit tables and error handling so API failures are retried and recovered without manual intervention.
- Built a Power BI dashboard on the warehouse showing sales trends, top products and regional performance.

**Technologies:** Python, Pandas, SQL, PostgreSQL, Apache Airflow, Power BI, Dimensional Modeling, Git

Notes:
- Only put numbers you actually measured ([X] rows, [N] runs).
- Keep it at 3-4 bullets on the resume; the details go in the GitHub README.
