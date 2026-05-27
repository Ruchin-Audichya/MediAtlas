export type NearbyPharmacy = {
  id: string;
  name: string;
  city: string;
  latitude: number;
  longitude: number;
  rating: number;
  delivery_available: boolean;
  open_time: string;
  close_time: string;
  contact: string;
  pharmacy_type: string;
  delivery_radius: number;
  distance_km: number;
  stock?: number | null;
  availability_status?: string | null;
};

export type ForecastPoint = {
  date: string;
  expected_demand: number;
  lower_bound: number;
  upper_bound: number;
  shortage_risk: number;
};

export type ForecastResponse = {
  medicine: string;
  city: string;
  trend: string;
  points: ForecastPoint[];
};

export type SubstituteCandidate = {
  medicine_name: string;
  active_ingredient: string;
  score: number;
  median_price: number;
  nearby_stock: number;
};

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

let authToken = window.localStorage.getItem("mediatlas_token") ?? "";

export function setAuthToken(token: string) {
  authToken = token;
  window.localStorage.setItem("mediatlas_token", token);
}

async function requestJson<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  headers.set("Accept", "application/json");
  if (authToken) {
    headers.set("Authorization", `Bearer ${authToken}`);
  }
  const response = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (!response.ok) {
    throw new Error(`Request failed: ${response.status}`);
  }
  return response.json() as Promise<T>;
}

async function getJson<T>(path: string): Promise<T> {
  return requestJson<T>(path);
}

export async function register(email: string, password: string) {
  return requestJson<{ id: string; email: string; role: string }>("/api/v1/auth/register", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password, role: "Consumer" })
  });
}

export async function login(email: string, password: string) {
  const response = await requestJson<{
    access_token: string;
    refresh_token: string;
    role: string;
  }>("/api/v1/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password })
  });
  setAuthToken(response.access_token);
  return response;
}

export function getNearbyPharmacies(params: {
  latitude: number;
  longitude: number;
  radiusKm: number;
  medicine: string;
}) {
  const query = new URLSearchParams({
    latitude: String(params.latitude),
    longitude: String(params.longitude),
    radius_km: String(params.radiusKm),
    medicine: params.medicine,
    page_size: "25"
  });
  return getJson<NearbyPharmacy[]>(`/api/v1/pharmacies/nearby?${query.toString()}`);
}

export function getForecast(medicine: string, city: string) {
  const query = new URLSearchParams({ medicine, city, horizon_days: "7" });
  return getJson<ForecastResponse>(`/api/v1/forecast?${query.toString()}`);
}

export function getSubstitutes(medicine: string, latitude: number, longitude: number) {
  const query = new URLSearchParams({
    medicine,
    latitude: String(latitude),
    longitude: String(longitude),
    radius_km: "5"
  });
  return getJson<{ medicine: string; substitutes: SubstituteCandidate[] }>(
    `/api/v1/substitute?${query.toString()}`
  );
}
