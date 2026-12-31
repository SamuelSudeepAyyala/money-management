import type { FormEvent } from "react";

/**
 * Saves a form, then clears it. The form is read from the event before the first
 * await because React sets event.currentTarget to null once the handler yields.
 */
export async function submitForm(event: FormEvent<HTMLFormElement>, save: (data: FormData) => Promise<void>) {
  event.preventDefault();
  const form = event.currentTarget;
  await save(new FormData(form));
  form.reset();
}
