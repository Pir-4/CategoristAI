import { describe, expect, it } from "vitest";
import { readAmount, subtract } from "./money";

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

// What a User copies from a bank or types: read as meant, or not at all.
describe("readAmount", () => {
  it.each([
    ["279.21", "279.21"],
    ["279,21", "279.21"],
    ["1,234.56", "1234.56"],
    ["1.234,56", "1234.56"],
    ["1 234,56", "1234.56"],
    // As this very app writes it in Russian: spaces that do not break.
    ["1\u00a0234,56\u00a0£", "1234.56"],
    ["-£1,234,567.80", "-1234567.80"],
    ["1 234", "1234"],
    // Still being typed.
    ["986.", "986"],
    [".5", "0.5"],
    ["", null],
    ["-", null],
    // A thousand and something, or 1.234? Nobody can tell.
    ["1,234", null],
    ["1.234", null],
    ["279.215", null],
    ["10 20", null],
    ["12,34.56", null],
    ["1,234 567.00", null],
    ["12 or 13", null],
  ])("reads %j as %j", (text, expected) => {
    expect(readAmount(text)).toBe(expected);
  });
});
