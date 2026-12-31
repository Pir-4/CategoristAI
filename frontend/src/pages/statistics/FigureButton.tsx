import { Anchor } from "@mantine/core";
import type { ReactNode } from "react";

interface FigureButtonProps {
  /** Called with the button itself. */
  onOpen: (button: HTMLElement) => void;
  children: ReactNode;
}

/** A figure that opens what it is made of. It looks like the text it stands in. */
export function FigureButton({ onOpen, children }: FigureButtonProps) {
  return (
    <Anchor
      component="button"
      type="button"
      inherit
      c="inherit"
      aria-haspopup="dialog"
      onClick={(event) => onOpen(event.currentTarget)}
    >
      {children}
    </Anchor>
  );
}
