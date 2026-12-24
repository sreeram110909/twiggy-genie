export type Session = {
  account_kind: "demo" | "registered";
  session_marker: string;
  server_time: string;
  expires_at: string;
  chat_available: boolean;
  live_inference_allowed: boolean;
  remaining_inference_turns: number;
  next_eligible_at: string | null;
  inference_status:
    "restricted" | "available" | "exhausted" | "limited" | "unavailable";
  can_manage_mcp_tokens: boolean;
};
export type Address = {
  label: string;
  address_text: string;
  city: string;
  latitude: string;
  longitude: string;
  id?: string;
  is_default?: boolean;
};
export type Preferences = { diet: string; allergens: string[]; budget: string };
export type Profile = Preferences & {
  taste: { likes: string; dislikes: string; spice: string };
  username: string;
  profile_version: number;
  addresses: Address[];
};
export type Limits = {
  diet: string;
  exclude_allergens: string[];
  max_total: string;
  strict_total: boolean;
  max_eta_minutes: number | null;
};
export type Dish = {
  dish_id: string;
  name: string;
  veg_type: string;
  jain_friendly: boolean;
  allergens: string[];
  spice_level: number;
  unit_price: string;
  rating: string;
  prep_minutes: number;
  eta_minutes: number;
};
export type Offer = Dish & {
  basket_total: string;
  basket_eta_minutes: number;
  issue?: string | null;
};
export type Choice = Offer & {
  restaurant_id: string;
  restaurant: string;
  restaurant_rating?: string;
};
export type Restaurant = {
  restaurant_id: string;
  name: string;
  city: string;
  cuisine: string;
  rating: string;
  is_open: boolean;
  open_hours: string;
};
export type Menu = Restaurant & { dishes: Offer[] };
export type Discovery = {
  status: string;
  restaurants?: Menu[];
  limits?: Limits;
  version?: number;
};
export type Line = Dish & { quantity: number; line_total: string };
export type Issue = {
  status: string;
  attempted_total?: string;
  minimum_reduction?: string;
  limit?: string;
  strict_total?: boolean;
};
export type Cart = {
  version: number;
  restaurant: Restaurant | null;
  items: Line[];
  total: string;
  eta_minutes: number;
  limits: Limits;
  destination: { city: string; estimated: boolean };
  issues: Issue[];
};
export type Preview = {
  cart: Cart;
  expires_at: string;
  estimated_arrival: string;
  high_value: boolean;
};
export type Order = {
  order_id: string;
  order_status: string;
  restaurant_id: string;
  restaurant?: string;
  placed_at: string;
  total: string;
  items: Line[];
  can_cancel: boolean;
  cancel_before: string;
  eta_minutes: number;
};
export type Conversation = {
  revision: number;
  state: string;
  messages: (
    | { role: "assistant"; text: string; revision?: number }
    | { role: "user"; action: string; revision?: number }
  )[];
  options: Choice[];
  alternatives: boolean;
  offer_notice: string | null;
  question: string | null;
  decision_id: string | null;
  decision_kind: string | null;
  quantity: number | null;
  replace_dish_id: string | null;
  proposed_limits: Partial<Limits> | null;
  preview: Preview | null;
  limits: Partial<Limits>;
  filters: { min_spice?: number; max_spice?: number };
  order_id: string | null;
  processing: boolean;
  recovery_required: boolean;
  recovery_kind: string | null;
};
export type Snapshot = {
  conversation: Conversation;
  cart: Cart;
  order: Order | null;
  effective_limits: Limits;
  receipt_status?: string;
  matched_order_id?: string;
};
export type Bound = {
  max_total?: number;
  max_eta_minutes?: number;
  strict_total?: boolean;
  diet?: string;
  exclude_allergens?: string[];
};
export type Edit = Bound & {
  operation: "add" | "remove" | "set" | "replace" | "switch";
  dish_id: string;
  quantity?: number;
  replace_dish_id?: string;
  expected_version: number;
};
export type Input =
  | { message: string }
  | { basket_edit: Edit }
  | {
      action: "approve" | "select" | "decline" | "retry";
      decision_id: string;
      option?: number;
    };
