import { Alert, Anchor, Button, PasswordInput, Stack, Text, TextInput } from "@mantine/core";
import { useForm } from "@mantine/form";
import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useLocation } from "react-router";
import { type Schemas, session } from "../api";
import { ErrorText, Message, useMessages } from "../i18n";
import { AuthCard } from "./AuthCard";
import { placeError } from "./formErrors";

type SignUpValues = Schemas["UserCreate"] & { confirmation: string };

export function SignUpPage() {
  const { auth } = useMessages();
  const { search } = useLocation();
  const form = useForm<SignUpValues>({
    mode: "uncontrolled",
    initialValues: { login: "", password: "", confirmation: "" },
    // Checked here only: the backend never sees the confirmation.
    validate: {
      confirmation: (value, values) =>
        value === values.password ? null : <Message of={(m) => m.auth.passwordsDiffer} />,
    },
  });
  // What no field can show goes to the form's Alert. Decided when the answer
  // arrives (a field error clears as the User types, and must not then turn
  // into an Alert), and cleared on every new submit.
  const [formError, setFormError] = useState<Error | null>(null);
  // On success the session is signed in and the route guard leads on.
  const signUp = useMutation({
    mutationFn: ({ login, password }: SignUpValues) => session.signUp({ login, password }),
    onError: (error) => {
      // The backend's rules, shown beside the field that broke them.
      const { byField, alert } = placeError(error, ["login", "password"], {
        login_already_taken: "login",
      });
      form.setErrors(byField);
      setFormError(alert);
    },
  });

  return (
    <AuthCard title={auth.signUpTitle}>
      <form
        onSubmit={form.onSubmit(
          (values) => {
            setFormError(null);
            signUp.mutate(values);
          },
          () => setFormError(null),
        )}
      >
        <Stack>
          {formError && (
            <Alert color="red" title={auth.signUpFailed}>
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
            autoComplete="new-password"
            required
            key={form.key("password")}
            {...form.getInputProps("password")}
          />
          <PasswordInput
            label={auth.confirmPassword}
            visibilityToggleButtonProps={{ "aria-label": auth.showPassword }}
            autoComplete="new-password"
            required
            key={form.key("confirmation")}
            {...form.getInputProps("confirmation")}
          />
          <Button type="submit" loading={signUp.isPending}>
            {auth.signUp}
          </Button>
          <Text size="sm" ta="center">
            {auth.haveLogin}{" "}
            <Anchor component={Link} to={`/login${search}`}>
              {auth.logIn}
            </Anchor>
          </Text>
        </Stack>
      </form>
    </AuthCard>
  );
}
