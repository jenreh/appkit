import {
  Fragment,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import {
  Alert,
  Anchor,
  Badge,
  Button,
  Card,
  Checkbox,
  Divider,
  Group,
  Image,
  NumberInput,
  Paper,
  Progress,
  RingProgress,
  SegmentedControl,
  Select,
  SimpleGrid,
  Skeleton,
  Slider,
  Stack,
  Switch,
  Table,
  Tabs,
  Text,
  TextInput,
  Textarea,
  Title,
} from "@mantine/core";
import {
  A2UIProvider,
  A2UIRenderer,
  createCatalog,
  useA2UI, basicCatalog, basicCatalogV1 } from "@copilotkit/a2ui-renderer";
import {
  ActionSchema,
  ChildListSchema,
  ChildSchema,
  DynamicBooleanSchema,
  DynamicNumberSchema,
  DynamicStringSchema,
  DynamicValueSchema,
} from "@a2ui/web_core/v1_0";
import { z } from "zod/v3";
import {
  Activity,
  AlertCircle,
  ArrowDown,
  ArrowRight,
  ArrowUp,
  Battery,
  Bell,
  BookOpen,
  Building,
  Calendar,
  Camera,
  Check,
  ChevronRight,
  Clock,
  Coffee,
  CreditCard,
  DollarSign,
  Download,
  Globe,
  Headphones,
  Heart,
  Home,
  Info,
  Landmark,
  Layers,
  Mail,
  MapPin,
  MessageCircle,
  Music,
  Package,
  Percent,
  Phone,
  Search,
  Settings,
  ShoppingCart,
  Star,
  Tag,
  Target,
  ThumbsUp,
  Train,
  TreePine,
  TrendingDown,
  TrendingUp,
  Truck,
  User,
  Users,
  Utensils,
  Wallet,
  Wifi,
  Zap,
} from "lucide-react";

// ---------------------------------------------------------------------------
// A2UI catalog "appkit mantine": renders the components of
// appkit_a2ui/catalogs/appkit_mantine/catalog.json with Mantine.
//   - the catalog JSON (sent by Python) is the single source of truth; the zod
//     props are derived from it, the renderers below are keyed by name
//   - nothing here renders raw HTML; URLs pass `safeUrl`
//   - charts and the map are loaded the first time a surface uses them
// ---------------------------------------------------------------------------

const ICONS = {
  "activity": Activity, "alert-circle": AlertCircle, "arrow-down": ArrowDown,
  "arrow-right": ArrowRight, "arrow-up": ArrowUp, "battery": Battery,
  "bell": Bell, "book-open": BookOpen, "building": Building,
  "calendar": Calendar, "camera": Camera, "check": Check,
  "chevron-right": ChevronRight, "clock": Clock, "coffee": Coffee,
  "credit-card": CreditCard, "dollar-sign": DollarSign, "download": Download,
  "globe": Globe, "headphones": Headphones, "heart": Heart, "home": Home,
  "info": Info, "landmark": Landmark, "layers": Layers, "mail": Mail,
  "map-pin": MapPin, "message-circle": MessageCircle, "music": Music,
  "package": Package, "percent": Percent, "phone": Phone, "search": Search,
  "settings": Settings, "shopping-cart": ShoppingCart, "star": Star,
  "tag": Tag, "target": Target, "thumbs-up": ThumbsUp, "train": Train,
  "tree-pine": TreePine, "trending-down": TrendingDown,
  "trending-up": TrendingUp, "truck": Truck, "user": User, "users": Users,
  "utensils": Utensils, "wallet": Wallet, "wifi": Wifi, "zap": Zap,
};

const SAFE_URL = /^(https?:\/\/|mailto:|tel:|\/(?!\/))/i;
const safeUrl = (url) => (typeof url === "string" && SAFE_URL.test(url.trim()) ? url.trim() : undefined);
const mantineColor = (color, shade = 6) =>
  !color ? undefined : color === "dimmed" || color.includes(".") ? color : `${color}.${shade}`;
const cssColor = (color) =>
  !color ? "var(--mantine-color-blue-6)" : `var(--mantine-color-${color}-6)`;
const FW = { normal: 400, medium: 500, bold: 700 };

function AIcon({ name, size = 18, color, ...rest }) {
  const Cmp = ICONS[name];
  return Cmp ? <Cmp size={size} color={color ? cssColor(color) : undefined} aria-hidden {...rest} /> : null;
}

const asArray = (value) => (Array.isArray(value) ? value : []);

// Loads a module the first time `use` runs; null until it is there.
function useLazy(loader) {
  const [mod, setMod] = useState(null);
  useEffect(() => {
    let live = true;
    if (loader) {
      loader()
        .then((m) => live && setMod(m))
        .catch((error) => console.warn("a2ui: cannot load module", error));
    }
    return () => {
      live = false;
    };
  }, [loader]);
  return mod;
}

const loadCharts = () =>
  Promise.all([import("@mantine/charts"), import("@mantine/charts/styles.css")]).then(([m]) => m);

const runtime = { loadMaps: null };

// ---------------------------------------------------------------------------
// Renderers (keys must match the component names of the catalog JSON)
// ---------------------------------------------------------------------------

function kids(children, list) {
  return asArray(list).map((item, i) =>
    typeof item === "string" ? (
      <Fragment key={`${item}-${i}`}>{children(item)}</Fragment>
    ) : (
      <Fragment key={`${item.id}-${i}`}>{children(item.id, item.basePath)}</Fragment>
    ),
  );
}

function ChartBox({ title, height, children, Loaded }) {
  const h = height || 280;
  return (
    <Stack gap="xs">
      {title ? <Text fw={600} size="sm">{title}</Text> : null}
      {Loaded ? children(Loaded) : <Skeleton height={h} />}
    </Stack>
  );
}

const seriesOf = (series) =>
  asArray(series).map((s) => ({
    name: s.name,
    label: s.label,
    color: mantineColor(s.color) || "blue.6",
  }));

function MapView({ props }) {
  const maps = useLazy(runtime.loadMaps);
  const ref = useRef(null);
  const markers = asArray(props.markers).filter(
    (m) => m && Number.isFinite(m.lat) && Number.isFinite(m.lng),
  );
  const route = asArray(props.route).filter((p) => p && Number.isFinite(p.lat) && Number.isFinite(p.lng));
  const height = props.height || 360;
  const points = [...markers, ...route];

  const view = useMemo(() => {
    if (props.center) return { center: [props.center.lng, props.center.lat], zoom: props.zoom ?? 11 };
    if (points.length === 0) return { center: [0, 20], zoom: 1 };
    if (points.length === 1) return { center: [points[0].lng, points[0].lat], zoom: props.zoom ?? 13 };
    const lngs = points.map((p) => p.lng);
    const lats = points.map((p) => p.lat);
    return {
      bounds: [
        [Math.min(...lngs), Math.min(...lats)],
        [Math.max(...lngs), Math.max(...lats)],
      ],
    };
  }, [JSON.stringify(points), JSON.stringify(props.center), props.zoom]);

  useEffect(() => {
    const map = ref.current;
    const target = markers.find((m) => m.id === props.selectedId);
    if (!map || !target) return;
    map.resize();
    map.flyTo({ center: [target.lng, target.lat], zoom: Math.max(map.getZoom(), 14), duration: 700 });
  }, [props.selectedId, maps]);

  if (!maps) return <Skeleton height={height} />;
  const { Map, MapMarker, MarkerContent, MarkerPopup, MapRoute } = maps;
  const select = (id) => {
    props.setSelectedId?.(id);
    props.onSelect?.();
  };
  return (
    <div style={{ height, width: "100%", position: "relative" }}>
      <Map ref={ref} {...view} boundsPadding={48}>
        {route.length > 1 ? (
          <MapRoute coordinates={route.map((p) => [p.lng, p.lat])} width={4} />
        ) : null}
        {markers.map((m, i) => {
          const active = m.id === props.selectedId;
          return (
            <MapMarker
              key={m.id ?? i}
              longitude={m.lng}
              latitude={m.lat}
              onClick={() => m.id != null && select(m.id)}
            >
              <MarkerContent>
                <div
                  title={m.label}
                  style={{
                    width: active ? 22 : 16,
                    height: active ? 22 : 16,
                    borderRadius: "50%",
                    background: cssColor(m.color),
                    border: "2px solid white",
                    boxShadow: "0 1px 4px rgba(0,0,0,.45)",
                    cursor: "pointer",
                  }}
                />
              </MarkerContent>
              {m.popup || m.label ? (
                <MarkerPopup>
                  <Text fw={600} size="sm">{m.label}</Text>
                  {m.popup ? <Text size="xs">{m.popup}</Text> : null}
                </MarkerPopup>
              ) : null}
            </MapMarker>
          );
        })}
      </Map>
    </div>
  );
}

function ValidatedTextInput({ props }) {
  const [touched, setTouched] = useState(false);
  const value = props.value ?? "";
  const missing = touched && props.required && String(value).trim() === "";
  return (
    <TextInput
      label={props.label}
      placeholder={props.placeholder}
      description={props.description}
      required={props.required}
      value={value}
      error={props.error || (missing ? "This field is required" : undefined)}
      onBlur={() => setTouched(true)}
      onChange={(e) => props.setValue?.(e.currentTarget.value)}
    />
  );
}

const renderers = {
  Stack: ({ props, children }) => (
    <Stack gap={props.gap || "md"} align={props.align} w="100%" maw={props.maxWidth || undefined} mx={props.maxWidth ? "auto" : undefined}>{kids(children, props.children)}</Stack>
  ),
  Group: ({ props, children }) => (
    <Group gap={props.gap || "md"} justify={props.justify} align={props.align} wrap="wrap">
      {kids(children, props.children)}
    </Group>
  ),
  SimpleGrid: ({ props, children }) => (
    <SimpleGrid cols={{ base: 1, sm: props.cols || 2 }} spacing={props.spacing || "md"}>
      {kids(children, props.children)}
    </SimpleGrid>
  ),
  Card: ({ props, children }) => (
    <Card withBorder padding={props.padding || "md"} radius="md">{props.child ? children(props.child) : null}</Card>
  ),
  Paper: ({ props, children }) => (
    <Paper withBorder={props.withBorder !== false} p={props.padding || "md"} radius="md">
      {props.child ? children(props.child) : null}
    </Paper>
  ),
  Divider: ({ props }) => (
    <Divider label={props.label} orientation={props.orientation || "horizontal"} />
  ),
  Tabs: ({ props, children }) => {
    const tabs = asArray(props.tabs);
    return (
      <Tabs defaultValue={tabs[0]?.child}>
        <Tabs.List>
          {tabs.map((t) => (
            <Tabs.Tab key={t.child} value={t.child}>{t.title}</Tabs.Tab>
          ))}
        </Tabs.List>
        {tabs.map((t) => (
          <Tabs.Panel key={t.child} value={t.child} pt="sm">{children(t.child)}</Tabs.Panel>
        ))}
      </Tabs>
    );
  },
  Title: ({ props }) => <Title order={Math.min(Math.max(props.order || 3, 1), 6)}>{props.text}</Title>,
  Text: ({ props }) => (
    <Text size={props.size || "md"} c={mantineColor(props.color)} fw={FW[props.fw]}>{props.text}</Text>
  ),
  Badge: ({ props }) => (
    <Badge color={props.color} variant={props.variant || "light"}>{props.text}</Badge>
  ),
  Alert: ({ props }) => (
    <Alert color={props.color || "blue"} title={props.title} icon={props.icon ? <AIcon name={props.icon} /> : undefined}>
      {props.text}
    </Alert>
  ),
  Image: ({ props }) => (
    <Image src={safeUrl(props.url)} alt={props.alt || ""} h={props.height} radius={props.radius} fit={props.fit || "cover"} />
  ),
  Anchor: ({ props }) => (
    <Anchor href={safeUrl(props.url)} target="_blank" rel="noopener noreferrer">{props.text}</Anchor>
  ),
  Icon: ({ props }) => <AIcon name={props.name} size={props.size || 20} color={props.color} />,
  Stat: ({ props }) => {
    const color = props.trend === "up" ? "teal" : props.trend === "down" ? "red" : "gray";
    const Trend = props.trend === "up" ? TrendingUp : props.trend === "down" ? TrendingDown : null;
    return (
      <Stack gap={2}>
        <Group gap={6} wrap="nowrap">
          {props.icon ? <AIcon name={props.icon} size={16} /> : null}
          <Text size="xs" c="dimmed" tt="uppercase" fw={600}>{props.label}</Text>
        </Group>
        <Text fz={26} fw={700} lh={1.1}>{props.value}</Text>
        {props.diff ? (
          <Group gap={4} wrap="nowrap">
            {Trend ? <Trend size={14} color={cssColor(color)} aria-hidden /> : null}
            <Text size="xs" c={mantineColor(color)} fw={600}>{props.diff}</Text>
          </Group>
        ) : null}
      </Stack>
    );
  },
  Progress: ({ props }) => (
    <Stack gap={4}>
      {props.label ? <Text size="xs" c="dimmed">{props.label}</Text> : null}
      <Progress value={Number(props.value) || 0} color={props.color} />
    </Stack>
  ),
  RingProgress: ({ props }) => (
    <RingProgress
      size={props.size || 120}
      thickness={10}
      roundCaps
      sections={[{ value: Number(props.value) || 0, color: props.color || "blue" }]}
      label={<Text ta="center" fw={700}>{props.label ?? `${Math.round(Number(props.value) || 0)}%`}</Text>}
    />
  ),
  Button: ({ props }) => (
    <Button variant={props.variant || "filled"} color={props.color} disabled={props.disabled === true} onClick={() => props.action?.()}>
      {props.label}
    </Button>
  ),
  TextInput: ({ props }) => <ValidatedTextInput props={props} />,
  Textarea: ({ props }) => (
    <Textarea
      label={props.label}
      placeholder={props.placeholder}
      minRows={props.rows || 3}
      autosize
      value={props.value ?? ""}
      onChange={(e) => props.setValue?.(e.currentTarget.value)}
    />
  ),
  NumberInput: ({ props }) => (
    <NumberInput
      label={props.label}
      min={props.min}
      max={props.max}
      step={props.step}
      value={props.value ?? ""}
      onChange={(v) => props.setValue?.(v === "" ? 0 : Number(v))}
    />
  ),
  Select: ({ props }) => (
    <Select
      label={props.label}
      placeholder={props.placeholder}
      data={asArray(props.options).map((o) => ({ label: o.label, value: String(o.value) }))}
      value={props.value || null}
      onChange={(v) => props.setValue?.(v ?? "")}
      allowDeselect={false}
    />
  ),
  SegmentedControl: ({ props }) => (
    <SegmentedControl
      fullWidth
      data={asArray(props.options).map((o) => ({ label: o.label, value: String(o.value) }))}
      value={props.value ?? ""}
      onChange={(v) => props.setValue?.(v)}
    />
  ),
  Checkbox: ({ props }) => (
    <Checkbox label={props.label} checked={props.value === true} onChange={(e) => props.setValue?.(e.currentTarget.checked)} />
  ),
  Switch: ({ props }) => (
    <Switch label={props.label} checked={props.value === true} onChange={(e) => props.setValue?.(e.currentTarget.checked)} />
  ),
  Slider: ({ props }) => (
    <Stack gap={4}>
      {props.label ? <Text size="sm" fw={500}>{props.label}</Text> : null}
      <Slider min={props.min ?? 0} max={props.max ?? 100} step={props.step ?? 1} value={Number(props.value) || 0} onChange={(v) => props.setValue?.(v)} />
    </Stack>
  ),
  DateInput: ({ props }) => (
    <TextInput
      type="date"
      label={props.label}
      placeholder={props.placeholder}
      value={props.value ?? ""}
      onChange={(e) => props.setValue?.(e.currentTarget.value)}
    />
  ),
  Table: ({ props }) => {
    const cols = asArray(props.columns);
    const rows = asArray(props.rows);
    return (
      <Table.ScrollContainer minWidth={320}>
        <Table striped highlightOnHover withTableBorder>
          {props.caption ? <Table.Caption>{props.caption}</Table.Caption> : null}
          <Table.Thead>
            <Table.Tr>
              {cols.map((c) => (
                <Table.Th key={c.key} ta={c.align || "left"}>{c.label}</Table.Th>
              ))}
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {rows.map((row, i) => (
              <Table.Tr key={i}>
                {cols.map((c) => (
                  <Table.Td key={c.key} ta={c.align || "left"}>{String(row?.[c.key] ?? "")}</Table.Td>
                ))}
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
    );
  },
  BarChart: ({ props }) => (
    <ChartBox title={props.title} height={props.height} Loaded={useLazy(loadCharts)}>
      {(m) => (
        <m.BarChart
          h={props.height || 280}
          data={asArray(props.data)}
          dataKey={props.xKey}
          series={seriesOf(props.series)}
          type={props.stacked ? "stacked" : "default"}
          orientation={props.orientation === "horizontal" ? "vertical" : "horizontal"}
          withLegend={asArray(props.series).length > 1}
        />
      )}
    </ChartBox>
  ),
  LineChart: ({ props }) => (
    <ChartBox title={props.title} height={props.height} Loaded={useLazy(loadCharts)}>
      {(m) => (
        <m.LineChart
          h={props.height || 280}
          data={asArray(props.data)}
          dataKey={props.xKey}
          series={seriesOf(props.series)}
          curveType={props.curve || "linear"}
          withLegend={asArray(props.series).length > 1}
        />
      )}
    </ChartBox>
  ),
  AreaChart: ({ props }) => (
    <ChartBox title={props.title} height={props.height} Loaded={useLazy(loadCharts)}>
      {(m) => (
        <m.AreaChart
          h={props.height || 280}
          data={asArray(props.data)}
          dataKey={props.xKey}
          series={seriesOf(props.series)}
          type={props.stacked ? "stacked" : "default"}
          withLegend={asArray(props.series).length > 1}
        />
      )}
    </ChartBox>
  ),
  DonutChart: ({ props }) => (
    <ChartBox title={props.title} height={props.height} Loaded={useLazy(loadCharts)}>
      {(m) => (
        <m.DonutChart
          size={props.height || 200}
          data={asArray(props.data).map((d) => ({ ...d, color: mantineColor(d.color) || "blue.6" }))}
          withLabelsLine
          chartLabel={props.label}
          mx="auto"
        />
      )}
    </ChartBox>
  ),
  Map: ({ props }) => <MapView props={props} />,
};

// ---------------------------------------------------------------------------
// zod props from the catalog JSON
// ---------------------------------------------------------------------------
const REFS = {
  DynamicString: DynamicStringSchema,
  DynamicNumber: DynamicNumberSchema,
  DynamicBoolean: DynamicBooleanSchema,
  DynamicValue: DynamicValueSchema,
  ChildList: ChildListSchema,
  Child: ChildSchema,
  Action: ActionSchema,
};

function zodFor(node) {
  if (!node || typeof node !== "object") return z.any();
  if (node.$ref) return REFS[node.$ref.split("/").pop()] ?? z.any();
  if (node.enum) return z.enum(node.enum.map(String));
  switch (node.type) {
    case "string":
      return z.string();
    case "number":
    case "integer":
      return z.number();
    case "boolean":
      return z.boolean();
    case "array":
      return z.array(zodFor(node.items));
    case "object": {
      const required = new Set(node.required || []);
      const shape = {};
      for (const [key, value] of Object.entries(node.properties || {})) {
        shape[key] = required.has(key) ? zodFor(value) : zodFor(value).optional();
      }
      return z.object(shape).passthrough();
    }
    default:
      return z.any();
  }
}

function definitionsFrom(catalogJson) {
  const definitions = {};
  for (const [name, def] of Object.entries(catalogJson.components || {})) {
    const required = new Set(def.required || []);
    const shape = {};
    for (const [key, value] of Object.entries(def.properties || {})) {
      if (key === "component") continue;
      shape[key] = required.has(key) ? zodFor(value) : zodFor(value).optional();
    }
    definitions[name] = { description: def.description, props: z.object(shape).passthrough() };
  }
  return definitions;
}

export function createAppkitCatalog(catalogJson, options = {}) {
  runtime.loadMaps = options.loadMaps ?? runtime.loadMaps;
  const definitions = definitionsFrom(catalogJson);
  const known = {};
  for (const name of Object.keys(definitions)) {
    if (renderers[name]) known[name] = definitions[name];
    else console.warn("a2ui: no renderer for", name);
  }
  // A2UIProvider registers the v0.9 basic catalog beside a v1.0 catalog, so a
  // surface naming the v1.0 basic catalog is "not found". Make that registered
  // instance answer as the v1.0 one.
  if (basicCatalog.id !== basicCatalogV1.id) {
    for (const key of Object.keys(basicCatalogV1)) basicCatalog[key] = basicCatalogV1[key];
  }
  return createCatalog(known, renderers, {
    catalogId: catalogJson.catalogId,
    protocolVersion: "1.0",
  });
}

// ---------------------------------------------------------------------------
// Theme: the basic catalog (`--a2ui-*`) follows Mantine
// ---------------------------------------------------------------------------
let stylesInjected = false;
export function injectA2uiTheme() {
  if (stylesInjected || typeof document === "undefined") return;
  stylesInjected = true;
  const style = document.createElement("style");
  style.dataset.appkit = "a2ui-theme";
  style.textContent = `
.a2ui-surface > * { width: 100%; min-width: 0; }
div[class~="cpk:max-w-3xl"]:has(.a2ui-surface) { max-width: none; }
.a2ui-surface:has([style*="a2ui-shimmer"]) { padding: 16px; border-radius: 16px; border: 1px solid var(--mantine-color-gray-3); background-color: var(--mantine-color-gray-0); background-image: radial-gradient(circle, var(--mantine-color-gray-4) 1px, transparent 1.5px); background-size: 14px 14px; }
[style*="a2ui-shimmer"] { flex: 1 1 0; width: 100%; min-width: 0; min-height: 4.5rem !important; border-radius: 10px !important; border: 1.5px dashed var(--mantine-color-gray-5); background: rgba(255,255,255,.6) !important; animation: a2ui-pulse 1.4s ease-in-out infinite !important; }
@keyframes a2ui-pulse { 0%,100% { opacity: .45 } 50% { opacity: 1 } }
:root {
  --a2ui-primary-color: var(--mantine-primary-color-filled, #228be6);
  --a2ui-color-surface: var(--mantine-color-body, #fff);
  --a2ui-color-on-surface: var(--mantine-color-text, #000);
  --a2ui-color-border: var(--mantine-color-default-border, #ced4da);
  --a2ui-font-family: var(--mantine-font-family, inherit);
}`;
  document.head.appendChild(style);
}

const DOTS = "radial-gradient(circle, var(--mantine-color-gray-4) 1px, transparent 1.5px)";

function Ghost({ h, w = "100%", flex }) {
  return (
    <div
      style={{
        height: h,
        width: w,
        flex,
        borderRadius: 6,
        background: "var(--mantine-color-gray-2)",
        animation: "a2ui-pulse 1.4s ease-in-out infinite",
      }}
    />
  );
}

export function A2uiLoading() {
  return (
    <div
      style={{
        width: "100%",
        boxSizing: "border-box",
        padding: 16,
        borderRadius: 16,
        border: "1px solid var(--mantine-color-gray-3)",
        backgroundColor: "var(--mantine-color-gray-0)",
        backgroundImage: DOTS,
        backgroundSize: "14px 14px",
      }}
    >
      <style>{"@keyframes a2ui-pulse{0%,100%{opacity:.45}50%{opacity:1}}"}</style>
      <div
        style={{
          display: "flex",
          flexDirection: "column",
          gap: 12,
          minHeight: 220,
          padding: 16,
          borderRadius: 10,
          border: "1.5px dashed var(--mantine-color-gray-5)",
          boxSizing: "border-box",
        }}
      >
        <Ghost h={20} w="35%" />
        <div style={{ display: "flex", gap: 12 }}>
          <Ghost h={56} flex={1} />
          <Ghost h={56} flex={1} />
          <Ghost h={56} flex={1} />
          <Ghost h={56} flex={1} />
        </div>
        <div style={{ display: "flex", gap: 12 }}>
          <Ghost h={110} flex={3} />
          <Ghost h={110} flex={2} />
        </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Standalone surface (assistant): messages + actions through a REST endpoint
// ---------------------------------------------------------------------------
function SurfaceBody({ messages, surfaceId, applyRef }) {
  const { processMessages } = useA2UI();
  const done = useRef("");
  applyRef.current = processMessages;
  useEffect(() => {
    if (!messages || done.current === messages) return;
    done.current = messages;
    try {
      processMessages(JSON.parse(messages));
    } catch (error) {
      console.warn("a2ui: invalid messages", error);
    }
  }, [messages, processMessages]);
  return <A2UIRenderer surfaceId={surfaceId} fallback={<A2uiLoading />} />;
}

export function AppkitA2uiSurface({ messages, surfaceId, actionUrl, catalogJson, loadMaps }) {
  injectA2uiTheme();
  const applyRef = useRef(null);
  const catalog = useMemo(
    () => createAppkitCatalog(typeof catalogJson === "string" ? JSON.parse(catalogJson) : catalogJson, { loadMaps }),
    [catalogJson],
  );
  const onAction = useCallback(
    async (message) => {
      const action = message?.userAction;
      if (!action || !actionUrl) return;
      const payload = {
        name: action.name,
        surfaceId: action.surfaceId,
        sourceComponentId: action.sourceComponentId,
        timestamp: action.timestamp,
        context: action.context ?? {},
      };
      try {
        const response = await fetch(actionUrl, {
          method: "POST",
          credentials: "include",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ kind: "action", payload }),
        });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const reply = await response.json();
        if (reply.messages?.length) applyRef.current?.(reply.messages);
      } catch (error) {
        console.warn("a2ui: action failed", error);
      }
    },
    [actionUrl],
  );
  return (
    <A2UIProvider catalog={catalog} onAction={onAction}>
      <SurfaceBody messages={messages} surfaceId={surfaceId} applyRef={applyRef} />
    </A2UIProvider>
  );
}
