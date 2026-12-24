import { createElement, useState } from "react";
import { Code, Collapse, Group, Loader, Stack, Text, UnstyledButton } from "@mantine/core";
import { useDefaultRenderTool } from "@copilotkit/react-core/v2";
import { ChevronRight, Wrench } from "lucide-react";

const MAX_SHOWN_CHARS = 5000;

function asText(value) {
  let shown = value;
  if (typeof value === "string") {
    try {
      shown = JSON.parse(value);
    } catch {
      // Plain text.
    }
  }
  const text = typeof shown === "string" ? shown : JSON.stringify(shown, null, 2);
  return text.length > MAX_SHOWN_CHARS ? `${text.slice(0, MAX_SHOWN_CHARS)} …` : text;
}

function Details({ label, value }) {
  if (value == null || value === "" || (typeof value === "object" && !Object.keys(value).length)) return null;
  return createElement(
    Stack,
    { gap: 2 },
    createElement(Text, { size: "xs", c: "dimmed" }, label),
    createElement(Code, { block: true, mah: 200, style: { overflow: "auto", whiteSpace: "pre-wrap" } }, asText(value)),
  );
}

function ToolCall({ name, parameters, result, status, labels }) {
  const [open, setOpen] = useState(false);
  const icon = { size: 14, "aria-hidden": true };
  return createElement(
    Stack,
    { gap: 4, my: 4, "data-appkit-tool": name },
    createElement(
      UnstyledButton,
      { onClick: () => setOpen(!open), "aria-expanded": open },
      createElement(
        Group,
        { gap: 6, wrap: "nowrap" },
        status === "complete" ? createElement(Wrench, icon) : createElement(Loader, { size: 14 }),
        createElement(Text, { size: "sm", c: "dimmed", truncate: true }, `${labels?.tool ?? "Tool"}: ${name}`),
        createElement(ChevronRight, { ...icon, style: { transform: open ? "rotate(90deg)" : undefined } }),
      ),
    ),
    createElement(
      Collapse,
      { expanded: open },
      createElement(
        Stack,
        { gap: "xs", pl: 20 },
        createElement(Details, { label: labels?.input ?? "Input", value: parameters }),
        createElement(Details, { label: labels?.result ?? "Result", value: result }),
      ),
    ),
  );
}

// Shows every tool call that has no picture of its own.
export function ToolCalls({ labels }) {
  useDefaultRenderTool({ render: (call) => createElement(ToolCall, { ...call, labels }) }, [labels]);
  return null;
}
