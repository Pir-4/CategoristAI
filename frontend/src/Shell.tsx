import { AppShell, Burger, Button, Group, NavLink, Text, Title } from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import { notifications } from "@mantine/notifications";
import { useMutation } from "@tanstack/react-query";
import { Link, Outlet, useLocation } from "react-router";
import { session } from "./api";
import { useCurrentUser } from "./currentUser";

/** The side navigation, in order. */
const PAGES = [{ to: "/accounts", label: "Accounts" }];

/**
 * Every protected page: the app's name, who is signed in, Log out, and the
 * side navigation, folded behind a burger on a narrow screen.
 */
export function Shell() {
  const { pathname } = useLocation();
  const [navOpened, nav] = useDisclosure();
  const me = useCurrentUser();
  const logOut = useMutation({
    mutationFn: () => session.logOut(),
    // The session is cleared and the guard leaves for Log in either way; this
    // only says the backend was not reached, so the session may survive there.
    onError: () =>
      notifications.show({
        color: "yellow",
        title: "Logged out on this device only",
        message: "The server could not be reached to end the session.",
      }),
  });

  return (
    <AppShell
      header={{ height: 56 }}
      navbar={{ width: 220, breakpoint: "sm", collapsed: { mobile: !navOpened } }}
      padding="md"
    >
      <AppShell.Header>
        <Group h="100%" px="md" justify="space-between" wrap="nowrap">
          <Group gap="sm" wrap="nowrap">
            <Burger
              opened={navOpened}
              onClick={nav.toggle}
              hiddenFrom="sm"
              size="sm"
              aria-label="Toggle navigation"
            />
            <Title order={3}>CategoristAI</Title>
          </Group>
          <Group wrap="nowrap">
            {/* No room for it beside the burger: the navigation shows it there. */}
            {me.data && <Text visibleFrom="sm">{me.data.login}</Text>}
            <Button variant="default" loading={logOut.isPending} onClick={() => logOut.mutate()}>
              Log out
            </Button>
          </Group>
        </Group>
      </AppShell.Header>
      <AppShell.Navbar p="xs">
        {PAGES.map(({ to, label }) => (
          <NavLink
            key={to}
            component={Link}
            to={to}
            label={label}
            active={pathname.startsWith(to)}
            onClick={nav.close}
          />
        ))}
        {me.data && (
          <Text hiddenFrom="sm" c="dimmed" p="sm">
            Signed in as {me.data.login}
          </Text>
        )}
      </AppShell.Navbar>
      <AppShell.Main>
        <Outlet />
      </AppShell.Main>
    </AppShell>
  );
}
