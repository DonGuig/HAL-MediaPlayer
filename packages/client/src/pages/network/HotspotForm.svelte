<script lang="ts">
  import type { Snippet } from "svelte";
  import * as Alert from "$lib/components/ui/alert";
  import * as Dialog from "$lib/components/ui/dialog";
  import { Button } from "$lib/components/ui/button";
  import { Input } from "$lib/components/ui/input";
  import Field from "$lib/components/Field.svelte";
  import Segmented from "$lib/components/Segmented.svelte";
  import LoaderIcon from "@lucide/svelte/icons/loader-circle";
  import EyeIcon from "@lucide/svelte/icons/eye";
  import EyeOffIcon from "@lucide/svelte/icons/eye-off";
  import QrCodeIcon from "@lucide/svelte/icons/qr-code";
  import TriangleAlertIcon from "@lucide/svelte/icons/triangle-alert";
  import { toast } from "svelte-sonner";
  import { player } from "$lib/player.svelte";
  import { api, errorMessage, isConnectionError } from "$lib/api";
  import HotspotJoinInfo from "./HotspotJoinInfo.svelte";
  import { pageUrlAt, type Hotspot, type HotspotBand } from "./wifi";

  // A little above the time the server gives nmcli to start the hotspot (utils/network.py)
  const HOTSPOT_START_TIMEOUT_MS = 30000;
  // Used until the player answers, and when it has no hotspot settings yet
  const DEFAULT_ADDRESS = "192.168.4.1";

  let {
    hotspot,
    running,
    pageThroughWifi,
    settingsButton,
    onchanged,
  }: {
    // The saved settings, null until known
    hotspot: Hotspot | null;
    // The hotspot is on now
    running: boolean;
    // This page reaches the player through Wi-Fi, which starting the hotspot changes
    pageThroughWifi: boolean;
    settingsButton: Snippet;
    onchanged: () => void;
  } = $props();

  let ssid = $state("");
  let password = $state("");
  let band = $state<HotspotBand>("2.4");
  // The fields come from the player once: after that, they are what the user typed
  let loaded = false;
  let showPassword = $state(false);
  let starting = $state(false);
  let showingQr = $state(false);
  let confirming = $state(false);
  let touched = $state({ ssid: false, password: false });

  $effect(() => {
    if (!hotspot || loaded) return;
    ssid = hotspot.SSID;
    password = hotspot.password;
    band = hotspot.band;
    loaded = true;
  });

  const address = $derived(hotspot?.address ?? DEFAULT_ADDRESS);
  const ssidInvalid = $derived(ssid.length < 1 || new TextEncoder().encode(ssid).length > 32);
  // hostapd takes 8 to 63 printable ASCII characters
  const passwordInvalid = $derived(password.length < 8 || password.length > 63 || /[^\x20-\x7e]/.test(password));
  const ssidError = $derived(touched.ssid && ssidInvalid ? "Between 1 and 32 characters" : "");
  const passwordError = $derived(
    touched.password && passwordInvalid ? "8 to 63 characters, without accents or special letters" : "",
  );
  const disabled = $derived(player.overlayActive);
  const edited = $derived(!hotspot || ssid !== hotspot.SSID || password !== hotspot.password || band !== hotspot.band);
  // Nothing to do when it already runs with these settings
  const canStart = $derived(!disabled && !starting && !ssidInvalid && !passwordInvalid && (!running || edited));
  const factoryPassword = $derived(hotspot?.isFactoryPassword && !edited);

  function submit(event: SubmitEvent) {
    event.preventDefault();
    if (pageThroughWifi) confirming = true;
    else start();
  }

  async function start() {
    confirming = false;
    starting = true;
    // Copies: the notice must keep the values sent, whatever is typed next
    const [newSsid, newPassword] = [ssid, password];
    try {
      await api.post("/setHotspot", {
        body: { SSID: newSsid, pass: newPassword, band },
        silent: true,
        timeoutMs: HOTSPOT_START_TIMEOUT_MS,
      });
      toast.success(`Hotspot ${newSsid} is on`);
    } catch (err) {
      if (pageThroughWifi && isConnectionError(err)) {
        // Expected: the page's Wi-Fi went away. Says where the player is now.
        player.offlineNotice = {
          title: `The player is now on its hotspot ${newSsid}`,
          detail: `Join ${newSsid} (password ${newPassword}), then open ${pageUrlAt(address)}.`,
          waiting: false,
        };
      } else {
        toast.error(errorMessage(err));
      }
    }
    starting = false;
    loaded = false;
    onchanged();
  }
</script>

<form class="space-y-4" onsubmit={submit}>
  <div class="grid grid-cols-2 gap-3">
    <Field id="hotspot-ssid" label="Network name (SSID)" error={ssidError}>
      <Input
        id="hotspot-ssid"
        bind:value={ssid}
        {disabled}
        aria-invalid={!!ssidError}
        autocomplete="off"
        onblur={() => (touched.ssid = true)}
      />
    </Field>
    <Field id="hotspot-password" label="Password" error={passwordError}>
      <div class="relative">
        <Input
          id="hotspot-password"
          type={showPassword ? "text" : "password"}
          bind:value={password}
          {disabled}
          aria-invalid={!!passwordError}
          autocomplete="new-password"
          class="pr-8"
          onblur={() => (touched.password = true)}
        />
        <button
          type="button"
          class="absolute inset-y-0 right-0 grid w-8 place-items-center text-muted-foreground hover:text-foreground"
          aria-label={showPassword ? "Hide password" : "Show password"}
          onclick={() => (showPassword = !showPassword)}
        >
          {#if showPassword}<EyeOffIcon class="size-4" />{:else}<EyeIcon class="size-4" />{/if}
        </button>
      </div>
    </Field>
  </div>

  {#if factoryPassword}
    <Alert.Root class="border-amber-500/40">
      <TriangleAlertIcon class="text-amber-600 dark:text-amber-400" />
      <Alert.Title>Factory password</Alert.Title>
      <Alert.Description>Every player starts with this password: change it.</Alert.Description>
    </Alert.Root>
  {/if}

  {#if hotspot?.supports5GHz}
    <div class="space-y-1.5">
      <p class="text-sm text-muted-foreground">Band</p>
      <Segmented
        label="Band"
        options={[
          { value: "2.4", label: "2.4 GHz" },
          { value: "5", label: "5 GHz" },
        ]}
        value={band}
        {disabled}
        onchange={(value) => (band = value)}
      />
      <p class="text-xs text-muted-foreground">
        {band === "2.4" ? "Works with every device, reaches further." : "Faster and less crowded, but some older devices don't see it."}
      </p>
    </div>
  {/if}

  <div class="space-y-1 text-sm">
    <p>Player address on the hotspot: <span class="font-medium tabular-nums">{address}</span></p>
    <p class="text-xs text-muted-foreground">Devices on the hotspot reach only the player: no internet, no wired network.</p>
  </div>

  <div class="flex flex-wrap items-center justify-between gap-3">
    <div class="flex items-center gap-2">
      {@render settingsButton()}
      <Button type="button" variant="outline" disabled={!hotspot} onclick={() => (showingQr = true)}>
        <QrCodeIcon />Show QR code
      </Button>
    </div>
    <Button type="submit" disabled={!canStart}>
      {#if starting}<LoaderIcon class="animate-spin" />{/if}{running ? "Save and restart hotspot" : "Start hotspot"}
    </Button>
  </div>
</form>

<!-- The saved settings: what a phone can join now -->
<Dialog.Root bind:open={showingQr}>
  <Dialog.Content class="sm:max-w-md">
    <Dialog.Header>
      <Dialog.Title>Join the hotspot</Dialog.Title>
    </Dialog.Header>
    {#if hotspot}
      <HotspotJoinInfo ssid={hotspot.SSID} password={hotspot.password} {address} />
    {/if}
  </Dialog.Content>
</Dialog.Root>

<!-- The new settings, to scan before this page loses the player -->
<Dialog.Root bind:open={confirming}>
  <Dialog.Content class="sm:max-w-md">
    <Dialog.Header>
      <Dialog.Title>{running ? "Restart the hotspot?" : "Start the hotspot?"}</Dialog.Title>
      <Dialog.Description>
        This page reaches the player through Wi-Fi and will lose it. To come back, join the hotspot:
      </Dialog.Description>
    </Dialog.Header>
    <HotspotJoinInfo {ssid} {password} {address} />
    <Dialog.Footer>
      <Button variant="outline" onclick={() => (confirming = false)}>Cancel</Button>
      <Button onclick={start}>{running ? "Restart hotspot" : "Start hotspot"}</Button>
    </Dialog.Footer>
  </Dialog.Content>
</Dialog.Root>
