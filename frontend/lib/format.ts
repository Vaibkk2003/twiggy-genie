export const rupees = (n: number) => "₹" + Math.round(n).toLocaleString("en-IN");

export const DIETS = [
  { value: "veg", label: "Vegetarian" },
  { value: "eggetarian", label: "Eggetarian" },
  { value: "jain", label: "Jain" },
  { value: "nonveg", label: "Non-veg" },
] as const;

export const dietLabel = (d: string) => DIETS.find((x) => x.value === d)?.label ?? d;

// The dataset's allergen vocabulary (docs/DATASET.md)
export const ALLERGENS = ["dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"] as const;
export const allergenLabel = (a: string) => (a === "tree_nut" ? "tree nut" : a);

export const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"] as const;

export const STATUS_LABEL: Record<string, string> = {
  PLACED: "Placed",
  ACCEPTED: "Accepted",
  PREPARING: "Preparing",
  OUT_FOR_DELIVERY: "On the way",
  DELIVERED: "Delivered",
  CANCELLED: "Cancelled",
};

export const TOOL_LABEL: Record<string, string> = {
  search_restaurants: "Searching restaurants",
  get_menu: "Reading the menu",
  add_to_cart: "Updating cart",
  view_cart: "Checking cart",
  preview_order: "Preparing order preview",
  place_order: "Placing order",
  track_order: "Tracking order",
  cancel_order: "Cancelling order",
};

export function timeOf(iso: string) {
  return new Date(iso).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" });
}

export function uid() {
  return Math.random().toString(36).slice(2, 10);
}
