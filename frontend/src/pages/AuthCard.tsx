import { Center, Container, Paper, Title } from "@mantine/core";
import type { ReactNode } from "react";
import { LanguageSwitch } from "../LanguageSwitch";

/** The frame Log in and Sign up share: the app's name over one form, the language under it. */
export function AuthCard({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Container size="xs" py="xl">
      <Title order={1} ta="center" mb="lg">
        CategoristAI
      </Title>
      <Paper withBorder p="lg" radius="md">
        <Title order={2} mb="md">
          {title}
        </Title>
        {children}
      </Paper>
      <Center mt="md">
        <LanguageSwitch />
      </Center>
    </Container>
  );
}
