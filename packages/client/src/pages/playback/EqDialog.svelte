<script lang="ts">
  import * as Alert from "$lib/components/ui/alert";
  import * as Dialog from "$lib/components/ui/dialog";
  import { Button } from "$lib/components/ui/button";
  import { Label } from "$lib/components/ui/label";
  import { Switch } from "$lib/components/ui/switch";
  import Segmented from "$lib/components/Segmented.svelte";
  import PlusIcon from "@lucide/svelte/icons/plus";
  import Trash2Icon from "@lucide/svelte/icons/trash-2";
  import TriangleAlertIcon from "@lucide/svelte/icons/triangle-alert";
  import { eq } from "$lib/eq.svelte";
  import {
    clamp,
    formatDb,
    newBand,
    peakResponse,
    DEFAULT_Q,
    FREQ_RANGE,
    GAIN_RANGE,
    MAX_BANDS,
    PREAMP_RANGE,
    Q_RANGE,
    type Band,
    type BandType,
  } from "$lib/eq";
  import EqGraph from "./EqGraph.svelte";
  import EqNumber from "./EqNumber.svelte";

  let { open = $bindable(false) }: { open?: boolean } = $props();

  const types: { value: BandType; label: string }[] = [
    { value: "bell", label: "Bell" },
    { value: "highpass", label: "High pass" },
    { value: "lowpass", label: "Low pass" },
  ];

  let active = $state<number | null>(null);
  let confirmingReset = $state(false);

  const disabled = $derived(!eq.available);
  const peak = $derived(peakResponse(eq.bands));
  // Rounded down to 0.1 dB, except for a difference too small to matter
  const safePreamp = $derived(clamp(Math.floor(-peak * 10 + 0.05) / 10, PREAMP_RANGE));
  const canClip = $derived(eq.enabled && peak + eq.preamp > 0.05);

  function update(band: Band, change: Partial<Band>) {
    Object.assign(band, change);
    eq.apply();
  }

  function add() {
    eq.bands.push(newBand(eq.bands));
    active = eq.bands.length - 1;
    eq.apply();
  }

  function remove(index: number) {
    eq.bands.splice(index, 1);
    active = null;
    eq.apply();
  }

  function setPreamp(value: number) {
    eq.preamp = value;
    eq.apply();
  }

  function reset() {
    eq.bands = [];
    eq.preamp = 0;
    active = null;
    confirmingReset = false;
    eq.apply();
  }
</script>

<Dialog.Root bind:open onOpenChange={() => (confirmingReset = false)}>
  <Dialog.Content class="max-h-[calc(100dvh-2rem)] overflow-y-auto sm:max-w-3xl">
    <Dialog.Header>
      <Dialog.Title>Equalizer</Dialog.Title>
      <Dialog.Description>Changes are saved as you make them, and heard after a short delay.</Dialog.Description>
    </Dialog.Header>

    {#if eq.available === false}
      <Alert.Root>
        <TriangleAlertIcon />
        <Alert.Title>The equalizer isn't available</Alert.Title>
        <Alert.Description>Its audio filter isn't installed on this player.</Alert.Description>
      </Alert.Root>
    {/if}

    <div class="flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
      <div class="flex items-center gap-2">
        <Switch id="eq-enabled" checked={eq.enabled} {disabled} onCheckedChange={(checked) => eq.setEnabled(checked)} />
        <Label for="eq-enabled">{eq.enabled ? "On" : "Off"}</Label>
      </div>
      <div class="flex items-center gap-2">
        <Label for="eq-preamp" class="text-muted-foreground">Preamp</Label>
        <div class="w-28">
          <EqNumber id="eq-preamp" label="Preamp" value={eq.preamp} range={PREAMP_RANGE} digits={1} unit="dB" {disabled} onchange={setPreamp} />
        </div>
      </div>
    </div>

    <EqGraph bands={eq.bands} enabled={eq.enabled} {disabled} bind:active onchange={(save) => eq.apply(save)} />

    <!-- Always takes its space: the window is centered, so the graph would move under the pointer during a drag -->
    <div class={["flex flex-wrap items-center gap-x-3 gap-y-2 text-sm text-muted-foreground", !canClip && "invisible"]}>
      <TriangleAlertIcon class="size-4 shrink-0 text-amber-600 dark:text-amber-400" />
      <span class="flex-1 basis-60">Boosts up to {formatDb(peak + eq.preamp)}: loud media can clip.</span>
      <Button variant="outline" size="sm" disabled={disabled || safePreamp >= eq.preamp} onclick={() => setPreamp(safePreamp)}>
        Set preamp to {formatDb(safePreamp)}
      </Button>
    </div>

    {#if eq.bands.length}
      <ul class="space-y-1">
        {#each eq.bands as band, index (index)}
          <li
            onpointerenter={() => (active = index)}
            onfocusin={() => (active = index)}
            class={[
              "flex flex-wrap items-center gap-x-1.5 gap-y-2 rounded-lg py-1.5 transition-colors sm:gap-x-2 sm:px-2",
              active === index && "bg-muted/60",
            ]}
          >
            <span class="w-4 text-center font-medium tabular-nums">{index + 1}</span>
            <Segmented
              label={`Band ${index + 1} type`}
              options={types}
              value={band.type}
              {disabled}
              onchange={(type) => update(band, { type, q: DEFAULT_Q[type] })}
            />
            <!-- On a narrow screen, the numbers go on their own line, below the remove button -->
            <div class="order-last flex w-full items-center gap-1.5 sm:order-none sm:w-auto sm:flex-1 sm:gap-2">
              <div class="flex-1">
                <EqNumber label={`Band ${index + 1} frequency`} value={band.freq} range={FREQ_RANGE} digits={0} unit="Hz" {disabled} onchange={(freq) => update(band, { freq })} />
              </div>
              <div class="flex-1">
                {#if band.type === "bell"}
                  <EqNumber label={`Band ${index + 1} gain`} value={band.gain} range={GAIN_RANGE} digits={1} unit="dB" {disabled} onchange={(gain) => update(band, { gain })} />
                {/if}
              </div>
              <div class="flex-1">
                <EqNumber label={`Band ${index + 1} Q`} value={band.q} range={Q_RANGE} digits={2} unit="Q" {disabled} onchange={(q) => update(band, { q })} />
              </div>
            </div>
            <Button variant="ghost" size="icon-sm" class="ml-auto" {disabled} aria-label={`Remove band ${index + 1}`} onclick={() => remove(index)}>
              <Trash2Icon />
            </Button>
          </li>
        {/each}
      </ul>
    {:else}
      <p class="py-2 text-center text-muted-foreground">No bands yet.</p>
    {/if}

    <div class="flex flex-wrap items-center justify-between gap-2">
      <Button variant="outline" disabled={disabled || eq.bands.length >= MAX_BANDS} onclick={add}>
        <PlusIcon />Add band
      </Button>
      {#if confirmingReset}
        <div class="flex items-center gap-2">
          <span class="text-muted-foreground">Remove all bands?</span>
          <Button variant="outline" onclick={() => (confirmingReset = false)}>Cancel</Button>
          <Button variant="destructive" onclick={reset}>Reset</Button>
        </div>
      {:else}
        <Button variant="ghost" disabled={disabled || (!eq.bands.length && eq.preamp === 0)} onclick={() => (confirmingReset = true)}>
          Reset
        </Button>
      {/if}
    </div>
  </Dialog.Content>
</Dialog.Root>
