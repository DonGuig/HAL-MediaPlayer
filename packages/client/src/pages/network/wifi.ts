import { SERVER } from "$lib/api";

export type WifiMode = "off" | "join" | "hotspot";
export type AddressMode = "DHCP" | "Fixed IP";
export type CurrentWifi = { SSID: string; DHCPorFixed: AddressMode; ipAddress: string; netmask: string; gateway: string };
export type HotspotBand = "2.4" | "5";
export type Hotspot = {
  SSID: string;
  password: string;
  band: HotspotBand;
  supports5GHz: boolean;
  address: string;
  isFactoryPassword: boolean;
};

// Time for Wi-Fi to settle after a change, before reading its state again
export const WIFI_SETTLE_MS = 3000;

// The address this page reaches the player at, without the port
export const pageHost = () => SERVER.split(":")[0];

// This page's URL on another address of the player, same port
export function pageUrlAt(address: string) {
  const port = SERVER.split(":")[1];
  return `http://${address}${port ? `:${port}` : ""}`;
}

// The text of a "join this Wi-Fi network" QR code, understood by phone cameras
export function wifiQrText(ssid: string, password: string) {
  const escape = (value: string) => value.replace(/([\\;,:"])/g, "\\$1");
  return `WIFI:T:WPA;S:${escape(ssid)};P:${escape(password)};;`;
}
