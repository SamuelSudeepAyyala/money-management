import { describe, expect, it } from "vitest";
import { accountTypeOptions } from "./accountTypes";

describe("accountTypeOptions", () => {
  it("offers each type under the lowercase value the API stores", () => {
    expect(accountTypeOptions("savings").map(option => option.value)).toEqual(["checking", "savings", "cash", "credit card", "investment"]);
  });

  it("keeps a stored type that is not in the list", () => {
    expect(accountTypeOptions("brokerage")).toContainEqual({ value: "brokerage", label: "brokerage" });
  });
});
