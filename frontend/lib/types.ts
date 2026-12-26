// Mirrors backend/app/commerce/schemas.py and backend/app/api/schemas.py.

export type Diet = "veg" | "eggetarian" | "jain" | "nonveg";
export type VegType = "veg" | "egg" | "nonveg";

export interface Address {
  id: number;
  label: string;
  line1: string;
  city: string;
  lat: number;
  lng: number;
  is_default: boolean;
}

export interface User {
  id: number;
  email: string;
  name: string;
  diet: Diet;
  allergens: string[];
  default_budget: number | null;
  is_eval: boolean;
  addresses: Address[];
}

export interface TokenOut {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: User;
}

export interface Dish {
  id: string;
  restaurant_id: string;
  name: string;
  veg_type: VegType;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  price: number;
  prep_minutes: number;
  rating: number;
  eta_minutes: number | null;
  safe_for_you: boolean;
  blocked_reasons: string[];
}

export interface Restaurant {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  rating: number;
  price_band: number;
  is_open: boolean;
  open_hours: string;
  distance_km: number | null;
  description: string;
  description_flagged: boolean;
}

export interface RestaurantMatch extends Restaurant {
  fastest_eta_minutes: number | null;
  matching_dishes: Dish[];
}

export interface SearchResult {
  restaurants: RestaurantMatch[];
  total_restaurants: number;
  city: string;
  notes: string[];
}

export interface Menu {
  restaurant: Restaurant;
  dishes: Dish[];
  safe_dish_count: number;
  notes: string[];
}

export interface AddressSnapshot {
  id: number | null;
  label: string;
  line1: string;
  city: string;
}

export interface CartLine {
  dish_id: string;
  name: string;
  price: number;
  quantity: number;
  line_total: number;
  veg_type: VegType;
  spice_level: number;
  allergens: string[];
  safe_for_you: boolean;
  blocked_reasons: string[];
}

export interface CartRestaurant {
  id: string;
  name: string;
  is_open: boolean;
}

export interface Cart {
  restaurant: CartRestaurant | null;
  items: CartLine[];
  item_count: number;
  total: number;
  eta_minutes: number | null;
  delivery_address: AddressSnapshot | null;
  default_budget: number | null;
  over_budget: boolean;
  notes: string[];
}

export interface Preview {
  confirmation_id: string;
  expires_at: string;
  restaurant: CartRestaurant;
  items: CartLine[];
  total: number;
  eta_minutes: number;
  delivery_address: AddressSnapshot;
  default_budget: number | null;
  over_budget: boolean;
  requires_high_value_ack: boolean;
  high_value_threshold: number;
  message: string;
}

export type OrderStatus = "PLACED" | "ACCEPTED" | "PREPARING" | "OUT_FOR_DELIVERY" | "DELIVERED" | "CANCELLED";

export interface Order {
  order_id: number;
  status: OrderStatus;
  restaurant: CartRestaurant;
  items: { dish_id: string; name: string; price: number; quantity: number; line_total?: number }[];
  total: number;
  delivery_address: AddressSnapshot;
  placed_at: string;
  eta_minutes: number;
  estimated_delivery_at: string;
  minutes_remaining: number;
  cancellable: boolean;
  cancelled_at: string | null;
  cancel_reason: string | null;
  timeline: { status: OrderStatus; at: string; reached: boolean }[];
}

// ---- Genie chat --------------------------------------------------------------

export interface Metrics {
  latency_ms: number;
  model: string;
  model_calls: number;
  tool_calls: number;
  input_tokens: number;
  output_tokens: number;
  thinking_tokens: number;
  retries: number;
  est_cost_usd: number | null;
}

export interface ToolCall {
  id: string;
  name: string;
  args: Record<string, unknown>;
  ok?: boolean;
  data?: any; // eslint-disable-line @typescript-eslint/no-explicit-any
  duration_ms?: number;
  blocked?: boolean;
}

export type AgentEvent =
  | { type: "start"; conversation_id: string }
  | { type: "text"; delta: string }
  | ({ type: "tool_call" } & Pick<ToolCall, "id" | "name" | "args">)
  | { type: "tool_result"; id: string; name: string; ok: boolean; data: any; duration_ms: number; blocked: boolean } // eslint-disable-line @typescript-eslint/no-explicit-any
  | { type: "cart"; cart: Cart | null }
  | { type: "preview"; preview: Preview }
  | { type: "order"; order: Order }
  | { type: "done"; metrics: Metrics }
  | { type: "error"; message: string };

export type Part = { kind: "text"; text: string } | { kind: "tool"; tool: ToolCall };

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  parts: Part[];
  metrics?: Metrics;
  error?: string;
  streaming?: boolean;
}

// Stored transcript (backend/app/api/agent.py)
export interface TranscriptEntry {
  role: "user" | "assistant";
  text: string;
  tools?: ToolCall[];
  metrics?: Metrics | null;
  error?: string | null;
}

// ---- group orders and suggestions ----------------------------------------------

export interface GroupOrder {
  status: "open" | "closed" | "cancelled" | "expired";
  host_name: string;
  restaurant_name: string;
  expires_at: string;
  members: {
    id: number; name: string; subtotal: number;
    items: { dish_id: string; name: string; veg_type: VegType; price: number; quantity: number; line_total: number }[];
  }[];
  total: number;
}

export interface HostGroup extends GroupOrder { token: string }

export interface GroupDish {
  id: string; name: string; veg_type: VegType; spice_level: number; allergens: string[];
  price: number; rating: number; allowed: boolean; reason: string | null;
}

export interface Suggestions {
  slot: string;
  weather: { temperature_c: number; kind: "rainy" | "hot" | "cold" | "mild" } | null;
  suggestions: { dish: string; restaurant: string; price: number; eta_minutes: number | null; reason: string; prompt: string }[];
}
