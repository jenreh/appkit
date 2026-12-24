import { createContext, useEffect, useRef } from "react";

// The slot components of the chat must keep their identity between renders, or
// React would remount the composer while the user types. They read what changes
// from this context instead.
export const ChatContext = createContext({});

export function useLatest(value) {
  const ref = useRef(value);
  ref.current = value;
  return ref;
}

// Functions that Reflex event handlers call (see bridge.py).
const BRIDGE = "__appkitAssistant";

export function useBridge(functions) {
  useEffect(() => {
    const bridge = (window[BRIDGE] ??= {});
    Object.assign(bridge, functions);
    return () => {
      // A chat that mounted meanwhile keeps its own functions.
      for (const [name, fn] of Object.entries(functions)) if (bridge[name] === fn) delete bridge[name];
    };
  }, [functions]);
}
