-- The backend also applies this at startup (backend/app/migrations.py), so running it by hand is optional.
ALTER TABLE public.recurring_bills
  ADD COLUMN IF NOT EXISTS schedule_anchor TEXT;
