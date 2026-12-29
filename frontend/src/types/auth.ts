export type UserRole = "admin" | "user";
export type UserStatus = "active" | "disabled";
export type RegistrationMode = "invite" | "open" | "closed";
export type SignupSource = "admin" | "invite" | "open";

export interface CentralUserView {
  id: string;
  username: string;
  displayName: string;
  role: UserRole;
  status: UserStatus;
  mustChangePassword: boolean;
  signupSource: SignupSource;
  createdAt: string;
  lastLoginAt: string | null;
}

export interface CentralAuthConfig {
  initialized: boolean;
  registrationMode: RegistrationMode;
  setupAllowed: boolean;
}

export interface CentralSessionView {
  token: string;
  csrfToken: string;
  expiresAt: string;
  user: CentralUserView;
}

export interface LocalAuthStatus {
  appMode: "personal" | "client";
  authenticated: boolean;
  user: CentralUserView | null;
  initialized: boolean;
  registrationMode: RegistrationMode;
  setupAllowed: boolean;
  centralUrl: string;
  centralAvailable: boolean;
  clientVersion: string;
  minClientVersion: string;
  clientSupported: boolean;
  upgradeMessage: string;
  autoLoginAvailable?: boolean;
}