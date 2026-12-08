-- Fictional people only. Dates are relative to NOW() so the three
-- queries in queries.sql still mean something on demo day.
--
-- "This month" follows the database timezone (Africa/Harare in Docker).
-- A few rows are pinned to the month boundary on purpose:
--   * amount 80.00  is the first instant of this month (included in query b)
--   * amount 1000.00 is one second before this month (excluded from query b)
--   * amount 40.00  is last month only, so that customer is in neither (b) nor (c)

INSERT INTO customers (id, name, email) VALUES
    (1, 'Tendai Moyo', 'tendai.moyo@example.com'),
    (2, 'Rudo Ncube', 'rudo.ncube@example.com'),
    (3, 'Farai Dube', 'farai.dube@example.com'),
    (4, 'Chiedza Sibanda', 'chiedza.sibanda@example.com'),
    (5, 'Nyasha Phiri', 'nyasha.phiri@example.com');

INSERT INTO recipients (id, customer_id, name, account_reference) VALUES
    (1, 1, 'Tanaka Moyo', 'ECOCASH-0772000111'),
    (2, 1, 'Kuda Ndlovu', 'ECOCASH-0772000222'),
    (3, 2, 'Chipo Dube', 'BANK-100200300'),
    (4, 2, 'Tapiwa Ncube', 'ECOCASH-0772000444'),
    (5, 3, 'Sekuru John', 'ECOCASH-0772000555'),
    (6, 5, 'Mudiwa Phiri', 'ECOCASH-0772000666');

INSERT INTO transfers (
    id, customer_id, recipient_id, amount, fee, total, status, created_at
) VALUES
    (1,  1, 1, 100.00,  3.00, 103.00, 'PAID',      NOW() - INTERVAL '2 days'),
    (2,  1, 2,  50.00,  2.00,  52.00, 'PENDING',   NOW() - INTERVAL '3 hours'),
    (3,  1, 1, 200.00,  6.00, 206.00, 'PAID',      date_trunc('month', NOW()) - INTERVAL '1 day'),
    (4,  1, 2,  20.00,  2.00,  22.00, 'FAILED',    NOW() - INTERVAL '1 day'),
    (5,  1, 1,  75.00,  2.25,  77.25, 'CANCELLED', NOW() - INTERVAL '5 hours'),
    (6,  2, 3, 500.00, 15.00, 515.00, 'PAID',      NOW() - INTERVAL '3 days'),
    (7,  2, 4,  30.00,  2.00,  32.00, 'PENDING',   NOW() - INTERVAL '20 minutes'),
    (8,  2, 3, 1000.00, 30.00, 1030.00, 'PAID',    date_trunc('month', NOW()) - INTERVAL '1 second'),
    (9,  2, 4,  15.00,  2.00,  17.00, 'CANCELLED', NOW() - INTERVAL '2 hours'),
    (10, 2, 3,  80.00,  2.40,  82.40, 'FAILED',    date_trunc('month', NOW())),
    (11, 1, 1, 250.00,  7.50, 257.50, 'PENDING',   NOW() - INTERVAL '90 minutes'),
    (12, 2, 4,  66.67,  2.00,  68.67, 'PAID',      NOW() - INTERVAL '4 days'),
    (13, 5, 6,  40.00,  2.00,  42.00, 'PAID',      date_trunc('month', NOW()) - INTERVAL '2 days');

SELECT setval(pg_get_serial_sequence('customers', 'id'), (SELECT MAX(id) FROM customers));
SELECT setval(pg_get_serial_sequence('recipients', 'id'), (SELECT MAX(id) FROM recipients));
SELECT setval(pg_get_serial_sequence('transfers', 'id'), (SELECT MAX(id) FROM transfers));
