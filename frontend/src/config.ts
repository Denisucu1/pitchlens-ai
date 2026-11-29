const envApiUrl = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, "");

export const API_BASE_URL = envApiUrl || "";

export function getWsUrl(): string {
  if (envApiUrl) {
    const wsBase = envApiUrl.replace(/^http/, "ws");
    return `${wsBase}/ws/live`;
  }
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//${window.location.host}/ws/live`;
}
