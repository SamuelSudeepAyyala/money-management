-- Run this only on Supabase, after the backend that has /api/bank/catch-up is deployed.
-- The second run covers a first one that failed. It does nothing if the first one worked.
-- The long timeout gives the free Render service time to wake.
CREATE EXTENSION IF NOT EXISTS pg_cron;
CREATE EXTENSION IF NOT EXISTS pg_net;
SELECT cron.schedule(
  'bank-catch-up',
  '0,30 11 * * *',
  $$SELECT net.http_post(url := 'https://moneyflow-api-8ati.onrender.com/api/bank/catch-up', timeout_milliseconds := 150000)$$
);
