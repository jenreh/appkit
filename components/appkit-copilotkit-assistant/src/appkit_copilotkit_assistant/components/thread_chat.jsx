import "@copilotkit/react-core/v2/styles.css";

import { createElement, useContext, useEffect, useMemo, useState } from "react";
import { ActionIcon, Button, Group, Stack, Textarea, Tooltip } from "@mantine/core";
import {
  CopilotChat,
  CopilotChatAssistantMessage,
  CopilotChatUserMessage,
  CopilotChatView,
  useAgent,
  useCopilotKit,
} from "@copilotkit/react-core/v2";
import { Download, Trash2 } from "lucide-react";
import {
  rememberThread,
  RestoringThread,
  SteadyScrollView,
  ThreadMemory,
} from "$/public/external/appkit_copilotkit/components/copilotkit/copilotkit_memory.jsx";
import { ChatContext, useBridge, useLatest } from "./chat_context.jsx";
import { ChatInput, QueueContext } from "./composer.jsx";
import { Markdown } from "./markdown.jsx";
import { ToolCalls } from "./tool_calls.jsx";

const NO_UPDATES = [];
// Parsing the answer again for every token would cost more than it shows.
const REDRAW_MS = 80;
const ICONS = { download: Download, trash: Trash2 };

// ---------------------------------------------------------------------------
// Turns: a user message and everything up to the next one. The server knows
// user messages by their id, answers only through the question before them.
// ---------------------------------------------------------------------------
export function turnStart(messages, messageId) {
  const index = messages.findIndex((m) => m.id === messageId);
  for (let i = index; i >= 0; i -= 1) if (messages[i].role === "user") return i;
  return -1;
}

export function turnEnd(messages, start) {
  let end = start + 1;
  while (end < messages.length && messages[end].role !== "user") end += 1;
  return end;
}

export function textOf(message) {
  const { content } = message;
  if (typeof content === "string") return content;
  if (!Array.isArray(content)) return "";
  return content
    .filter((part) => part.type === "text")
    .map((part) => part.text)
    .join("\n");
}

export function withText(message, text) {
  if (!Array.isArray(message.content)) return { ...message, content: text };
  const media = message.content.filter((part) => part.type !== "text");
  return { ...message, content: [{ type: "text", text }, ...media] };
}

// Of an attachment's metadata only `identifier` survives storing, but the chat
// labels a file by `filename`.
export function withFileNames(message) {
  if (!Array.isArray(message.content)) return message;
  const content = message.content.map((part) =>
    part.metadata?.identifier && !part.metadata.filename
      ? { ...part, metadata: { ...part.metadata, filename: part.metadata.identifier } }
      : part,
  );
  return { ...message, content };
}

function useTurns() {
  const { agent } = useAgent({ updates: NO_UPDATES });
  const { copilotkit } = useCopilotKit();
  return useMemo(() => {
    // Sending the user message again under its id replaces the stored turn.
    const resend = (index, message) => {
      if (index < 0 || agent.isRunning) return;
      agent.setMessages([...agent.messages.slice(0, index), message ?? agent.messages[index]]);
      copilotkit.runAgent({ agent }).catch((error) => console.error("appkit chat: run failed", error));
    };
    return {
      edit: (message, text) =>
        resend(agent.messages.findIndex((m) => m.id === message.id), withText(message, text)),
      regenerate: (message) => resend(turnStart(agent.messages, message.id)),
      turnId: (message) => agent.messages[turnStart(agent.messages, message.id)]?.id ?? "",
    };
  }, [agent, copilotkit]);
}

// ---------------------------------------------------------------------------
// Messages
// ---------------------------------------------------------------------------
function MessageActions({ message, role }) {
  const { messageActions, onMessageAction } = useContext(ChatContext);
  const turns = useTurns();
  const actions = (messageActions ?? []).filter((a) => !a.roles || a.roles.includes(role));
  return createElement(
    Group,
    { gap: 2, wrap: "nowrap", "data-appkit-actions": true },
    actions.map((action) =>
      createElement(
        Tooltip,
        { key: action.id, label: action.label },
        createElement(
          ActionIcon,
          {
            variant: "transparent",
            "aria-label": action.label,
            onClick: () => {
              if (action.confirm && !window.confirm(action.confirm)) return;
              onMessageAction.current?.(action.id, {
                id: message.id,
                turn_id: turns.turnId(message),
                role,
                text: textOf(message),
              });
            },
          },
          createElement(ICONS[action.icon]),
        ),
      ),
    ),
  );
}

function AssistantMessage(props) {
  const { allowRegenerate } = useContext(ChatContext);
  const turns = useTurns();
  return createElement(CopilotChatAssistantMessage, {
    ...props,
    markdownRenderer: Markdown,
    onRegenerate: allowRegenerate ? turns.regenerate : undefined,
    additionalToolbarItems: createElement(MessageActions, { message: props.message, role: "assistant" }),
  });
}
// CopilotChatMessageView looks up the parts of a message on the slot itself.
Object.assign(AssistantMessage, CopilotChatAssistantMessage);

function EditMessage({ message, onDone }) {
  const { editLabels } = useContext(ChatContext);
  const turns = useTurns();
  const [text, setText] = useState(() => textOf(message));
  return createElement(
    Stack,
    { gap: "xs", pt: "xl", "data-message-id": message.id },
    createElement(Textarea, {
      value: text,
      autosize: true,
      minRows: 3,
      maxRows: 12,
      autoFocus: true,
      onChange: (event) => setText(event.currentTarget.value),
    }),
    createElement(
      Group,
      { justify: "flex-end", gap: "xs" },
      createElement(Button, { variant: "default", size: "xs", onClick: onDone }, editLabels?.cancel ?? "Cancel"),
      createElement(
        Button,
        {
          size: "xs",
          disabled: !text.trim(),
          onClick: () => {
            onDone();
            turns.edit(message, text.trim());
          },
        },
        editLabels?.submit ?? "Send",
      ),
    ),
  );
}

function UserMessage(props) {
  const { allowEdit } = useContext(ChatContext);
  const [editing, setEditing] = useState(false);
  const message = useMemo(() => withFileNames(props.message), [props.message]);
  if (editing) return createElement(EditMessage, { message: props.message, onDone: () => setEditing(false) });
  return createElement(CopilotChatUserMessage, {
    ...props,
    message,
    onEditMessage: allowEdit ? () => setEditing(true) : undefined,
    additionalToolbarItems: createElement(MessageActions, { message: props.message, role: "user" }),
  });
}
Object.assign(UserMessage, CopilotChatUserMessage);

// ---------------------------------------------------------------------------
// View
// ---------------------------------------------------------------------------
function WelcomeScreen({ input, suggestionView }) {
  const { welcome } = useContext(ChatContext);
  return createElement(
    "div",
    { "data-appkit-welcome": true },
    createElement("div", null, welcome),
    createElement("div", null, suggestionView),
    input,
  );
}

const MESSAGE_VIEW = { assistantMessage: AssistantMessage, userMessage: UserMessage };

function Restoring() {
  return createElement(RestoringThread, { messageView: MESSAGE_VIEW });
}

// A chat page always names its thread. CopilotKit then hides the welcome
// screen, although a new thread is still empty.
function ChatView({ attachments, onRemoveAttachment, ...props }) {
  const { canSend, isNew } = useContext(ChatContext);
  // CopilotKit asks the server for a new thread, too. Until it answers, the
  // composer would sit in another view and lose the focus.
  // What the user sends meanwhile waits for the answer.
  const ready = isNew && props.isConnecting ? { messages: [], isConnecting: false, isRunning: false } : null;
  const queue = useMemo(() => ({ attachments, onRemoveAttachment }), [attachments, onRemoveAttachment]);
  return createElement(
    QueueContext.Provider,
    { value: queue },
    createElement(CopilotChatView, {
      ...props,
      ...ready,
      onSubmitMessage: canSend ? props.onSubmitMessage : undefined,
      connectingIndicator: Restoring,
      hasExplicitThreadId: false,
      input: ChatInput,
      messageView: MESSAGE_VIEW,
      scrollView: SteadyScrollView,
      welcomeScreen: WelcomeScreen,
    }),
  );
}
Object.assign(ChatView, CopilotChatView);

// ---------------------------------------------------------------------------
// Attachments: upload first, then send only the file's URL
// ---------------------------------------------------------------------------
const CHECK_CODES = { "file-too-large": "file_too_large", "invalid-type": "file_type_unsupported" };

async function uploadError(response) {
  const body = await response.json().catch(() => null);
  return body?.detail?.code ?? "";
}

function useAttachmentsConfig(spec, threadId, onFailedRef) {
  const key = JSON.stringify(spec ?? null);
  const threadRef = useLatest(threadId);
  return useMemo(() => {
    if (!spec?.enabled) return undefined;
    return {
      enabled: true,
      accept: spec.accept,
      maxSize: spec.max_size,
      maxConcurrentUploads: 3,
      onUpload: async (file) => {
        const form = new FormData();
        form.append("file", file);
        form.append("thread_id", threadRef.current ?? "");
        const response = await fetch(spec.upload_url, {
          method: "POST",
          body: form,
          credentials: "include",
          // A custom header forces a CORS preflight, so no other site can post.
          headers: { "X-Requested-With": "appkit" },
        });
        if (!response.ok) throw new Error(await uploadError(response));
        const stored = await response.json();
        return {
          type: "url",
          value: `${new URL(spec.upload_url, location.href)}/${stored.id}`,
          mimeType: stored.media_type,
          metadata: { filename: stored.name, identifier: stored.name },
        };
      },
      // Our endpoint explains with a code, CopilotKit's own checks with a reason.
      onUploadFailed: ({ reason, file, message }) =>
        onFailedRef.current?.({ code: CHECK_CODES[reason] ?? message ?? "", name: file?.name ?? "" }),
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
}

// ---------------------------------------------------------------------------
// Chat
// ---------------------------------------------------------------------------
const STYLES = `
[data-appkit-chat] {
  height: 100%; min-height: 0;
  /* The primary color for text and icons, readable in both color schemes. */
  --appkit-chat-accent: light-dark(var(--mantine-primary-color-5), var(--mantine-primary-color-2));
}
[data-appkit-chat] [data-copilotkit] {
  --background: var(--color-background, var(--mantine-color-body));
  --primary: var(--mantine-primary-color-filled); --primary-foreground: var(--mantine-primary-color-contrast);
}
[data-appkit-chat] button:is([data-variant="subtle"], [data-variant="light"]) { color: var(--appkit-chat-accent); }
/* As wide as the messages (48rem) plus the padding. */
[data-appkit-welcome] {
  display: flex; flex-direction: column; justify-content: flex-end; gap: 1rem;
  width: 100%; max-width: 50rem; height: 100%; margin: 0 auto;
}
[data-appkit-welcome] > :not(:last-child) { padding: 0 1rem; }

/* The messages get the same box as the input, instead of CopilotKit's own. */
[data-appkit-chat] :has(> [data-testid="copilot-scroll-content"]) { padding: 0; }
[data-appkit-chat] [data-testid="copilot-scroll-content"] > div {
  width: 100%; max-width: 50rem; margin: 0 auto; padding: 0 1rem;
}
[data-appkit-input] {
  pointer-events: auto; width: 100%; max-width: 50rem; margin: 0 auto; padding: 0 1rem;
  background: linear-gradient(transparent, var(--background) 1.5rem);
}
[data-appkit-composer] {
  cursor: text; border: 1px solid var(--mantine-color-default-border); border-radius: 1.25rem;
  background: var(--mantine-color-default); box-shadow: 0 4px 20px rgb(0 0 0 / 5%);
  transition: border-color 150ms;
}
[data-appkit-composer]:focus-within { border-color: var(--appkit-chat-accent); }
[data-appkit-composer] textarea { display: block; padding: 1rem 1.25rem 0.5rem; color: inherit; }
[data-appkit-composer] [data-testid="copilot-attachment-queue"] { padding: 0.75rem 0.75rem 0; }
[data-appkit-composer] [data-testid="copilot-attachment-queue"] > div { border-radius: 0.75rem; }
[data-appkit-composer] [data-testid="copilot-send-button"]:disabled {
  background: var(--mantine-primary-color-filled); color: var(--mantine-primary-color-contrast); opacity: 0.4;
}
/* Mantine's placeholder is English and cannot be changed. */
.appkit-model-search::placeholder { color: transparent; }
[data-appkit-disclaimer] {
  padding: 0.25rem 0 0.5rem; text-align: center; font-size: 0.75rem; color: var(--mantine-color-dimmed);
}

[data-appkit-chat] :is([data-testid="copilot-assistant-toolbar"], [data-testid="copilot-user-toolbar"]) {
  margin: 0.25rem 0 0;
}
[data-appkit-chat] [data-testid="copilot-assistant-toolbar"] { margin-left: -6px; }
[data-appkit-chat] :is([data-testid="copilot-assistant-toolbar"], [data-testid="copilot-user-toolbar"]) > div { gap: 2px; }
[data-appkit-chat] :is([data-testid="copilot-assistant-toolbar"], [data-testid="copilot-user-toolbar"]) button {
  width: 28px; height: 28px; min-width: 0; min-height: 0; border-radius: var(--mantine-radius-sm);
  color: var(--mantine-color-dimmed); background: transparent;
}
[data-appkit-chat] :is([data-testid="copilot-assistant-toolbar"], [data-testid="copilot-user-toolbar"]) button:hover {
  color: var(--appkit-chat-accent); background: var(--mantine-primary-color-light);
}
[data-appkit-chat] :is([data-testid="copilot-assistant-toolbar"], [data-testid="copilot-user-toolbar"]) svg {
  width: 16px; height: 16px; stroke-width: 1.75;
}
/* The app's own actions, such as deleting, come last in both toolbars. */
[data-appkit-actions] { order: 1; }
[data-appkit-chat] [data-testid="copilot-user-message"]:focus-within [data-testid="copilot-user-toolbar"] { visibility: visible; }
`;

export function ThreadChat({
  agentId,
  threadId,
  isNew = false,
  canSend = true,
  labels,
  editLabels,
  attachments,
  commands,
  commandLabels,
  commandsLoading = false,
  messageActions,
  allowEdit = false,
  allowRegenerate = false,
  toolLabels,
  toolbar,
  banner,
  welcome,
  onCommand,
  onCommandEdit,
  onCommandCreate,
  onCommandsOpen,
  onMessageAction,
  onUploadFailed,
  onRunStart,
  onRunEnd,
  onNotice,
}) {
  const onCommandRef = useLatest(onCommand);
  const onCommandEditRef = useLatest(onCommandEdit);
  const onCommandCreateRef = useLatest(onCommandCreate);
  const onCommandsOpenRef = useLatest(onCommandsOpen);
  const onRunStartRef = useLatest(onRunStart);
  const onRunEndRef = useLatest(onRunEnd);
  const onNoticeRef = useLatest(onNotice);
  const onMessageActionRef = useLatest(onMessageAction);
  const onUploadFailedRef = useLatest(onUploadFailed);
  const attachmentsConfig = useAttachmentsConfig(attachments, threadId, onUploadFailedRef);
  const context = {
    allowEdit,
    allowRegenerate,
    banner,
    canSend,
    commandLabels,
    commands,
    commandsLoading,
    editLabels,
    isNew,
    labels,
    messageActions,
    onCommand: onCommandRef,
    onCommandCreate: onCommandCreateRef,
    onCommandEdit: onCommandEditRef,
    onCommandsOpen: onCommandsOpenRef,
    onMessageAction: onMessageActionRef,
    toolbar,
    welcome,
  };
  return createElement(
    ChatContext.Provider,
    { value: context },
    createElement("style", null, STYLES),
    createElement(ToolCalls, { labels: toolLabels }),
    createElement(ThreadMemory, { agentId }),
    createElement(
      "div",
      { "data-appkit-chat": true },
      createElement(CopilotChat, {
        throttleMs: REDRAW_MS,
        key: threadId,
        agentId,
        threadId,
        labels,
        attachments: attachmentsConfig,
        chatView: ChatView,
      }),
    ),
    createElement(TurnBridge, {
      agentId,
      threadId,
      onRunStart: onRunStartRef,
      onRunEnd: onRunEndRef,
      onNotice: onNoticeRef,
    }),
  );
}

// Connects the shown thread with Reflex: handlers change it and hear of its runs.
function TurnBridge({ agentId, threadId, onRunStart, onRunEnd, onNotice }) {
  const { agent } = useAgent({ agentId, updates: NO_UPDATES });
  const { copilotkit } = useCopilotKit();

  useEffect(() => {
    if (!agent) return undefined;
    // Showing a stored or a new thread is a run for CopilotKit, too, but one
    // that starts nothing or says that it only restores.
    let ran = false;
    let error = null;
    const subscription = agent.subscribe({
      onRunInitialized: () => {
        ran = false;
        error = null;
        onRunStart.current?.();
      },
      onRunStartedEvent: () => {
        ran = true;
      },
      onRunErrorEvent: ({ event }) => {
        error = { code: event.code ?? "", message: event.message ?? "" };
      },
      onCustomEvent: ({ event }) => {
        if (event.name === "appkit_notice") onNotice.current?.(event.value);
        if (event.name === "appkit_restored") ran = false;
      },
      onRunFinalized: ({ input }) => {
        if (!ran && !error) return;
        onRunEnd.current?.({ thread_id: input?.threadId ?? threadId, code: "", message: "", ...error });
      },
    });
    return () => subscription.unsubscribe();
  }, [agent, threadId, onRunStart, onRunEnd, onNotice]);

  const functions = useMemo(() => {
    if (!agent) return {};
    return {
      removeTurn: (turnId, wholeTurn) => {
        const start = agent.messages.findIndex((m) => m.id === turnId);
        if (start < 0) return;
        const end = turnEnd(agent.messages, start);
        const before = agent.messages.slice(0, wholeTurn ? start : start + 1);
        const kept = [...before, ...agent.messages.slice(end)];
        agent.setMessages(kept);
        // Else the deleted text would show again until the thread is restored.
        rememberThread(threadId, kept);
      },
      retryLast: () => {
        const last = agent.messages.findLastIndex((m) => m.role === "user");
        if (last < 0 || agent.isRunning) return;
        agent.setMessages(agent.messages.slice(0, last + 1));
        copilotkit.runAgent({ agent }).catch((error) => console.error("appkit chat: run failed", error));
      },
    };
  }, [agent, copilotkit, threadId]);
  useBridge(functions);
  return null;
}
