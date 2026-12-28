import { Alert, Anchor, Button, PasswordInput, Stack, Text, TextInput } from "@mantine/core";
import { useForm } from "@mantine/form";
import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useLocation } from "react-router";
import { type Schemas, session } from "../api";
import { ErrorText, useMessages } from "../i18n";
import { AuthCard } from "./AuthCard";
import { placeError } from "./formErrors";

export function LoginPage() {
  const { auth } = useMessages();
  const { search } = useLocation();
  const form = useForm<Schemas["LoginRequest"]>({
    mode: "uncontrolled",
    initialValues: { login: "", password: "" },
  });
  // Decided when the answer arrives, cleared on every new submit.
  const [formError, setFormError] = useState<Error | null>(null);
  // On success the session is signed in and the route guard leads on.
  const logIn = useMutation({
    mutationFn: (body: Schemas["LoginRequest"]) => session.logIn(body),
    onError: (error) => {
      // Wrong credentials go to the Alert; a rule the input broke (a login
      // longer than the backend allows) goes beside its field.
      const { byField, alert } = placeError(error, ["login", "password"]);
      form.setErrors(byField);
      setFormError(alert);
    },
  });

  return (
    <AuthCard title={auth.logInTitle}>
      <form
        onSubmit={form.onSubmit(
          (values) => {
            setFormError(null);
            logIn.mutate(values);
          },
          () => setFormError(null),
        )}
      >
        <Stack>
          {formError && (
            <Alert color="red" title={auth.logInFailed}>
              <ErrorText of={formError} />
            </Alert>
          )}
          <TextInput
            label={auth.login}
            autoComplete="username"
            required
            key={form.key("login")}
            {...form.getInputProps("login")}
          />
          <PasswordInput
            label={auth.password}
            visibilityToggleButtonProps={{ "aria-label": auth.showPassword }}
            autoComplete="current-password"
            required
            key={form.key("password")}
            {...form.getInputProps("password")}
          />
          <Button type="submit" loading={logIn.isPending}>
            {auth.logIn}
          </Button>
          <Text size="sm" ta="center">
            {auth.newHere} {/* Keeps `next`, so signing up returns where logging in would have. */}
            <Anchor component={Link} to={`/register${search}`}>
              {auth.signUp}
            </Anchor>
          </Text>
        </Stack>
      </form>
    </AuthCard>
  );
}
