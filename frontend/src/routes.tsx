// Who may see which page. Every redirect lives here, decided by the session
// status alone: forms and buttons change the session, never the location.

import { Center, Loader } from "@mantine/core";
import { Navigate, Outlet, useLocation, useSearchParams } from "react-router";
import { useSessionStatus } from "./api";
import { nextPath } from "./nextPath";

/** Nothing renders until the session is known: no flash of Log in on reload. */
export function SessionGate() {
  if (useSessionStatus() === "restoring") {
    return (
      <Center h="100vh">
        <Loader />
      </Center>
    );
  }
  return <Outlet />;
}

/**
 * A protected page. Without a session - a first visit, or one that could not
 * be renewed - it goes to Log in and remembers where it was, unless that was
 * `/`. After Log out it goes to Log in and remembers nothing: the next person
 * at this browser is not sent to the last one's page.
 */
export function Protected() {
  const status = useSessionStatus();
  const location = useLocation();
  if (status === "loggedOut") {
    return <Navigate to="/login" replace />;
  }
  if (status !== "signedIn") {
    const here = `${location.pathname}${location.search}${location.hash}`;
    const to = here === "/" ? "/login" : `/login?next=${encodeURIComponent(here)}`;
    return <Navigate to={to} replace />;
  }
  return <Outlet />;
}

/**
 * Log in and Sign up. Signed in, they lead on: to a safe `next`, else to `/`.
 * That is also how logging in or signing up arrives where it was going.
 */
export function PublicOnly() {
  const [params] = useSearchParams();
  if (useSessionStatus() === "signedIn") {
    return <Navigate to={nextPath(params.get("next"))} replace />;
  }
  return <Outlet />;
}
