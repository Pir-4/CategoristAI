import { Alert, Loader, Title } from "@mantine/core";
import { useCurrentUser } from "../currentUser";

export function WelcomePage() {
  const me = useCurrentUser();
  if (me.error) {
    return (
      <Alert color="red" title="Could not load who is signed in">
        {me.error.message}
      </Alert>
    );
  }
  if (!me.data) {
    return <Loader />;
  }
  return <Title order={2}>Welcome, {me.data.login}</Title>;
}
