import {
  createContext,
  createElement,
  useCallback,
  useContext,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
import { Group, Skeleton, Stack } from "@mantine/core";
import { CopilotChatMessageView, CopilotChatView, useAgent, useCopilotChatConfiguration } from "@copilotkit/react-core/v2";

// What each thread showed last, so that a chat which opens it again need not
// start empty. Only this page's memory: a reload asks the server.
const MAX_THREADS = 20;
const NO_UPDATES = [];
const shown = new Map();
const listeners = new Set();

function subscribe(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function keep(threadId, messages) {
  shown.delete(threadId);
  shown.set(threadId, messages);
  if (shown.size > MAX_THREADS) shown.delete(shown.keys().next().value);
}

/** Keeps what a thread shows; no messages forget it. */
export function rememberThread(threadId, messages) {
  if (!threadId) return;
  if (messages?.length) keep(threadId, [...messages]);
  else shown.delete(threadId);
}

export function rememberedMessages(threadId) {
  return shown.get(threadId);
}

// ---------------------------------------------------------------------------
// Preloading: what `connect` would show, fetched before the chat opens
// ---------------------------------------------------------------------------
const MAX_REQUESTS = 3;
const waiting = [];
const requested = new Set();
let running = 0;

/** The messages in the first snapshot of a stream; none if it ends without one. */
async function readSnapshot(body) {
  const reader = body.pipeThrough(new TextDecoderStream()).getReader();
  let text = "";
  try {
    for (;;) {
      const { done, value } = await reader.read();
      text += value ?? "";
      const frames = text.split("\n\n");
      text = done ? "" : frames.pop();
      for (const frame of frames) {
        if (!frame.startsWith("data:")) continue;
        const event = JSON.parse(frame.slice("data:".length));
        if (event.type === "MESSAGES_SNAPSHOT") return event.messages;
      }
      if (done) return [];
    }
  } finally {
    // An active run would go on streaming.
    reader.cancel().catch(() => {});
  }
}

async function fetchThread({ runtimeUrl, credentials, agentId, threadId }) {
  const response = await fetch(`${runtimeUrl}/agent/${encodeURIComponent(agentId)}/connect`, {
    method: "POST",
    credentials,
    headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
    body: JSON.stringify({ threadId, runId: crypto.randomUUID() }),
  });
  if (!response.ok || !response.body) return;
  const messages = await readSnapshot(response.body);
  // A chat that opened the thread meanwhile knows more.
  if (shown.has(threadId)) return;
  keep(threadId, messages);
  listeners.forEach((listener) => listener());
}

function next() {
  while (running < MAX_REQUESTS && waiting.length) {
    const thread = waiting.shift();
    running += 1;
    fetchThread(thread)
      // The chat asks again when it opens, and reports what is wrong.
      .catch((error) => console.debug("appkit chat: preloading failed", error))
      .finally(() => {
        running -= 1;
        requested.delete(thread.threadId);
        next();
      });
  }
}

function preload(thread, urgent = false) {
  const { threadId } = thread;
  if (!threadId || shown.has(threadId) || requested.has(threadId)) return;
  requested.add(threadId);
  if (urgent) waiting.unshift(thread);
  else waiting.push(thread);
  next();
}

export function ThreadPreload({ runtimeUrl, credentials = "include", agentId, threadIds, isNew = false }) {
  const ids = JSON.stringify(threadIds ?? []);
  // While drawing, because a chat for the new thread is drawn right after this.
  useMemo(() => {
    if (!isNew) return;
    for (const id of JSON.parse(ids)) if (!shown.has(id)) keep(id, []);
  }, [ids, isNew]);
  useEffect(() => {
    for (const threadId of JSON.parse(ids)) preload({ runtimeUrl, credentials, agentId, threadId });
  }, [runtimeUrl, credentials, agentId, ids]);
  useEffect(() => {
    const onPointerOver = (event) => {
      const threadId = event.target.closest?.("[data-preload-thread]")?.dataset.preloadThread;
      if (threadId) preload({ runtimeUrl, credentials, agentId, threadId }, true);
    };
    document.addEventListener("pointerover", onPointerOver, { passive: true });
    return () => document.removeEventListener("pointerover", onPointerOver);
  }, [runtimeUrl, credentials, agentId]);
  return null;
}

/** Remembers a thread after each run. Restoring one is a run for CopilotKit, too. */
export function ThreadMemory({ agentId }) {
  const { agent } = useAgent({ agentId, updates: NO_UPDATES });
  useEffect(() => {
    if (!agent) return undefined;
    const subscription = agent.subscribe({
      // The agent may have moved on to another thread; the run's input has not.
      onRunFinalized: ({ messages, input }) => {
        if (messages?.length) rememberThread(input?.threadId, messages);
      },
    });
    return () => subscription.unsubscribe();
  }, [agent]);
  return null;
}

/** Whether messages are shown from memory, so their cards must not report again. */
export const RestoringContext = createContext(false);

export function useIsRestoring() {
  return useContext(RestoringContext);
}

// ---------------------------------------------------------------------------
// Scrolling: a chat opens at its end. Only what comes later scrolls there.
// ---------------------------------------------------------------------------
// Cards still grow for a moment after they are drawn.
const SETTLE_MS = 1000;
const SetRestoringContext = createContext(null);

/** Moves to the end before each frame is drawn; a jump by the library is a frame late. */
function useHeldPosition(active) {
  const scroll = useRef(null);
  const [scroller, setScroller] = useState(null);
  const contextRef = useCallback((context) => {
    scroll.current = context;
    setScroller(context?.scrollRef.current ?? null);
  }, []);
  useLayoutEffect(() => {
    const content = scroller?.firstElementChild;
    if (!active || !content) return undefined;
    let position = scroller.scrollTop;
    const onScroll = () => {
      position = scroller.scrollTop;
    };
    const hold = () => {
      const state = scroll.current?.state;
      if (!state) return;
      // New messages move the reader to the top, also one who had scrolled up.
      state.scrollTop = state.escapedFromLock ? position : state.targetScrollTop;
    };
    hold();
    const observer = new ResizeObserver(hold);
    observer.observe(content);
    scroller.addEventListener("scroll", onScroll);
    return () => {
      observer.disconnect();
      scroller.removeEventListener("scroll", onScroll);
    };
  }, [scroller, active]);
  return [contextRef, scroll];
}

/**
 * CopilotKit's `scrollView`. By itself that glides to the end twice: when the
 * chat opens, and when the server's messages replace the remembered ones.
 */
export function SteadyScrollView(props) {
  const [restoring, setRestoring] = useState(false);
  const [settled, setSettled] = useState(false);
  const [contextRef, scroll] = useHeldPosition(!settled);
  useEffect(() => {
    setSettled(false);
    if (restoring) return undefined;
    // Suggestions only appear once the chat has connected.
    const connecting = () =>
      scroll.current?.scrollRef.current?.closest('[data-copilot-connecting="true"]') != null;
    const timer = setInterval(() => {
      if (connecting()) return;
      clearInterval(timer);
      setSettled(true);
    }, SETTLE_MS);
    return () => clearInterval(timer);
  }, [restoring, scroll]);
  return createElement(
    SetRestoringContext.Provider,
    { value: setRestoring },
    createElement(CopilotChatView.ScrollView, {
      ...props,
      contextRef,
      initial: "instant",
      resize: settled ? "smooth" : "instant",
    }),
  );
}

function MessagesPlaceholder() {
  return createElement(
    Stack,
    { gap: "lg", py: "xl", "aria-hidden": true },
    createElement(Group, { justify: "flex-end" }, createElement(Skeleton, { h: 36, w: "45%", radius: "lg" })),
    createElement(
      Stack,
      { gap: "xs" },
      ["95%", "88%", "60%"].map((w) => createElement(Skeleton, { key: w, h: 12, w, radius: "xl" })),
    ),
  );
}

/**
 * CopilotKit's `connectingIndicator`: the messages seen last, or a placeholder.
 * `messageView` is the slot of the chat, so both look alike.
 */
export function RestoringThread({ messageView }) {
  const config = useCopilotChatConfiguration();
  const setRestoring = useContext(SetRestoringContext);
  useLayoutEffect(() => {
    setRestoring?.(true);
    return () => setRestoring?.(false);
  }, [setRestoring]);
  // A preloaded thread may arrive while the chat still connects.
  const messages = useSyncExternalStore(subscribe, () => rememberedMessages(config?.threadId));
  return createElement(
    "div",
    { role: "status", "aria-label": config?.labels?.chatConnectingLabel, "data-appkit-restoring": true },
    messages
      ? createElement(
          RestoringContext.Provider,
          { value: true },
          // The server may know more by now, so nothing here can be used yet.
          createElement("div", { inert: true }, createElement(CopilotChatMessageView, { messages, ...messageView })),
        )
      : createElement(MessagesPlaceholder),
  );
}
