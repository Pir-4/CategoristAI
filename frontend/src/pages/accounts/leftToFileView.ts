// The switch of an Account's page between what is left to file and everything.
// It lives in the page's address, so that a reload keeps it and a link sets it.

import { useSearchParams } from "react-router";

const SHOW = "show";
const LEFT = "left-to-file";

/** The Account's page on what is left to file. */
export function leftToFilePath(accountId: string): string {
  return `/accounts/${accountId}?${SHOW}=${LEFT}`;
}

/** Whether the page shows only what is left to file, and how to turn that. */
export function useOnlyLeftToFile(): [boolean, (only: boolean) => void] {
  const [params, setParams] = useSearchParams();
  function turn(only: boolean) {
    setParams(
      (current) => {
        if (only) {
          current.set(SHOW, LEFT);
        } else {
          current.delete(SHOW);
        }
        return current;
      },
      // Turning it is not a step: Back leaves the page.
      { replace: true },
    );
  }
  return [params.get(SHOW) === LEFT, turn];
}
