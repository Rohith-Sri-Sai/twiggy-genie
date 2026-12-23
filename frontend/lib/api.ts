export type Profile = {
  email?: string;
  address: string;
  diet: string;
  allergens: string[];
  city: string;
  budget: number;
};
export type Cart = {
  cart_id: string;
  items: {
    dish_id: string;
    name: string;
    quantity: number;
    unit_price: number;
    line_total: number;
  }[];
  total: number;
  budget: number;
  within_budget: boolean;
};
export type Restaurant = {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  rating: number;
  is_open: boolean;
  price_band: number;
  eligible_dish_count: number;
  minimum_eligible_price: number | null;
  estimated_eta_minutes: number | null;
  eta_basis?: string;
};
export type Dish = {
  id: string;
  name: string;
  veg_type: string;
  jain_friendly: boolean;
  allergens: string[];
  price: number;
  prep_minutes: number;
  rating: number;
  eligible?: boolean;
  eligible_for_user?: boolean;
  is_eligible?: boolean;
  ineligibility_reasons?: string[];
  spice_level?: number;
};
export function isDishEligible(dish: Dish): boolean {
  const flags = [dish.eligible_for_user, dish.eligible, dish.is_eligible];
  return !flags.includes(false) && flags.includes(true);
}
export type Menu = {
  restaurant: { id: string; name: string; is_open: boolean };
  dishes: Dish[];
};
export type Order = {
  order_id: string;
  status: string;
  total: number;
  delivery_address?: string;
  items?: Cart["items"];
  created_at?: string;
};
export type Preview = {
  confirmation_id: string;
  items?: Cart["items"];
  total: number;
  delivery_address?: string;
  expires_at?: string;
  additional_confirmation_required: boolean;
  warning?: string;
};
export const money = (value: number) =>
  new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  }).format(value);
export async function api<T>(
  path: string,
  token: string,
  options: RequestInit = {},
): Promise<T> {
  const response = await fetch(`/api${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...options.headers,
    },
  });
  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const data = await response.json();
      detail =
        typeof data.detail === "string"
          ? data.detail
          : data.message || JSON.stringify(data.detail || data);
    } catch {}
    if (response.status === 404 || response.status === 405)
      detail = `This action is not available on the connected backend yet (${response.status}).`;
    throw new Error(detail);
  }
  if (response.status === 204) return undefined as T;
  return response.json();
}
