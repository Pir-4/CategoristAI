import { AppShell, Button, Group, Text, Title } from "@mantine/core";
import { notifications } from "@mantine/notifications";
import { useMutation } from "@tanstack/react-query";
import { Outlet } from "react-router";
import { session } from "./api";
import { useCurrentUser } from "./currentUser";

/** Every protected page: the app's name, who is signed in, and Log out. */
export function Shell() {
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
    <AppShell header={{ height: 56 }} padding="md">
      <AppShell.Header>
        <Group h="100%" px="md" justify="space-between">
          <Title order={3}>CategoristAI</Title>
          <Group>
            {me.data && <Text>{me.data.login}</Text>}
            <Button variant="default" loading={logOut.isPending} onClick={() => logOut.mutate()}>
              Log out
            </Button>
          </Group>
        </Group>
      </AppShell.Header>
      <AppShell.Main>
        <Outlet />
      </AppShell.Main>
    </AppShell>
  );
}
