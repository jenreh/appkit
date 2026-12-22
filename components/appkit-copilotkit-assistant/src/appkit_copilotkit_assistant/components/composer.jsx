import { createContext, createElement, useContext, useMemo } from "react";
import { ActionIcon, Box, Group, Tooltip } from "@mantine/core";
import { CopilotChatAttachmentQueue, CopilotChatInput } from "@copilotkit/react-core/v2";
import { ArrowUp, Plus } from "lucide-react";
import { ChatContext, useBridge, useLatest } from "./chat_context.jsx";
import { CommandArea, useCommandPalette, withoutCommandToken } from "./command_palette.jsx";

/** The files to send, which CopilotKit would draw above the composer. */
export const QueueContext = createContext({});

function SendButton({ children, ...props }) {
  return createElement(
    ActionIcon,
    { size: 34, radius: "md", "data-testid": "copilot-send-button", ...props },
    children ?? createElement(ArrowUp, { size: 18 }),
  );
}

function AddFileButton({ label, onClick }) {
  return createElement(
    Tooltip,
    { label },
    createElement(
      ActionIcon,
      { variant: "subtle", size: 34, radius: "md", "aria-label": label, onClick },
      createElement(Plus, { size: 20 }),
    ),
  );
}

function focusText(event) {
  if (!event.target.closest("button, a, textarea")) event.currentTarget.querySelector("textarea")?.focus();
}

// On a phone the focus would open the keyboard over the messages.
const autoFocus = typeof window !== "undefined" && window.matchMedia("(pointer: fine)").matches;

/** Files, text and buttons in one frame; the app's toolbar below it. */
export function ChatInput(props) {
  const {
    banner,
    commands,
    commandLabels,
    commandsLoading,
    labels,
    onCommand,
    onCommandEdit,
    onCommandCreate,
    onCommandsOpen,
    toolbar,
  } = useContext(ChatContext);
  const { attachments, onRemoveAttachment } = useContext(QueueContext);
  const { onAddFile, keyboardHeight = 0 } = props;
  const text = props.value ?? "";
  const textRef = useLatest(text);
  const onChangeRef = useLatest(props.onChange);

  useBridge(
    useMemo(
      () => ({
        setInput: (value) => onChangeRef.current?.(value),
        insertText: (value) => {
          const before = textRef.current;
          onChangeRef.current?.(before && !/\s$/.test(before) ? `${before} ${value}` : before + value);
        },
      }),
      [onChangeRef, textRef],
    ),
  );

  const palette = useCommandPalette({
    text,
    commands,
    labels: commandLabels,
    loading: commandsLoading,
    onPick: (command) => {
      onChangeRef.current?.(withoutCommandToken(text));
      onCommand.current?.(command.id);
    },
    onEdit: (id) => onCommandEdit.current?.(id),
    onCreate: () => onCommandCreate.current?.(),
    onOpen: () => onCommandsOpen.current?.(),
  });

  const frame = ({ textArea, sendButton }) =>
    createElement(
      Box,
      { "data-appkit-composer": true, onClick: focusText },
      attachments?.length > 0 && createElement(CopilotChatAttachmentQueue, { attachments, onRemoveAttachment }),
      textArea,
      createElement(
        Group,
        { justify: "space-between", wrap: "nowrap", p: "xs", pt: 0 },
        onAddFile
          ? createElement(AddFileButton, { label: labels?.chatInputToolbarAddButtonLabel, onClick: onAddFile })
          : createElement("span"),
        sendButton,
      ),
    );

  return createElement(
    "div",
    {
      "data-appkit-input": true,
      // Keeps the composer above the on-screen keyboard of a phone.
      style: keyboardHeight > 0 ? { transform: `translateY(-${keyboardHeight}px)` } : undefined,
    },
    banner,
    createElement(
      CommandArea,
      { palette },
      // CopilotKit has a "/" menu of its own as soon as it knows a tool or can
      // add files, so it must not see either.
      createElement(
        CopilotChatInput,
        { ...props, autoFocus, onAddFile: undefined, toolsMenu: undefined, sendButton: SendButton },
        frame,
      ),
    ),
    toolbar,
    createElement("div", { "data-appkit-disclaimer": true }, labels?.chatDisclaimerText),
  );
}
Object.assign(ChatInput, CopilotChatInput);
