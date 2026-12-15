<script lang="ts">
  import { onMount } from "svelte";
  import * as Card from "$lib/components/ui/card";
  import { Button } from "$lib/components/ui/button";
  import ConfirmDialog from "$lib/components/ConfirmDialog.svelte";
  import Segmented from "$lib/components/Segmented.svelte";
  import StatusDot from "$lib/components/StatusDot.svelte";
  import SettingsIcon from "@lucide/svelte/icons/settings";
  import RefreshCwIcon from "@lucide/svelte/icons/refresh-cw";
  import LoaderIcon from "@lucide/svelte/icons/loader-circle";
  import { toast } from "svelte-sonner";
  import { player } from "$lib/player.svelte";
  import { api, errorMessage, isConnectionError } from "$lib/api";
  import WifiJoinForm from "./WifiJoinForm.svelte";
  import HotspotForm from "./HotspotForm.svelte";
  import WifiSettings from "./WifiSettings.svelte";
  import { pageHost, WIFI_SETTLE_MS, type CurrentWifi, type Hotspot, type WifiMode } from "./wifi";

  // What Wi-Fi does now, null until known
  let mode = $state<WifiMode | null>(null);
  let current = $state<CurrentWifi | null>(null);
  let hotspot = $state<Hotspot | null>(null);
  // The panel shown. It follows the player's mode once, then what the user picks:
  // choosing a panel changes nothing until its button is clicked.
  let view = $state<WifiMode>("join");
  let viewLoaded = false;
  let turningOff = $state(false);
  let confirmingOff = $state(false);
  let settingsOpen = $state(false);

  const pageThroughHotspot = $derived(mode === "hotspot" && hotspot !== null && pageHost() === hotspot.address);
  const pageThroughJoinedWifi = $derived(mode === "join" && !!current?.ipAddress && pageHost() === current.ipAddress);
  const pageThroughWifi = $derived(pageThroughHotspot || pageThroughJoinedWifi);

  const status = $derived.by(() => {
    if (mode === "off") return "Off";
    if (mode === "hotspot") {
      return hotspot ? `Hotspot on · ${hotspot.SSID}` : "Hotspot on";
    }
    if (mode === "join") return current?.SSID ? `Connected to ${current.SSID}` : "Not connected";
    return "";
  });

  async function refresh() {
    await Promise.all([
      api.get<{ mode: WifiMode }>("/getWifiMode").then(
        (res) => {
          mode = res.mode;
          if (!viewLoaded) {
            view = res.mode;
            viewLoaded = true;
          }
        },
        () => {},
      ),
      api.get<CurrentWifi>("/getCurrentWifi").then((res) => (current = res), () => {}),
      // Silent: the hotspot form still works without saved settings
      api.get<Hotspot>("/getHotspot", { silent: true }).then((res) => (hotspot = res), () => {}),
    ]);
  }

  // Right away, then again once Wi-Fi has settled (DHCP may hand out the address later)
  function changed() {
    refresh();
    setTimeout(refresh, WIFI_SETTLE_MS);
  }

  async function turnOff() {
    turningOff = true;
    try {
      await api.post("/setWifiOff", { silent: true });
    } catch (err) {
      if (pageThroughWifi && isConnectionError(err)) {
        player.offlineNotice = {
          title: "Wi-Fi is off",
          detail: "Reach the player through its wired connection.",
          waiting: false,
        };
      } else {
        toast.error(errorMessage(err));
      }
    }
    turningOff = false;
    changed();
  }

  onMount(refresh);
</script>

<Card.Root>
  <Card.Header>
    <Card.Title>Wi-Fi</Card.Title>
    <Card.Description class="flex min-w-0 items-center gap-2">
      <StatusDot active={mode === "hotspot" || (mode === "join" && !!current?.SSID)} />
      <span class="truncate">{status}</span>
    </Card.Description>
    <Card.Action>
      <Button variant="ghost" size="icon" aria-label="Refresh Wi-Fi status" onclick={refresh}><RefreshCwIcon /></Button>
    </Card.Action>
  </Card.Header>
  <Card.Content class="space-y-4">
    <Segmented
      label="Wi-Fi mode"
      options={[
        { value: "off", label: "Off" },
        { value: "join", label: "Join a network" },
        { value: "hotspot", label: "Hotspot" },
      ]}
      value={view}
      onchange={(value) => (view = value)}
    />
    <div class="space-y-4 border-t pt-4">
      {#if view === "off"}
        <p class="text-sm text-muted-foreground">
          {mode === "off" ? "Wi-Fi is off." : "Turns Wi-Fi off."} The player is then reachable only through its wired connection.
        </p>
        <div class="flex items-center justify-between gap-3">
          {@render settingsButton()}
          <Button
            variant="outline"
            disabled={player.overlayActive || turningOff || mode === "off"}
            onclick={() => (pageThroughWifi ? (confirmingOff = true) : turnOff())}
          >
            {#if turningOff}<LoaderIcon class="animate-spin" />{/if}Turn Wi-Fi off
          </Button>
        </div>
      {:else if view === "join"}
        <WifiJoinForm {current} {pageThroughHotspot} {settingsButton} onchanged={changed} />
      {:else}
        <HotspotForm {hotspot} running={mode === "hotspot"} {pageThroughWifi} {settingsButton} onchanged={changed} />
      {/if}
    </div>
  </Card.Content>
</Card.Root>

<!-- In the same place in every panel: at the left of its action button -->
{#snippet settingsButton()}
  <Button
    type="button"
    variant="outline"
    size="icon"
    aria-label="Wi-Fi settings"
    title="Wi-Fi settings"
    disabled={player.overlayActive}
    onclick={() => (settingsOpen = true)}
  >
    <SettingsIcon />
  </Button>
{/snippet}

<WifiSettings bind:open={settingsOpen} {pageThroughHotspot} onchanged={changed} />

<ConfirmDialog
  bind:open={confirmingOff}
  title="Turn Wi-Fi off?"
  description="This page reaches the player through Wi-Fi and will lose it. The player stays reachable through its wired connection."
  confirmLabel="Turn Wi-Fi off"
  destructive
  onconfirm={turnOff}
/>
