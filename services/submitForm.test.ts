import type { FormEvent } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { submitForm } from "./submitForm";

function createEvent() {
  const form = { reset: vi.fn() };
  const event = { currentTarget: form as unknown, preventDefault: vi.fn() };
  return { form, event, submitEvent: event as unknown as FormEvent<HTMLFormElement> };
}

describe("submitForm", () => {
  beforeEach(() => { vi.stubGlobal("FormData", class { constructor(readonly form: unknown) {} }); });
  afterEach(() => { vi.unstubAllGlobals(); });

  it("saves once and clears the form after React clears currentTarget", async () => {
    const { form, event, submitEvent } = createEvent();
    const save = vi.fn(async () => { await Promise.resolve(); });
    const pending = submitForm(submitEvent, save);
    event.currentTarget = null;
    await expect(pending).resolves.toBeUndefined();
    expect(event.preventDefault).toHaveBeenCalledOnce();
    expect(save).toHaveBeenCalledOnce();
    expect(form.reset).toHaveBeenCalledOnce();
  });

  it("keeps the entered values and reports the error when the save fails", async () => {
    const { form, submitEvent } = createEvent();
    await expect(submitForm(submitEvent, async () => { throw new Error("Save failed"); })).rejects.toThrow("Save failed");
    expect(form.reset).not.toHaveBeenCalled();
  });
});
