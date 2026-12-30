import { createClient } from "@/lib/supabase/client";

import type {
  ApiHealthResponse,
  DatabaseHealthResponse,
  AuthResponse,
} from "@/types";

const API_URL =
  process.env.NEXT_PUBLIC_API_URL ||
  "http://127.0.0.1:8000/api/v1";

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);

    this.name = "ApiError";
    this.status = status;
  }
}

export async function request<T>(
  endpoint: string,
  options: RequestInit = {},
  authenticated = false
): Promise<T> {
  const headers = new Headers(options.headers);

  headers.set("Accept", "application/json");

  if (options.body) {
    headers.set("Content-Type", "application/json");
  }

  if (authenticated) {
    const supabase = createClient();

    const {
      data: { session },
      error,
    } = await supabase.auth.getSession();

    if (error || !session?.access_token) {
      throw new ApiError(
        "Authentication is required.",
        401
      );
    }

    headers.set(
      "Authorization",
      `Bearer ${session.access_token}`
    );
  }

  let response: Response;

  try {
    response = await fetch(
      `${API_URL.replace(/\/$/, "")}${endpoint}`,
      {
        ...options,
        headers,
        cache: "no-store",
        signal:
          options.signal ??
          AbortSignal.timeout(15000),
      }
    );
  } catch {
    throw new ApiError(
      "Unable to connect to the backend API.",
      503
    );
  }

  if (!response.ok) {
    const data = await response.json().catch(() => null);

    const message =
      typeof data?.detail === "string"
        ? data.detail
        : `API request failed (${response.status})`;

    throw new ApiError(message, response.status);
  }

  return response.json() as Promise<T>;
}

export function getApiHealth() {
  return request<ApiHealthResponse>("/health");
}

export function getDatabaseHealth() {
  return request<DatabaseHealthResponse>(
    "/health/database"
  );
}

export function getCurrentUser() {
  return request<AuthResponse>(
    "/auth/me",
    {},
    true
  );
}
