import "@mantine/charts/styles.css";

import { Component, Fragment, createElement, useMemo } from "react";
import * as core from "@mantine/core";
import * as charts from "@mantine/charts";
import * as icons from "lucide-react";
import { useRenderTool } from "@copilotkit/react-core/v2";

import {
  CardShell,
  standardSchemaFromJson,
  useLatest,
  useRenderedEvent,
} from "./copilotkit_wrapper.jsx";

// ---------------------------------------------------------------------------
// Cards: JSON trees of Mantine components (see cards.py) drawn in the chat.
// The tree can come from a model, so only allowlisted components and props
// are rendered: no event handlers, no raw HTML, only safe URLs.
// ---------------------------------------------------------------------------
const CARD_MARKER = "appkit_card";
const CARD_VERSION = 1;
const MAX_NODES = 1000;

const HTML_TAGS = new Set([
  "div", "span", "p", "strong", "em", "b", "i", "u", "small", "br", "hr",
  "ul", "ol", "li", "code", "pre", "blockquote", "h1", "h2", "h3", "h4",
  "h5", "h6", "table", "thead", "tbody", "tr", "th", "td", "a", "img",
]);
const LIBRARIES = { core, charts, icon: icons, react: { Fragment } };
const URL_PROPS = new Set(["href", "src", "srcSet", "action", "formAction"]);
const SAFE_URL = /^(?:https?:|mailto:|tel:|\/|#|\.|[^:]*$)/i;
const BLOCKED_PROPS = new Set(["dangerouslySetInnerHTML", "ref", "key", "children"]);

const own = (object, key) => object != null && Object.prototype.hasOwnProperty.call(object, key);

function resolveType(lib, tag) {
  if (typeof tag !== "string") return null;
  if (lib === "html") return HTML_TAGS.has(tag) ? tag : null;
  let current = own(LIBRARIES, lib) ? LIBRARIES[lib] : null;
  for (const part of tag.split(".")) {
    current = own(current, part) ? current[part] : null;
  }
  const isComponent =
    typeof current === "function" || (typeof current === "object" && current?.$$typeof != null);
  return isComponent ? current : null;
}

function isNode(value) {
  return value != null && typeof value === "object" && typeof value.$tag === "string";
}

// Inline styles only: nested selectors ("&:hover") need emotion, not a style prop.
function cleanStyle(style) {
  if (style == null || typeof style !== "object") return {};
  return Object.fromEntries(
    Object.entries(style).filter(
      ([k, v]) => !k.startsWith("&") && !k.startsWith(":") && (typeof v === "string" || typeof v === "number"),
    ),
  );
}

function cleanProps(props, budget) {
  const out = {};
  for (const [key, value] of Object.entries(props ?? {})) {
    if (BLOCKED_PROPS.has(key) || /^on[A-Z]/.test(key)) continue;
    if (URL_PROPS.has(key) && !(typeof value === "string" && SAFE_URL.test(value.trim()))) continue;
    if (key === "component" && !(typeof value === "string" && HTML_TAGS.has(value))) continue;
    if (key === "css" || key === "style") {
      out.style = { ...(out.style ?? {}), ...cleanStyle(value) };
      continue;
    }
    out[key] = isNode(value) ? renderNode(value, undefined, budget) : value;
  }
  if (out.target === "_blank") out.rel = "noopener noreferrer";
  return out;
}

export function renderNode(node, key, budget) {
  if (node == null || typeof node === "boolean") return null;
  if (typeof node === "string" || typeof node === "number") return node;
  if (Array.isArray(node)) return node.map((child, i) => renderNode(child, i, budget));
  if (!isNode(node) || budget.left-- <= 0) return null;
  const type = resolveType(node.$lib, node.$tag);
  if (type == null) {
    console.warn("appkit card: unsupported component", node.$lib, node.$tag);
    return null;
  }
  const children = Array.isArray(node.children)
    ? node.children.map((child, i) => renderNode(child, i, budget))
    : [];
  return createElement(type, { ...cleanProps(node.props, budget), key }, ...children);
}

function parseJson(value) {
  if (typeof value !== "string") return value;
  try {
    return JSON.parse(value);
  } catch {
    return null;
  }
}

// The tool result wins when it is a card; else the arguments are the card.
export function cardFrom(result, args) {
  for (const candidate of [parseJson(result), args]) {
    if (candidate?.[CARD_MARKER] === CARD_VERSION && isNode(candidate.tree)) return candidate;
  }
  return null;
}

class CardBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { failed: false };
  }

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch(error) {
    console.warn("appkit card failed to render", error);
  }

  render() {
    if (this.state.failed) {
      return createElement(core.Text, { size: "sm", c: "dimmed" }, "This card could not be shown.");
    }
    return this.props.children;
  }
}

function CardView({ spec, onRendered, name, toolCallId, parameters, status, result }) {
  useRenderedEvent(onRendered, { toolCallId, name, status, args: parameters, result });
  const source = typeof result === "string" ? result : JSON.stringify(result ?? parameters ?? null);
  const card = useMemo(() => cardFrom(result, parameters), [source]); // eslint-disable-line react-hooks/exhaustive-deps
  const content = useMemo(
    () => (card ? renderNode(card.tree, undefined, { left: MAX_NODES }) : null),
    [card],
  );
  if (content != null) {
    return createElement(
      core.Box,
      { my: "xs", "data-tool-status": status, "data-appkit-card": name },
      createElement(CardBoundary, { key: source }, content),
    );
  }
  if (status !== "complete") {
    return createElement(core.Skeleton, { h: 120, radius: "md", my: "xs", "data-tool-status": status });
  }
  return createElement(
    CardShell,
    { title: spec.title ?? name, status, statusLabels: spec.status_labels },
    createElement(core.Text, { size: "sm" }, typeof result === "string" ? result : "No card."),
  );
}

function CardRenderer({ spec, onRendered }) {
  const key = JSON.stringify(spec);
  const config = useMemo(
    () => ({
      name: spec.name,
      parameters: standardSchemaFromJson({ type: "object", properties: {} }),
      render: (props) => createElement(CardView, { ...props, spec, onRendered }),
    }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [key],
  );
  useRenderTool(config, [config]);
  return null;
}

export function CardRenderers({ renderers = [], onToolCallRendered }) {
  const onRenderedRef = useLatest(onToolCallRendered);
  const onRendered = useMemo(() => (payload) => onRenderedRef.current?.(payload), [onRenderedRef]);
  return renderers.map((spec) => createElement(CardRenderer, { key: spec.name, spec, onRendered }));
}
