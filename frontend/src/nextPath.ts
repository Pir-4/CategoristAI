// A base no real request ever goes to: `next` is resolved against it only to
// find out whether the browser would leave the app when following it.
const APP = new URL("https://app.invalid");

/**
 * Where to go after logging in or signing up: `next` when it is a path inside
 * this app, otherwise `/`.
 *
 * `next` comes from the URL, so a crafted link controls it. A path is in-app
 * when it starts with `/` and, resolved the way the browser would resolve it,
 * stays on this origin. The second check is what stops `//host`, and `/\host`,
 * which browsers read the same way: both lead to another site.
 */
export function nextPath(next: string | null): string {
  if (next === null || !next.startsWith("/")) {
    return "/";
  }
  const target = new URL(next, APP);
  if (target.origin !== APP.origin) {
    return "/";
  }
  return `${target.pathname}${target.search}${target.hash}`;
}
