-- Run with: docker compose exec db psql -U wiremit -d wiremit -f /queries.sql
-- "This month" and "older than 1 hour" use Africa/Harare.
-- Monthly totals include every status. Cancelled and failed rows are still
-- transfers that were created this month. See the README for that assumption.

SET TIME ZONE 'Africa/Harare';

-- query: pending_older_than_one_hour
-- (a) PENDING transfers older than 1 hour, with both names.
SELECT
    t.id,
    c.name AS customer_name,
    r.name AS recipient_name,
    t.amount,
    t.fee,
    t.created_at
FROM transfers AS t
JOIN customers AS c ON c.id = t.customer_id
JOIN recipients AS r ON r.id = t.recipient_id
WHERE t.status = 'PENDING'
  AND t.created_at < NOW() - INTERVAL '1 hour'
ORDER BY t.created_at, t.id;

-- query: totals_this_month
-- (b) Total amount and total fees per customer for this month, highest amount first.
-- Customers with no transfer this month are left out (INNER JOIN).
SELECT
    c.id AS customer_id,
    c.name AS customer_name,
    SUM(t.amount) AS total_amount,
    SUM(t.fee) AS total_fees
FROM customers AS c
JOIN transfers AS t ON t.customer_id = c.id
WHERE t.created_at >= date_trunc('month', NOW())
  AND t.created_at < date_trunc('month', NOW()) + INTERVAL '1 month'
GROUP BY c.id, c.name
ORDER BY total_amount DESC, total_fees DESC, c.id;

-- query: customers_who_never_sent
-- (c) Customers who have never sent a transfer.
-- Farai has a saved recipient and still belongs here: "never sent" looks at
-- transfers, not at recipients. Nyasha sent last month, so she is not here.
SELECT
    c.id,
    c.name,
    c.email
FROM customers AS c
WHERE NOT EXISTS (
    SELECT 1
    FROM transfers AS t
    WHERE t.customer_id = c.id
)
ORDER BY c.id;
