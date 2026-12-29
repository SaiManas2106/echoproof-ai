// All local inference routes share one slot. Only a user action can retry a POST.
(function (root) {
  "use strict";

  const listeners = new Set();
  let state = null;
  let deadline = 0;
  let timer;

  function update(reason) {
    const remaining = deadline - performance.now();
    const seconds = Math.ceil(remaining / 1000);
    state =
      seconds > 0
        ? {
            reason,
            countdown:
              "Try again in " +
              seconds +
              (seconds === 1 ? " second." : " seconds."),
          }
        : null;
    if (state) {
      timer = setTimeout(
        () => update(reason),
        Math.ceil(remaining - (seconds - 1) * 1000),
      );
    }
    for (const listener of listeners) listener();
  }

  function handle(response) {
    if (response.status !== 409 && response.status !== 503) return false;
    const hint = response.headers.get("Retry-After") || "";
    let seconds = /^\d+$/.test(hint) ? Number(hint) : 0;
    if (!seconds || !Number.isSafeInteger(seconds * 1000)) {
      // Older versions returned a bare 409. Other 503s are ordinary errors.
      if (response.status !== 409) return false;
      seconds = 2;
    }
    const until = performance.now() + seconds * 1000;
    if (state && until <= deadline) return true;
    clearTimeout(timer);
    deadline = until;
    update(
      response.status === 503
        ? "The local agent is still cleaning up a previous run."
        : "Another local review is in progress.",
    );
    return true;
  }

  function subscribe(listener) {
    listeners.add(listener);
    return () => listeners.delete(listener);
  }

  // Keep the changing digits outside the live region to avoid announcing every tick.
  function bind(button, notice) {
    const reason = document.createElement("span");
    const countdown = document.createElement("span");
    reason.setAttribute("role", "status");
    countdown.setAttribute("role", "timer");
    notice.append(reason, " ", countdown);
    subscribe(() => {
      button.disabled = !!state;
      notice.hidden = !state;
      const message = state?.reason || "";
      if (reason.textContent !== message) reason.textContent = message;
      countdown.textContent = state?.countdown || "";
    });
  }

  root.EchoRetry = Object.freeze({
    handle,
    bind,
    subscribe,
    getSnapshot: () => state,
  });
})(globalThis);
