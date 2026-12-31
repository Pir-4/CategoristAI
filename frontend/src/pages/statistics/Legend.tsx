import { ColorSwatch, Group } from "@mantine/core";
import type { ReactNode } from "react";

interface LegendProps {
  label: string;
  items: { key: string; colour: string; name: ReactNode }[];
}

/** What the colours of a chart stand for, in words that a screen reader and a keyboard reach. */
export function Legend({ label, items }: LegendProps) {
  return (
    <Group gap="md" role="group" aria-label={label} style={{ rowGap: 4 }}>
      {items.map(({ key, colour, name }) => (
        <Group key={key} gap={6} wrap="nowrap">
          <ColorSwatch color={colour} size={12} withShadow={false} />
          {name}
        </Group>
      ))}
    </Group>
  );
}
