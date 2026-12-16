<script lang="ts">
  import { onMount } from "svelte";
  import { Button } from "$lib/components/ui/button";
  import LoaderIcon from "@lucide/svelte/icons/loader-circle";
  import Field from "$lib/components/Field.svelte";
  import Select, { type SelectGroup } from "$lib/components/Select.svelte";
  import { player } from "$lib/player.svelte";
  import { send } from "$lib/api";

  // Not overlay names: no board, and an overlay set by hand that isn't in the list
  const NONE = "none";
  const CUSTOM = "custom";

  // The values are the overlay names without "hifiberry-", the same as in the server's hifiberry.txt.
  // Boards that share an overlay share an entry: config.txt can't tell them apart
  const boards = [
    { value: "dac", label: "DAC+ Light, DAC Zero, MiniAmp, Beocreate, DAC+ RTC, DAC for Raspberry Pi 1" },
    { value: "dacplus-std", label: "DAC+ Standard, Amp2, Amp4" },
    { value: "dacplus-pro", label: "DAC+ Pro, DAC2 Pro" },
    { value: "dacplushd", label: "DAC2 HD" },
    { value: "dacplusadc", label: "DAC+ ADC" },
    { value: "dacplusadcpro", label: "DAC+ ADC Pro, DAC2 ADC Pro" },
    { value: "dacplusdsp", label: "DAC+ DSP" },
    { value: "digi", label: "Digi+, Digi2 Standard" },
    { value: "digi-pro", label: "Digi+ Pro, Digi2 Pro" },
    { value: "amp", label: "Amp+" },
    { value: "amp3", label: "Amp3" },
    { value: "amp4pro", label: "Amp4 Pro" },
    { value: "amp100", label: "AMP100" },
    { value: "dac8x", label: "DAC8x (Raspberry Pi 5 only)" },
    { value: "studio-dac8x", label: "Studio DAC8x" },
    { value: "studio-dac8x-pro", label: "Studio DAC8x Pro" },
  ];

  const known = $derived(player.hifiberry !== null && player.hifiberry.configured !== null);
  const current = $derived(player.hifiberry?.configured ? (player.hifiberry.board ?? CUSTOM) : NONE);
  // The choice being edited. Null follows what config.txt holds, which the editor below can also change
  let choice = $state<string | null>(null);
  const value = $derived(choice ?? current);
  let applying = $state(false);

  const groups = $derived<SelectGroup[]>([
    {
      label: null,
      options: [
        { value: NONE, label: "None" },
        ...(current === CUSTOM ? [{ value: CUSTOM, label: "Set by hand in config.txt" }] : []),
        ...boards.filter((b) => b.value !== "dac8x" || (player.piModel !== "pi3" && player.piModel !== "pi4")),
      ],
    },
  ]);

  async function apply() {
    applying = true;
    const board = value === NONE ? null : value;
    if (await send("/setHifiberryBoard", { body: { board } })) {
      player.askForReboot(board ? "Then select HiFiBerry as the audio output." : "");
      await player.refreshHifiberry().catch(() => {});
      choice = null;
    }
    applying = false;
  }

  onMount(() => {
    player.refreshHifiberry().catch(() => {});
  });
</script>

<div class="space-y-2">
  <Field id="hifiberry-board" label="HiFiBerry board">
    <div class="flex gap-2">
      <!-- As wide as its longest option, or less on a small screen -->
      <Select id="hifiberry-board" class="w-auto" {groups} {value} disabled={player.overlayActive || !known || applying} onchange={(v) => (choice = v)} />
      <Button disabled={player.overlayActive || !known || applying || value === current} onclick={apply}>
        {#if applying}<LoaderIcon class="animate-spin" />{/if}Apply
      </Button>
    </div>
  </Field>
  {#if value === "dacplusdsp"}
    <p class="text-xs text-muted-foreground">If the card isn't found after the reboot, try the DAC+ Light entry.</p>
  {:else if value !== NONE}
    <p class="text-xs text-muted-foreground">
      If the card isn't found after the reboot, uncomment force_eeprom_read=0 in config.txt (editor below).
    </p>
  {/if}
</div>
