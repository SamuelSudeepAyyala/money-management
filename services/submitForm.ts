import type { FormEvent } from "react";

const pendingSaves = new WeakMap<HTMLFormElement, Promise<void>>();

/**
 * Saves a form, then clears it. The form is read from the event before the first
 * await because React sets event.currentTarget to null once the handler yields.
 * Submitting a form again while it is still saving (a double-click, or Enter pressed
 * twice) joins the save in progress instead of creating a second record.
 */
export function submitForm(event: FormEvent<HTMLFormElement>, save: (data: FormData) => Promise<void>): Promise<void> {
  event.preventDefault();
  const form = event.currentTarget;
  const pending = pendingSaves.get(form);
  if (pending) return pending;
  const run = async () => {
    form.setAttribute("aria-busy", "true");
    try {
      await save(new FormData(form));
      form.reset();
    } finally {
      pendingSaves.delete(form);
      form.removeAttribute("aria-busy");
    }
  };
  const saving = run();
  pendingSaves.set(form, saving);
  return saving;
}
