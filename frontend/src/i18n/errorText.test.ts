import { describe, expect, it } from "vitest";
import { ApiError, type ErrorEnvelope } from "../api/client";
import { en } from "./en";
import { errorText } from "./errorText";
import { ru } from "./ru";

function refusal(code: ErrorEnvelope["code"], message: string): ApiError {
  return new ApiError(409, { code, message, request_id: null, details: null });
}

const tooShort = {
  type: "string_too_short",
  msg: "String should have at least 3 characters",
  ctx: { min_length: 3 },
};

// The backend answers in English with a stable code: a translation goes by the
// code, and a refusal nobody translated must still say something.
describe("errorText", () => {
  it.each([
    ["a refusal, by its code", refusal("login_already_taken", "Taken"), "Этот логин уже занят"],
    [
      "a refusal without a translation, in the backend's words",
      refusal("category_archived", "Archived"),
      "Archived",
    ],
    ["a broken rule, with its number", tooShort, "Слишком коротко. Минимум символов: 3"],
    [
      "a rule without a translation, in the backend's words",
      { type: "url_parsing", msg: "Not a URL", ctx: {} },
      "Not a URL",
    ],
    ["an answer that is not the backend's", new ApiError(502, "<html>"), ru.errors.failed(502)],
    ["no answer at all", new TypeError("Failed to fetch"), ru.errors.unreachable],
  ])("tells %s", (_case, error, expected) => {
    expect(errorText(error, ru)).toBe(expected);
  });

  it("keeps the backend's own words in English", () => {
    expect(errorText(refusal("login_already_taken", "Taken"), en)).toBe("Taken");
    expect(errorText(tooShort, en)).toBe(tooShort.msg);
  });
});
