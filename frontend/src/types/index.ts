
export interface ApiHealthResponse {
  status: string;
  service: string;
  message?: string;
  version?: string;
}

export interface DatabaseHealthResponse {
  status: string;
  database: string;
  message: string;
}

export interface AuthenticatedUser {
  id: string;
  email: string | null;
  role: string;
}

export interface AuthResponse {
  status: string;
  authenticated: boolean;
  user: AuthenticatedUser;
}