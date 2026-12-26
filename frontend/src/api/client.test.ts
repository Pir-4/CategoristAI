import { describe, expect, it } from "vitest";
import { ApiError, fieldErrors } from "./client";

function validationError(errors: unknown): ApiError {
  return new ApiError(422, {
    code: "request_validation_failed",
    message: "Request validation failed",
    request_id: "req",
    details: { errors },
  });
}

// A form shows a backend rule next to the field that broke it. The rules
// live in the Pydantic schemas only; the form reads them from the 422.
describe("fieldErrors", () => {
  it("puts each message on the body field it names", () => {
    const error = validationError([
      { type: "string_too_short", loc: ["body", "password"], msg: "Too short" },
      { type: "string_too_long", loc: ["body", "login"], msg: "Too long" },
    ]);

    expect(fieldErrors(error)).toEqual({ password: "Too short", login: "Too long" });
  });

  it("keeps the first message when a field broke two rules", () => {
    const error = validationError([
      { type: "a", loc: ["body", "password"], msg: "First" },
      { type: "b", loc: ["body", "password"], msg: "Second" },
    ]);

    expect(fieldErrors(error)).toEqual({ password: "First" });
  });

  it.each([
    ["an error that names no body field", validationError([{ loc: ["body"], msg: "Bad body" }])],
    [
      "a refusal that is not a validation error",
      new ApiError(409, {
        code: "login_already_taken",
        message: "Taken",
        request_id: null,
        details: null,
      }),
    ],
    ["a body that is not the envelope", new ApiError(502, "<html>Bad Gateway</html>")],
    ["not an ApiError at all", new TypeError("Failed to fetch")],
  ])("finds no field in %s", (_case, error) => {
    expect(fieldErrors(error)).toEqual({});
  });
});
