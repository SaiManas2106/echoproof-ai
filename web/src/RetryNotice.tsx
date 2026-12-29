import { useSyncExternalStore } from "react";

// The lab and standalone views load the same helper from public/check.
declare global {
  const EchoRetry: {
    handle(response: Response): boolean;
    getSnapshot(): { reason: string; countdown: string } | null;
    subscribe(listener: () => void): () => void;
  };
}

export function useRetryDelay() {
  return useSyncExternalStore(EchoRetry.subscribe, EchoRetry.getSnapshot);
}

export function RetryNotice() {
  const delay = useRetryDelay();
  return delay ? (
    <div className="warning">
      <span role="status">{delay.reason}</span>{" "}
      <span role="timer">{delay.countdown}</span>
    </div>
  ) : null;
}
