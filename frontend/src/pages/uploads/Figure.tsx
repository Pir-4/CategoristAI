import { Text } from "@mantine/core";
import type { ReactNode } from "react";

interface FigureProps {
  label: string;
  value: ReactNode;
  color?: string;
}

/** One number the User reads at a glance, under its name. */
export function Figure({ label, value, color }: FigureProps) {
  return (
    <div>
      <Text size="sm" c="dimmed">
        {label}
      </Text>
      <Text size="xl" fw={600} {...(color && { c: color })}>
        {value}
      </Text>
    </div>
  );
}
