import {
  Component,
  Fragment,
  createElement,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import * as core from "@mantine/core";
import {
  useAgent,
  useCopilotChatConfiguration,
  useCopilotKit,
  useRenderTool,
} from "@copilotkit/react-core/v2";

import {
  CardShell,
  standardSchemaFromJson,
  useLatest,
  useRenderedEvent,
} from "./copilotkit_wrapper.jsx";

// ---------------------------------------------------------------------------
// Cards: JSON trees of mn.* components (see cards.py / ui_spec.py) drawn in
// the chat. The tree can come from a model, so only components of the
// catalog libraries are rendered, event props and raw HTML are dropped and
// only safe URLs pass. Named inputs are collected; buttons with a
// data-appkit-action send them (or a fixed text) to the agent.
// ---------------------------------------------------------------------------
const CARD_MARKER = "appkit_card";
const CARD_VERSION = 1;
const MAX_NODES = 1000;
const ACTION_ATTR = "data-appkit-action";

const HTML_TAGS = new Set([
  "div", "span", "p", "strong", "em", "b", "i", "u", "small", "br", "hr",
  "ul", "ol", "li", "code", "pre", "blockquote", "h1", "h2", "h3", "h4",
  "h5", "h6", "table", "thead", "tbody", "tr", "th", "td", "a", "img",
]);
// Library keys of cards stored before the catalog existed.
const LEGACY_LIBRARIES = {
  core: "@mantine/core",
  charts: "@mantine/charts",
  icon: "lucide-react",
};
const FALLBACK_LIBRARIES = { "@mantine/core": core, react: { Fragment } };
const URL_PROPS = new Set(["href", "src", "srcSet", "action", "formAction"]);
const SAFE_URL = /^(?:https?:|mailto:|tel:|\/|#|\.|[^:]*$)/i;
const BLOCKED_PROPS = new Set(["dangerouslySetInnerHTML", "ref", "key", "children", ACTION_ATTR]);

const own = (object, key) => object != null && Object.prototype.hasOwnProperty.call(object, key);

function resolveType(libraries, lib, tag) {
  if (typeof tag !== "string") return null;
  if (lib === "html") return HTML_TAGS.has(tag) ? tag : null;
  const key = libraryKey(lib);
  let current = own(libraries, key) ? libraries[key] : null;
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

function parseJson(value) {
  if (typeof value !== "string") return value;
  try {
    return JSON.parse(value);
  } catch {
    return null;
  }
}

export function nodeAction(node) {
  const action = parseJson(node?.props?.[ACTION_ATTR]);
  if (action?.kind === "submit") return action;
  if (action?.kind === "message" && typeof action.message === "string") return action;
  return null;
}

function cleanProps(props, ctx) {
  const out = {};
  for (const [key, value] of Object.entries(props ?? {})) {
    if (BLOCKED_PROPS.has(key) || /^on[A-Z]/.test(key)) continue;
    if (URL_PROPS.has(key) && !(typeof value === "string" && SAFE_URL.test(value.trim()))) continue;
    if (key === "component" && !(typeof value === "string" && HTML_TAGS.has(value))) continue;
    if (key === "css" || key === "style") {
      out.style = { ...(out.style ?? {}), ...cleanStyle(value) };
      continue;
    }
    out[key] = isNode(value) ? renderNode(value, undefined, ctx) : value;
  }
  if (out.target === "_blank") out.rel = "noopener noreferrer";
  return out;
}

// The value an input's onChange reports: Mantine passes the value itself,
// native-like inputs (TextInput, Checkbox, Switch) pass a change event.
export function eventValue(arg) {
  const target = arg != null && typeof arg === "object" ? arg.target : null;
  if (target != null && typeof target === "object" && "value" in target) {
    return target.type === "checkbox" ? Boolean(target.checked) : target.value;
  }
  return arg;
}

function inputProps(props, ctx) {
  const name = props.name;
  const out = { ...props };
  // Inputs stay uncontrolled so the user can edit them.
  if ("value" in out) {
    if (!("defaultValue" in out)) out.defaultValue = out.value;
    delete out.value;
  }
  if ("checked" in out) {
    if (!("defaultChecked" in out)) out.defaultChecked = out.checked;
    delete out.checked;
  }
  out.onChange = (arg) => ctx.form?.set(name, eventValue(arg));
  if (ctx.form?.errors[name]) out.error = ctx.form.errors[name];
  if (ctx.form?.locked) out.disabled = true;
  return out;
}

function actionProps(props, action, ctx) {
  return {
    ...props,
    type: "button",
    disabled: Boolean(props.disabled || ctx.form?.locked),
    onClick: () => ctx.form?.run(action),
  };
}

export function renderNode(node, key, ctx) {
  if (node == null || typeof node === "boolean") return null;
  if (typeof node === "string" || typeof node === "number") return node;
  if (Array.isArray(node)) return node.map((child, i) => renderNode(child, i, ctx));
  if (!isNode(node) || ctx.budget.left-- <= 0) return null;
  const type = resolveType(ctx.libraries, node.$lib, node.$tag);
  if (type == null) {
    console.warn("appkit card: unsupported component", node.$lib, node.$tag);
    return null;
  }
  const children = Array.isArray(node.children)
    ? node.children.map((child, i) => renderNode(child, i, ctx))
    : [];
  let props = cleanProps(node.props, ctx);
  const action = nodeAction(node);
  if (node.$input === true && typeof node.props?.name === "string") props = inputProps(props, ctx);
  else if (action != null) props = actionProps(props, action, ctx);
  return createElement(type, { ...props, key }, ...children);
}

// The tool result wins when it is a card; else the arguments are the card.
export function cardFrom(result, args) {
  for (const candidate of [parseJson(result), args]) {
    if (candidate?.[CARD_MARKER] === CARD_VERSION && isNode(candidate.tree)) return candidate;
  }
  return null;
}

// ---------------------------------------------------------------------------
// Libraries: loaded with import() the first time a card needs them
// ---------------------------------------------------------------------------
const loadedLibraries = { ...FALLBACK_LIBRARIES };
const pendingLibraries = {};

function libraryKey(lib) {
  return own(LEGACY_LIBRARIES, lib) ? LEGACY_LIBRARIES[lib] : lib;
}

// Library keys a card tree uses (without plain HTML).
export function cardLibraries(tree) {
  const keys = new Set();
  walk(tree, (node) => {
    if (typeof node.$lib === "string" && node.$lib !== "html") keys.add(libraryKey(node.$lib));
  });
  return [...keys].sort();
}

function loadLibrary(loaders, key) {
  if (own(loadedLibraries, key)) return Promise.resolve();
  if (!own(pendingLibraries, key)) {
    const loader = own(loaders, key) ? loaders[key] : null;
    pendingLibraries[key] = (loader ? loader() : Promise.reject(new Error("not in the catalog")))
      .then((module) => {
        loadedLibraries[key] = module;
      })
      .catch((error) => {
        console.warn("appkit card: cannot load library", key, error);
        loadedLibraries[key] = {};
      });
  }
  return pendingLibraries[key];
}

// The loaded libraries once every library of the card is there, else null.
function useCardLibraries(loaders, card) {
  const keys = useMemo(() => (card ? cardLibraries(card.tree) : []), [card]);
  const ready = keys.every((key) => own(loadedLibraries, key));
  const [, setLoads] = useState(0);
  useEffect(() => {
    if (ready) return undefined;
    let active = true;
    Promise.all(keys.map((key) => loadLibrary(loaders, key))).then(() => {
      if (active) setLoads((count) => count + 1);
    });
    return () => {
      active = false;
    };
  }, [loaders, keys, ready]);
  return ready ? loadedLibraries : null;
}

// ---------------------------------------------------------------------------
// Form values and actions
// ---------------------------------------------------------------------------
function walk(node, visit) {
  if (Array.isArray(node)) {
    node.forEach((child) => walk(child, visit));
    return;
  }
  if (!isNode(node)) return;
  visit(node);
  Object.values(node.props ?? {}).forEach((value) => walk(value, visit));
  walk(node.children ?? [], visit);
}

function textOf(value) {
  if (typeof value === "string" || typeof value === "number") return String(value);
  if (Array.isArray(value)) return value.map(textOf).join("");
  if (isNode(value)) return textOf(value.children ?? []);
  return "";
}

// Named inputs (label, default value, required) and actions of a card.
export function cardFields(tree) {
  const fields = [];
  const actions = [];
  walk(tree, (node) => {
    const props = node.props ?? {};
    if (node.$input === true && typeof props.name === "string") {
      const initial = props.defaultValue ?? props.value ?? props.defaultChecked ?? props.checked;
      fields.push({
        name: props.name,
        label: textOf(props.label) || props.name,
        initial: initial === undefined ? null : initial,
        required: props.required === true || props.withAsterisk === true,
      });
    }
    const action = nodeAction(node);
    if (action != null) actions.push(action);
  });
  return { fields, actions };
}

function isEmpty(value) {
  return value == null || value === "" || (Array.isArray(value) && value.length === 0);
}

function formatValue(value) {
  if (value === true) return "yes";
  if (value === false) return "no";
  if (isEmpty(value)) return "(empty)";
  if (Array.isArray(value)) return value.map(formatValue).join(", ");
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

function submitHeading(action, card) {
  return `${action.message || card.summary || "Form"}:`;
}

// The chat message an action sends; its first line identifies the card.
export function actionMessage(action, card, fields, values) {
  if (action.kind === "message") return action.message;
  const lines = fields.map((field) => `- ${field.label}: ${formatValue(values[field.name])}`);
  return [submitHeading(action, card), ...lines].join("\n");
}

function firstLine(text) {
  return typeof text === "string" ? text.split("\n", 1)[0].trim() : "";
}

function messageText(message) {
  const content = message?.content;
  if (typeof content === "string") return content;
  if (Array.isArray(content)) return content.map((part) => part?.text ?? "").join("");
  return "";
}

// Whether a later user message of the thread came from this card's actions.
export function answeredInThread(messages, toolCallId, card, actions) {
  if (!Array.isArray(messages) || !toolCallId) return false;
  const start = messages.findIndex(
    (m) =>
      m?.toolCallId === toolCallId ||
      (Array.isArray(m?.toolCalls) && m.toolCalls.some((call) => call?.id === toolCallId)),
  );
  if (start < 0) return false;
  const heads = new Set(
    actions.map((action) =>
      action.kind === "message" ? firstLine(action.message) : submitHeading(action, card),
    ),
  );
  return messages
    .slice(start + 1)
    .some((m) => m?.role === "user" && heads.has(firstLine(messageText(m))));
}

function randomId() {
  return globalThis.crypto?.randomUUID?.() ?? `card-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function useCardForm(card, toolCallId, agentId) {
  const chat = useCopilotChatConfiguration();
  const { agent } = useAgent({ agentId: agentId || chat?.agentId });
  const { copilotkit } = useCopilotKit();
  const { fields, actions } = useMemo(
    () => (card ? cardFields(card.tree) : { fields: [], actions: [] }),
    [card],
  );
  const changed = useRef({});
  const [errors, setErrors] = useState({});
  const [sent, setSent] = useState(false);
  const answered = useMemo(
    () => (card && actions.length > 0 ? answeredInThread(agent?.messages, toolCallId, card, actions) : false),
    [agent?.messages, toolCallId, card, actions],
  );

  const set = useCallback((name, value) => {
    changed.current[name] = value;
    setErrors((current) => (current[name] ? { ...current, [name]: undefined } : current));
  }, []);

  const run = useCallback(
    async (action) => {
      // A click while the agent still runs would interleave two runs.
      if (!agent || !card || agent.isRunning) return;
      const values = Object.fromEntries(
        fields.map((f) => [f.name, own(changed.current, f.name) ? changed.current[f.name] : f.initial]),
      );
      if (action.kind === "submit") {
        const missing = fields.filter((f) => f.required && isEmpty(values[f.name]));
        if (missing.length > 0) {
          setErrors(Object.fromEntries(missing.map((f) => [f.name, "Required"])));
          return;
        }
      }
      setSent(true);
      agent.addMessage({ id: randomId(), role: "user", content: actionMessage(action, card, fields, values) });
      try {
        await copilotkit.runAgent({ agent });
      } catch (error) {
        console.warn("appkit card: action run failed", error);
      }
    },
    [agent, card, copilotkit, fields],
  );

  return {
    errors,
    locked: sent || answered,
    set,
    run,
    hasActions: actions.length > 0,
  };
}

// ---------------------------------------------------------------------------
// Tool renderer
// ---------------------------------------------------------------------------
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

const preventSubmit = (event) => event.preventDefault();

function CardView({ spec, loaders, agentId, onRendered, name, toolCallId, parameters, status, result }) {
  useRenderedEvent(onRendered, { toolCallId, name, status, args: parameters, result });
  const source = typeof result === "string" ? result : JSON.stringify(result ?? parameters ?? null);
  const card = useMemo(() => cardFrom(result, parameters), [source]); // eslint-disable-line react-hooks/exhaustive-deps
  const libraries = useCardLibraries(loaders, card);
  const form = useCardForm(card, toolCallId, agentId);
  const formState = `${form.locked}|${JSON.stringify(form.errors)}`;
  const content = useMemo(
    () =>
      card && libraries
        ? renderNode(card.tree, undefined, { budget: { left: MAX_NODES }, libraries, form })
        : null,
    [card, libraries, formState], // eslint-disable-line react-hooks/exhaustive-deps
  );
  if (content != null) {
    return createElement(
      core.Box,
      {
        my: "xs",
        "data-tool-status": status,
        "data-appkit-card": name,
        "data-card-locked": form.hasActions ? String(form.locked) : undefined,
        onSubmitCapture: preventSubmit,
      },
      createElement(CardBoundary, { key: source }, content),
    );
  }
  if (status !== "complete" || (card && !libraries)) {
    return createElement(core.Skeleton, { h: 120, radius: "md", my: "xs", "data-tool-status": status });
  }
  return createElement(
    CardShell,
    { title: spec.title ?? name, status, statusLabels: spec.status_labels },
    createElement(core.Text, { size: "sm" }, typeof result === "string" ? result : "No card."),
  );
}

function CardRenderer({ spec, loaders, agentId, onRendered }) {
  const key = JSON.stringify(spec);
  const config = useMemo(
    () => ({
      name: spec.name,
      parameters: standardSchemaFromJson({ type: "object", properties: {} }),
      render: (props) => createElement(CardView, { ...props, spec, loaders, agentId, onRendered }),
    }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [key, loaders, agentId],
  );
  useRenderTool(config, [config]);
  return null;
}

export function CardRenderers({ renderers = [], components, agentId, onToolCallRendered }) {
  const onRenderedRef = useLatest(onToolCallRendered);
  const onRendered = useMemo(() => (payload) => onRenderedRef.current?.(payload), [onRenderedRef]);
  // `components` ({key: () => import(...)}) is a new object on every page
  // render; the loaders never change, so keep the first.
  const loadersRef = useRef(null);
  if (loadersRef.current == null) loadersRef.current = components ?? {};
  const loaders = loadersRef.current;
  return renderers.map((spec) =>
    createElement(CardRenderer, { key: spec.name, spec, loaders, agentId, onRendered }),
  );
}
