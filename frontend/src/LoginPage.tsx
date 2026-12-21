import {
  Alert,
  Button,
  Container,
  Paper,
  PasswordInput,
  Stack,
  TextInput,
  Title,
} from "@mantine/core";
import { useForm } from "@mantine/form";
import { notifications } from "@mantine/notifications";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api, type Schemas, setAccessToken, unwrap } from "./api/client";

// The smoke form of the Phase 3 scaffold: proves proxy, generated client,
// TanStack Query, Mantine and the backend's error envelope work together.
export function LoginPage() {
  const form = useForm<Schemas["LoginRequest"]>({
    mode: "uncontrolled",
    initialValues: { login: "", password: "" },
  });

  const loginMutation = useMutation({
    mutationFn: (body: Schemas["LoginRequest"]) => unwrap(api.POST("/api/v1/auth/login", { body })),
    onSuccess: (tokens) => setAccessToken(tokens.access_token),
    onError: (error) =>
      notifications.show({ color: "red", title: "Login failed", message: error.message }),
  });

  // Called only once the login has stored a token: an authenticated request.
  const me = useQuery({
    queryKey: ["users", "me"],
    queryFn: () => unwrap(api.GET("/api/v1/users/me")),
    enabled: loginMutation.isSuccess,
    // A failure here is a 401 or a bug: retrying only delays the message.
    retry: false,
  });

  if (me.data) {
    return (
      <Container size="xs" py="xl">
        <Title order={2}>Hello, {me.data.login}</Title>
      </Container>
    );
  }

  return (
    <Container size="xs" py="xl">
      <Paper withBorder p="lg" radius="md">
        <form onSubmit={form.onSubmit((values) => loginMutation.mutate(values))}>
          <Stack>
            <Title order={2}>CategoristAI</Title>
            {me.error && (
              <Alert color="red" title="Could not load your profile">
                {me.error.message}
              </Alert>
            )}
            <TextInput
              label="Login"
              autoComplete="username"
              required
              key={form.key("login")}
              {...form.getInputProps("login")}
            />
            <PasswordInput
              label="Password"
              autoComplete="current-password"
              required
              key={form.key("password")}
              {...form.getInputProps("password")}
            />
            <Button type="submit" loading={loginMutation.isPending || me.isFetching}>
              Log in
            </Button>
          </Stack>
        </form>
      </Paper>
    </Container>
  );
}
