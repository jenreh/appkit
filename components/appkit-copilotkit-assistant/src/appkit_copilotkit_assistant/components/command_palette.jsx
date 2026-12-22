import { createElement, useEffect, useMemo, useState } from "react";
import { ActionIcon, Box, Divider, Group, Loader, Paper, ScrollArea, Text, UnstyledButton } from "@mantine/core";
import { Pencil, Plus } from "lucide-react";

// A "/" at the start or after a space opens the palette, so one message can
// use several commands.
const TOKEN = /(^|\s)\/([^\s/]*)$/;

export function commandQuery(text) {
  const match = TOKEN.exec(text ?? "");
  return match ? match[2].toLowerCase() : null;
}

export function withoutCommandToken(text) {
  return text.replace(TOKEN, "$1");
}

export function matchingCommands(commands, query) {
  if (query === null) return [];
  const found = commands.filter((command) => command.label.toLowerCase().startsWith(query));
  return [...found.filter((c) => !c.group), ...found.filter((c) => c.group)];
}

function Row({ command, active, onPick, onEdit, editLabel }) {
  return createElement(
    Group,
    { wrap: "nowrap", gap: "xs", bg: active ? "var(--mantine-primary-color-light)" : undefined, px: "sm", py: 6 },
    createElement(
      UnstyledButton,
      { onClick: onPick, style: { flex: 1, minWidth: 0 }, role: "option", "aria-selected": active },
      createElement(
        Group,
        { wrap: "nowrap", gap: "sm" },
        createElement(Text, { size: "sm", fw: 600, truncate: "end", style: { flexShrink: 0 } }, `/${command.label}`),
        createElement(Text, { size: "xs", c: "dimmed", truncate: "end" }, command.description),
      ),
    ),
    command.editable &&
      createElement(
        ActionIcon,
        { variant: "subtle", color: "gray", size: "sm", "aria-label": editLabel, onClick: onEdit },
        createElement(Pencil, { size: 14 }),
      ),
  );
}

/** The commands for the "/..." at the end of `text`, and the keys that drive them. */
export function useCommandPalette({ text, commands, labels, loading, onPick, onEdit, onCreate, onOpen }) {
  const [index, setIndex] = useState(0);
  const [dismissed, setDismissed] = useState(null);
  const query = commands ? commandQuery(text) : null;
  const open = query !== null && dismissed !== text;
  const items = useMemo(() => (open ? matchingCommands(commands, query) : []), [open, commands, query]);

  useEffect(() => setIndex(0), [query]);
  useEffect(() => {
    if (open) onOpen();
    // Only opening matters, not a new callback.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const onKeyDownCapture = (event) => {
    if (!open || event.nativeEvent.isComposing) return;
    const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
    if (step && items.length) setIndex((index + step + items.length) % items.length);
    else if (event.key === "Escape") setDismissed(text);
    else if ((event.key === "Enter" || event.key === "Tab") && items[index]) onPick(items[index]);
    else return;
    event.preventDefault();
    event.stopPropagation();
  };

  const rows = items.flatMap((command, position) => {
    const row = createElement(Row, {
      key: command.id,
      command,
      active: position === index,
      editLabel: labels?.edit ?? "Edit",
      onPick: () => onPick(command),
      onEdit: () => onEdit(command.id),
    });
    const heads = command.group && command.group !== items[position - 1]?.group;
    return heads
      ? [createElement(Divider, { key: command.group, label: command.group, mx: "sm", my: 4 }), row]
      : [row];
  });

  const menu =
    open &&
    createElement(
      Paper,
      {
        shadow: "md",
        withBorder: true,
        radius: "md",
        py: "xs",
        pos: "absolute",
        bottom: "100%",
        left: 0,
        w: "min(100%, 640px)",
        // CopilotKit lets clicks around its input fall through to the messages.
        style: { zIndex: 1000, pointerEvents: "auto" },
        role: "listbox",
        "data-appkit-commands": true,
        // Keep the focus, and with it the caret, in the composer.
        onMouseDown: (event) => event.preventDefault(),
      },
      createElement(
        UnstyledButton,
        { onClick: onCreate, px: "sm", py: 4 },
        createElement(
          Group,
          { gap: 6 },
          createElement(Plus, { size: 14 }),
          createElement(Text, { size: "xs", fw: 600, c: "dimmed" }, labels?.create ?? "New command..."),
          loading && createElement(Loader, { size: 12 }),
        ),
      ),
      createElement(
        ScrollArea.Autosize,
        { mah: 276, type: "auto", scrollbars: "y" },
        rows.length
          ? rows
          : !loading && createElement(Text, { size: "sm", c: "dimmed", p: "sm" }, labels?.empty ?? "No commands found"),
      ),
    );
  return { menu, onKeyDownCapture };
}

export function CommandArea({ palette, children }) {
  return createElement(Box, { pos: "relative", onKeyDownCapture: palette.onKeyDownCapture }, palette.menu, children);
}
