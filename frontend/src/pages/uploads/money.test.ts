import { describe, expect, it } from "vitest";
import { isAmount, subtract } from "./money";

// The difference the User is asked to confirm. One side is the backend's text,
// the other is as typed, so it may be short of its decimals.
describe("subtract", () => {
  it.each([
    ["equal amounts leave a plain zero", "986.24", "986.24", "0.00"],
    ["a result below zero, under one unit", "10.00", "10.05", "-0.05"],
    ["a negative operand is added", "10.00", "-2.50", "12.50"],
    ["an overdrawn account", "-10.25", "2.50", "-12.75"],
    ["no decimals typed", "986.24", "986", "0.24"],
    ["one decimal typed", "986.24", "986.2", "0.04"],
    ["a decimal point just typed", "986.24", "986.", "0.24"],
    // As floats these are 0.02 apart.
    ["more digits than a float holds", "90071992547409.93", "90071992547409.92", "0.01"],
  ])("%s", (_case, amount, other, expected) => {
    expect(subtract(amount, other)).toBe(expected);
  });
});

describe("isAmount", () => {
  it.each([
    ["", false],
    ["-", false],
    ["986.", true],
    ["-0.5", true],
  ])("of %j is %s", (text, expected) => {
    expect(isAmount(text)).toBe(expected);
  });
});
