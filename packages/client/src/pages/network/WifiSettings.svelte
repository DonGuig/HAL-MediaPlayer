<script lang="ts">
  import { Button } from "$lib/components/ui/button";
  import * as Dialog from "$lib/components/ui/dialog";
  import ConfirmDialog from "$lib/components/ConfirmDialog.svelte";
  import Field from "$lib/components/Field.svelte";
  import Select, { type SelectGroup } from "$lib/components/Select.svelte";
  import LoaderIcon from "@lucide/svelte/icons/loader-circle";
  import { toast } from "svelte-sonner";
  import { api, errorMessage, isConnectionError, send } from "$lib/api";

  // Restarting the hotspot takes a few seconds, twice when the country has to be put back
  const APPLY_TIMEOUT_MS = 30000;

  let {
    open = $bindable(),
    pageThroughHotspot,
    onchanged,
  }: {
    open: boolean;
    // This page reaches the player through its hotspot, which a new country restarts
    pageThroughHotspot: boolean;
    onchanged: () => void;
  } = $props();

  // What the player holds: null until known, country empty when none is set
  let saved = $state<{ country: string; countries: string[] } | null>(null);
  // The choice being edited. Null follows the player's
  let choice = $state<string | null>(null);
  const value = $derived(choice ?? saved?.country ?? "");
  let applying = $state(false);
  let confirmingForget = $state(false);

  const names = new Intl.DisplayNames(["en"], { type: "region" });
  const groups = $derived.by<SelectGroup[]>(() => {
    if (!saved) return [];
    const options = saved.countries
      .map((code) => ({ value: code, label: names.of(code) ?? code }))
      .sort((a, b) => a.label.localeCompare(b.label, "en"));
    return [{ label: null, options: saved.country ? options : [{ value: "", label: "Not set" }, ...options] }];
  });

  async function load(silent = false) {
    try {
      saved = await api.get<{ country: string; countries: string[] }>("/getWifiCountry", { silent });
    } catch {
      // The country stays disabled
    }
  }

  $effect(() => {
    if (!open) return;
    choice = null;
    load();
  });

  async function apply() {
    applying = true;
    const country = value;
    try {
      await api.post("/setWifiCountry", { body: { country }, silent: true, timeoutMs: APPLY_TIMEOUT_MS });
      open = false;
      toast.success(`Wi-Fi country set to ${names.of(country)}`);
    } catch (err) {
      if (pageThroughHotspot && isConnectionError(err)) {
        open = false;
        toast.warning("Lost contact with the player while its hotspot restarted. Join the hotspot again, then check the country.");
      } else {
        toast.error(errorMessage(err));
      }
    }
    await load(true);
    choice = null;
    applying = false;
    onchanged();
  }

  async function forget() {
    if (!(await send("/forgetKnownWifis"))) return;
    open = false;
    onchanged();
  }
</script>

<Dialog.Root bind:open>
  <Dialog.Content class="sm:max-w-md">
    <Dialog.Header>
      <Dialog.Title>Wi-Fi settings</Dialog.Title>
    </Dialog.Header>
    <div class="space-y-1.5">
      <Field id="wifi-country" label="Country">
        <div class="flex gap-2">
          <Select id="wifi-country" {groups} {value} disabled={!saved || applying} onchange={(v) => (choice = v)} />
          <Button disabled={!saved || applying || value === saved.country} onclick={apply}>
            {#if applying}<LoaderIcon class="animate-spin" />{/if}Apply
          </Button>
        </div>
      </Field>
      <p class="text-xs text-muted-foreground">
        Where the player is used: it sets the Wi-Fi channels and power allowed there.
        {#if pageThroughHotspot}
          This page reaches the player through its hotspot, which restarts with the new country. If your device doesn't come
          back by itself, join the hotspot again: its name and password stay the same.
        {/if}
      </p>
    </div>
    <div class="space-y-1.5 border-t pt-4">
      <p class="text-sm text-muted-foreground">Known networks</p>
      <Button variant="outline" onclick={() => (confirmingForget = true)}>Forget known networks</Button>
    </div>
  </Dialog.Content>
</Dialog.Root>

<ConfirmDialog
  bind:open={confirmingForget}
  title="Forget all known Wi-Fi networks?"
  description="Wi-Fi will be turned off. The hotspot settings are kept."
  confirmLabel="Forget"
  destructive
  onconfirm={forget}
/>
