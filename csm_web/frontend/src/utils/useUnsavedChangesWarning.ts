import { useCallback, useEffect } from "react";
import { BlockerFunction, useBeforeUnload, useBlocker } from "react-router-dom";

const withoutTrailingSlash = (path: string) => path.replace(/\/+$/, "");

/**
 * Hook to warn before leaving a page with unsaved changes.
 *
 * While there are unsaved changes, in-app navigation (links and the back button) is held
 * until the user decides, and the browser asks before the tab is closed or reloaded.
 */
export default function useUnsavedChangesWarning(hasUnsavedChanges: boolean) {
  const shouldBlock = useCallback<BlockerFunction>(
    ({ currentLocation, nextLocation }) =>
      hasUnsavedChanges &&
      // links to the current page don't lose anything, so let them through
      withoutTrailingSlash(currentLocation.pathname) !== withoutTrailingSlash(nextLocation.pathname),
    [hasUnsavedChanges]
  );
  const blocker = useBlocker(shouldBlock);

  // stop asking if the changes are saved while the warning is open
  useEffect(() => {
    if (!hasUnsavedChanges && blocker.state === "blocked") blocker.reset();
  }, [hasUnsavedChanges, blocker]);

  // useBlocker only covers navigation within the app
  useBeforeUnload(
    useCallback(
      event => {
        if (hasUnsavedChanges) event.preventDefault();
      },
      [hasUnsavedChanges]
    )
  );

  return {
    showWarning: blocker.state === "blocked",
    stay: () => blocker.reset?.(),
    leave: () => blocker.proceed?.()
  };
}
