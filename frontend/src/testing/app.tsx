// The whole app on a fake network, for a test of a screen. The test acts as a
// User through `user` and reads the page through Testing Library's `screen`.
// A file that uses it starts with `// @vitest-environment jsdom`.

import { notifications } from "@mantine/notifications";
import { cleanup, configure, render } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { onTestFinished, vi } from "vitest";
// Loaded with the file, so that the first test does not spend its time on it.
import "../App";
import { fakeBackend, type Routes, tokens } from "./backend";

// How long `findBy` waits. The library's second is too close to what a page
// takes on a busy CI machine; a test that passes is no slower for it.
configure({ asyncUtilTimeout: 3000 });

// What jsdom lacks because it draws nothing.
class NoResizes implements ResizeObserver {
  observe() {}
  unobserve() {}
  disconnect() {}
}
window.ResizeObserver ??= NoResizes;
Element.prototype.scrollIntoView = () => {};
// Without a size every element counts as scrolled out of sight, and Mantine
// hides the dropdown of a field that is: all get one box, in plain view.
const BOX = new DOMRect(0, 0, 100, 100);
Element.prototype.getBoundingClientRect = () => BOX;
Object.defineProperties(Element.prototype, {
  clientWidth: { get: () => BOX.width },
  clientHeight: { get: () => BOX.height },
});

/** A User whose session survives the reload that a test starts with. */
const SIGNED_IN: Routes = {
  "POST /auth/refresh": () => tokens("access"),
  "GET /users/me": () => ({
    id: "u1",
    login: "auto_test_user",
    created_at: "2026-12-26T00:00:00Z",
  }),
};

/**
 * Starts the app at an address, as a reload of that page would: the real
 * routes and providers, with a session and a query cache of their own. The
 * User is signed in, unless `routes` answers `POST /auth/refresh` otherwise.
 *
 * `reload` does what the browser's button does: the app starts again at the
 * address the test has come to, over the same `localStorage` and backend.
 */
export async function startApp(address: string, routes: Routes) {
  const backend = fakeBackend({ ...SIGNED_IN, ...routes });
  vi.stubGlobal("fetch", backend.fetch);
  window.localStorage.clear();
  window.history.replaceState(null, "", address);

  onTestFinished(() => {
    cleanup();
    // Mantine's own store: it outlives the app that showed them.
    notifications.clean();
  });

  async function load() {
    // The session and the query cache are the app's own modules: loaded anew,
    // they are this test's alone, and start as they do in a browser.
    vi.resetModules();
    const { createApp } = await import("../App");
    render(createApp());
  }
  await load();
  return {
    user: userEvent.setup(),
    backend,
    reload: () => {
      cleanup();
      return load();
    },
  };
}
