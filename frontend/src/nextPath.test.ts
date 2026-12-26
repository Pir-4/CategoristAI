import { describe, expect, it } from "vitest";
import { nextPath } from "./nextPath";

// Where to go after logging in. `next` arrives in the URL, so anyone can craft
// it: only a path inside this app may be followed, never another site.
describe("nextPath", () => {
  it.each([
    ["/", "/"],
    ["/balances", "/balances"],
    ["/balances?currency=GBP#latest", "/balances?currency=GBP#latest"],
  ])("follows the in-app path %s", (next, expected) => {
    expect(nextPath(next)).toBe(expected);
  });

  it.each([
    ["no next at all", null],
    ["an empty value", ""],
    ["an absolute URL", "https://evil.example/phish"],
    ["a protocol-relative URL", "//evil.example/phish"],
    // Browsers read a backslash after the first slash as a second slash.
    ["a backslash disguised as a second slash", "/\\evil.example/phish"],
    ["a relative path", "balances"],
    ["a script URL", "javascript:alert(1)"],
  ])("goes home instead of following %s", (_case, next) => {
    expect(nextPath(next)).toBe("/");
  });
});
