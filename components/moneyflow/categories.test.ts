import { describe, expect, it } from "vitest";
import { billCategories, expenseCategories } from "./categories";

describe("categories", () => {
  it("only offers bill categories that transactions accept", () => {
    expect(billCategories.filter(category => !expenseCategories.includes(category))).toEqual([]);
  });
});
