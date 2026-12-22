import "@copilotkit/react-core/v2/styles.css";

import { createElement, Fragment, useEffect, useMemo, useRef, useState } from "react";
import { Badge, Button, Card, Code, Group, Stack, Text } from "@mantine/core";
import {
  CopilotChat as Chat,
  CopilotKitProvider,
  CopilotPopup as Popup,
  CopilotSidebar as Sidebar,
  useAgent,
  useAgentContext,
  useConfigureSuggestions,
  useDefaultRenderTool,
  useFrontendTools,
  useHumanInTheLoop,
  useRenderTool,
} from "@copilotkit/react-core/v2";

import { RestoringThread, SteadyScrollView, ThreadMemory, useIsRestoring } from "./copilotkit_memory.jsx";

export { ThreadPreload } from "./copilotkit_memory.jsx";

/** The chat shows a thread from memory while the server restores it. */
function withMemory(View) {
  return function RememberingChat(props) {
    return createElement(
      Fragment,
      null,
      createElement(ThreadMemory, { agentId: props.agentId }),
      createElement(View, { connectingIndicator: RestoringThread, scrollView: SteadyScrollView, ...props }),
    );
  };
}

export const CopilotChat = withMemory(Chat);
export const CopilotPopup = withMemory(Popup);
export const CopilotSidebar = withMemory(Sidebar);

// ---------------------------------------------------------------------------
// Frontend tool bridge: one pending promise per tool call, settled by Reflex
// through window.__appkitCopilotkit.resolve / reject (see bridge.py).
// ---------------------------------------------------------------------------
const pending = new Map();

function settle(toolCallId, ok, value) {
  const entry = pending.get(toolCallId);
  if (!entry) return false;
  pending.delete(toolCallId);
  clearTimeout(entry.timer);
  entry.cleanup?.();
  if (ok) entry.resolve(value);
  else entry.reject(new Error(String(value)));
  return true;
}

if (typeof window !== "undefined") {
  window.__appkitCopilotkit = {
    resolve: (id, value) => settle(id, true, value),
    reject: (id, error) => settle(id, false, error),
    pendingIds: () => Array.from(pending.keys()),
  };
}

// CopilotKit serializes `parameters` via schema["~standard"].jsonSchema.input()
// first (Standard JSON Schema V1), so a plain JSON Schema needs no zod.
export function standardSchemaFromJson(jsonSchema) {
  const schema = jsonSchema ?? { type: "object", properties: {} };
  return {
    "~standard": {
      version: 1,
      vendor: "appkit",
      validate: (value) => ({ value }),
      jsonSchema: { input: () => schema, output: () => schema },
    },
  };
}

export function useLatest(value) {
  const ref = useRef(value);
  ref.current = value;
  return ref;
}

export function FrontendTools({ tools = [], onToolCall, timeoutMs = 60000 }) {
  const onToolCallRef = useLatest(onToolCall);
  const key = JSON.stringify(tools);

  const reactTools = useMemo(
    () =>
      tools.map((spec) => ({
        name: spec.name,
        description: spec.description,
        parameters: standardSchemaFromJson(spec.parameters),
        followUp: spec.follow_up ?? spec.followUp ?? true,
        handler: (args, context) =>
          new Promise((resolve, reject) => {
            const toolCallId = context?.toolCall?.id ?? `${spec.name}-${Date.now()}`;
            const signal = context?.signal;
            const onAbort = () => settle(toolCallId, false, "Tool call aborted");
            const timer = setTimeout(
              () => settle(toolCallId, false, `No result within ${timeoutMs} ms`),
              timeoutMs,
            );
            signal?.addEventListener("abort", onAbort, { once: true });
            pending.set(toolCallId, {
              resolve,
              reject,
              timer,
              cleanup: () => signal?.removeEventListener("abort", onAbort),
            });
            const dispatch = onToolCallRef.current;
            if (!dispatch) {
              settle(toolCallId, false, `No handler for tool ${spec.name}`);
              return;
            }
            // The deadline lets the Python handler skip calls that already
            // timed out here (events queued during a socket outage arrive late).
            dispatch(toolCallId, spec.name, args ?? {}, Date.now() + timeoutMs);
          }),
      })),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [key, timeoutMs],
  );

  useFrontendTools(reactTools, [reactTools]);
  return null;
}

export function AgentContext({ description, value }) {
  useAgentContext({ description, value });
  return null;
}

export function ChatSuggestions({ suggestions = [], available = "always", agentId }) {
  const key = JSON.stringify([suggestions, available, agentId]);
  const config = useMemo(
    () =>
      suggestions.length === 0
        ? null
        : {
            suggestions: suggestions.map((s) => ({ title: s.title, message: s.message })),
            available,
            consumerAgentId: agentId,
          },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [key],
  );
  useConfigureSuggestions(config, [key]);
  return null;
}

export function DefaultToolRenderer() {
  useDefaultRenderTool();
  return null;
}

// ---------------------------------------------------------------------------
// Agent state and run lifecycle -> Reflex
// ---------------------------------------------------------------------------
const NO_UPDATES = [];

export function AgentStateSync({ agentId, state, onStateChange }) {
  const { agent } = useAgent({ agentId, updates: NO_UPDATES });
  const onStateChangeRef = useLatest(onStateChange);
  // JSON of the state last exchanged in either direction; stops echo loops.
  const lastJson = useRef(null);
  const stateJson = state == null ? null : JSON.stringify(state);

  useEffect(() => {
    if (!agent) return undefined;
    const subscription = agent.subscribe({
      onStateChanged: ({ state: next }) => {
        const json = JSON.stringify(next ?? {});
        if (json === lastJson.current) return;
        lastJson.current = json;
        onStateChangeRef.current?.(next ?? {});
      },
    });
    return () => subscription.unsubscribe();
  }, [agent, onStateChangeRef]);

  // useAgent can hand out a new agent object (e.g. once runtime info loads);
  // the new one has not seen the page state yet, so push it again.
  const syncedAgent = useRef(null);

  useEffect(() => {
    if (!agent || stateJson == null) return;
    if (agent === syncedAgent.current && stateJson === lastJson.current) return;
    syncedAgent.current = agent;
    lastJson.current = stateJson;
    agent.setState(JSON.parse(stateJson));
  }, [agent, stateJson]);

  return null;
}

export function RunEvents({ agentId, onRunStarted, onRunFinished, onRunError }) {
  const { agent } = useAgent({ agentId, updates: NO_UPDATES });
  const handlers = useLatest({ onRunStarted, onRunFinished, onRunError });

  useEffect(() => {
    if (!agent) return undefined;
    const ids = (event, input) => ({
      thread_id: event?.threadId ?? input?.threadId ?? "",
      run_id: event?.runId ?? input?.runId ?? "",
    });
    const subscription = agent.subscribe({
      onRunStartedEvent: ({ event, input }) =>
        handlers.current.onRunStarted?.(ids(event, input)),
      onRunFinishedEvent: ({ event, input, outcome }) =>
        handlers.current.onRunFinished?.({ ...ids(event, input), outcome: outcome ?? "success" }),
      onRunErrorEvent: ({ event, input }) =>
        handlers.current.onRunError?.({
          ...ids(event, input),
          code: event?.code ?? "",
          message: event?.message ?? "",
        }),
      onRunFailed: ({ error, input }) =>
        handlers.current.onRunError?.({
          ...ids(null, input),
          code: "",
          message: error?.message ?? String(error),
        }),
    });
    return () => subscription.unsubscribe();
  }, [agent, handlers]);

  return null;
}

// ---------------------------------------------------------------------------
// Config-driven tool cards (Mantine) for useRenderTool / useHumanInTheLoop
// ---------------------------------------------------------------------------
const STATUS_LABELS = { inProgress: "Preparing", executing: "Running", complete: "Done" };
const STATUS_COLORS = { inProgress: "gray", executing: "blue", complete: "green" };

function pickFields(args, fields) {
  const source = args ?? {};
  const keys = fields ?? Object.keys(source);
  return keys.filter((k) => source[k] !== undefined).map((k) => [k, source[k]]);
}

function formatValue(value) {
  return typeof value === "string" ? value : JSON.stringify(value);
}

export function useRenderedEvent(onRendered, props) {
  const { toolCallId, name, status, args, result } = props;
  const ref = useLatest(onRendered);
  const restoring = useIsRestoring();
  useEffect(() => {
    if (restoring) return;
    ref.current?.({ tool_call_id: toolCallId, name, status, args: args ?? {}, result: result ?? null });
    // Only status transitions are reported, not every streamed argument chunk.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [toolCallId, status]);
}

function FieldList({ args, fields }) {
  const rows = pickFields(args, fields);
  if (rows.length === 0) return null;
  return createElement(
    Stack,
    { gap: 2 },
    rows.map(([k, v]) =>
      createElement(
        Text,
        { key: k, size: "sm" },
        createElement(Text, { span: true, c: "dimmed", size: "sm" }, `${k}: `),
        formatValue(v),
      ),
    ),
  );
}

export function CardShell({ title, status, statusLabels, children }) {
  const labels = { ...STATUS_LABELS, ...(statusLabels ?? {}) };
  return createElement(
    Card,
    { withBorder: true, padding: "sm", radius: "md", my: "xs", "data-tool-status": status },
    createElement(
      Group,
      { justify: "space-between", mb: "xs" },
      createElement(Text, { fw: 600, size: "sm" }, title),
      createElement(Badge, { color: STATUS_COLORS[status] ?? "gray", variant: "light" }, labels[status] ?? status),
    ),
    children,
  );
}

function ToolCard({ spec, onRendered, name, toolCallId, parameters, status, result }) {
  useRenderedEvent(onRendered, { toolCallId, name, status, args: parameters, result });
  return createElement(
    CardShell,
    { title: spec.title ?? name, status, statusLabels: spec.status_labels },
    createElement(FieldList, { args: parameters, fields: spec.arg_fields }),
    spec.show_result !== false && status === "complete" && result != null
      ? createElement(Code, { block: true, mt: "xs" }, formatValue(result))
      : null,
  );
}

function ToolRenderer({ spec, onRendered }) {
  const key = JSON.stringify(spec);
  const config = useMemo(
    () => ({
      name: spec.name,
      parameters: standardSchemaFromJson({ type: "object", properties: {} }),
      render: (props) => createElement(ToolCard, { ...props, spec, onRendered }),
    }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [key],
  );
  useRenderTool(config, [config]);
  return null;
}

export function ToolRenderers({ renderers = [], onToolCallRendered }) {
  const onRenderedRef = useLatest(onToolCallRendered);
  const onRendered = useMemo(() => (payload) => onRenderedRef.current?.(payload), [onRenderedRef]);
  return renderers.map((spec) => createElement(ToolRenderer, { key: spec.name, spec, onRendered }));
}

function HitlCard({ spec, onRendered, name, toolCallId, args, status, result, respond }) {
  useRenderedEvent(onRendered, { toolCallId, name, status, args, result });
  const prompt = spec.message_field ? args?.[spec.message_field] : null;
  const fields =
    spec.arg_fields ?? Object.keys(args ?? {}).filter((k) => k !== spec.message_field);
  const chosen = status === "complete" ? spec.options.find((o) => formatValue(o.value) === result) : null;
  return createElement(
    CardShell,
    { title: spec.title ?? name, status, statusLabels: spec.status_labels },
    prompt != null ? createElement(Text, { size: "sm", mb: "xs" }, formatValue(prompt)) : null,
    createElement(FieldList, { args, fields }),
    status === "complete"
      ? createElement(Text, { size: "sm", mt: "xs", c: "dimmed" }, chosen ? chosen.label : formatValue(result))
      : createElement(
          Group,
          { mt: "sm", gap: "xs" },
          spec.options.map((option) =>
            createElement(
              Button,
              {
                key: option.label,
                size: "xs",
                color: option.color,
                variant: option.variant,
                disabled: status !== "executing" || !respond,
                onClick: () => respond?.(formatValue(option.value)),
              },
              option.label,
            ),
          ),
        ),
  );
}

function HitlTool({ spec, onRendered }) {
  const key = JSON.stringify(spec);
  const tool = useMemo(
    () => ({
      name: spec.name,
      description: spec.description,
      parameters: standardSchemaFromJson(spec.parameters),
      followUp: spec.follow_up ?? true,
      render: (props) => createElement(HitlCard, { ...props, spec, onRendered }),
    }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [key],
  );
  useHumanInTheLoop(tool, [tool]);
  return null;
}

export function HumanInTheLoop({ specs = [], onToolCallRendered }) {
  const onRenderedRef = useLatest(onToolCallRendered);
  const onRendered = useMemo(() => (payload) => onRenderedRef.current?.(payload), [onRenderedRef]);
  return specs.map((spec) => createElement(HitlTool, { key: spec.name, spec, onRendered }));
}

// ---------------------------------------------------------------------------
// Provider
// ---------------------------------------------------------------------------
// A2UI: the Mantine catalog lives in the appkit-a2ui asset, loaded with
// import() (a relative import is not possible across packages).
function useA2uiOptions(loader, catalogJson, loadMaps) {
  const [module, setModule] = useState(null);
  useEffect(() => {
    if (!loader) return undefined;
    let live = true;
    loader()
      .then((m) => live && setModule(m))
      .catch((error) => console.warn("appkit a2ui: cannot load the catalog", error));
    return () => {
      live = false;
    };
  }, [loader]);
  return useMemo(() => {
    if (!module || !catalogJson) return undefined;
    module.injectA2uiTheme();
    return {
      catalog: module.createAppkitCatalog(catalogJson, { loadMaps }),
      loadingComponent: module.A2uiLoading,
      includeSchema: false,
    };
  }, [module, catalogJson]);
}

export function AppkitCopilotKitProvider({
  children,
  runtimeUrl,
  agentId,
  headers,
  credentials = "include",
  properties,
  useSingleEndpoint = false,
  enableInspector = false,
  showIntelligenceIndicator = false,
  a2uiLoader,
  a2uiCatalog,
  a2uiLoadMaps,
  onError,
}) {
  const onErrorRef = useLatest(onError);
  const a2ui = useA2uiOptions(a2uiLoader, a2uiCatalog, a2uiLoadMaps);
  const handleError = useMemo(
    () => (event) => {
      const err = event?.error;
      onErrorRef.current?.({
        code: event?.code ?? "unknown",
        message: err?.message ?? String(err ?? "Unknown error"),
      });
    },
    [],
  );

  return createElement(
    CopilotKitProvider,
    {
      runtimeUrl,
      agentId,
      headers,
      credentials,
      properties,
      useSingleEndpoint,
      enableInspector,
      showIntelligenceIndicator,
      ...(a2ui ? { a2ui } : {}),
      onError: handleError,
    },
    children,
  );
}
