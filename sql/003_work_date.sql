-- AI-generated code (Claude Opus 5.5). Prompt and response: Prompts/prompt1.txt
-- Records the local day work was done when the user logs it as "Done today",
-- so that time is subtracted from today's availability. NULL means the work
-- was done on an earlier day.
BEGIN;

ALTER TABLE public.work_records ADD COLUMN work_date date;

CREATE INDEX work_records_work_date ON public.work_records (work_date)
    WHERE work_date IS NOT NULL;

COMMIT;
