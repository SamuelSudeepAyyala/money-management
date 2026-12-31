import type { FormEvent } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { submitForm } from "./submitForm";

function createEvent() {
  const form = { reset: vi.fn(), setAttribute: vi.fn(), removeAttribute: vi.fn() };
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

  it("saves once when the form is submitted twice before the first save finishes", async () => {
    const { event, submitEvent } = createEvent();
    let finish = () => {};
    const save = vi.fn(() => new Promise<void>(resolve => { finish = resolve; }));
    const first = submitForm(submitEvent, save);
    const second = submitForm(submitEvent, save);
    finish();
    await Promise.all([first, second]);
    expect(save).toHaveBeenCalledOnce();
    expect(event.preventDefault).toHaveBeenCalledTimes(2);
  });

  it("can be submitted again after a save finishes or fails", async () => {
    const { submitEvent } = createEvent();
    const save = vi.fn(async () => {});
    await expect(submitForm(submitEvent, async () => { throw new Error("Save failed"); })).rejects.toThrow("Save failed");
    await submitForm(submitEvent, save);
    await submitForm(submitEvent, save);
    expect(save).toHaveBeenCalledTimes(2);
  });
});
