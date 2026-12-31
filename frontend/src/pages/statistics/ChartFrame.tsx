import { Alert, Center, Loader } from "@mantine/core";
import { Component, lazy, type ReactNode, Suspense } from "react";
import { useMessages } from "../../i18n";

// The charts, each loaded when it is first shown inside a `ChartFrame`.
const charts = () => import("./charts");
export const PaceLines = lazy(async () => ({ default: (await charts()).PaceLines }));
export const SpendingRing = lazy(async () => ({ default: (await charts()).SpendingRing }));
export const SpendingColumns = lazy(async () => ({ default: (await charts()).SpendingColumns }));

interface ChartFrameProps {
  /** About how high the charts will be, so that what is below stays in place. */
  height: number;
  children: ReactNode;
}

/**
 * Around every chart: a loader until the chart library is there, and a word in
 * its place when it cannot be, so that the rest of the page stays.
 */
export function ChartFrame({ height, children }: ChartFrameProps) {
  const { charts: text } = useMessages().statistics;
  return (
    <Boundary
      fallback={
        <Alert color="red" title={text.failed}>
          {text.failedHint}
        </Alert>
      }
    >
      <Suspense
        fallback={
          <Center h={height}>
            <Loader />
          </Center>
        }
      >
        {children}
      </Suspense>
    </Boundary>
  );
}

/** Only a class can catch what is thrown while its children render, a failed `lazy` included. */
class Boundary extends Component<{ fallback: ReactNode; children: ReactNode }> {
  override state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  override render() {
    return this.state.failed ? this.props.fallback : this.props.children;
  }
}
