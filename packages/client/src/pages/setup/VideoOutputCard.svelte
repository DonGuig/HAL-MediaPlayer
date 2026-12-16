<script lang="ts">
  import * as Card from "$lib/components/ui/card";
  import * as Alert from "$lib/components/ui/alert";
  import * as Dialog from "$lib/components/ui/dialog";
  import { Button } from "$lib/components/ui/button";
  import { Textarea } from "$lib/components/ui/textarea";
  import TriangleAlertIcon from "@lucide/svelte/icons/triangle-alert";
  import LoaderIcon from "@lucide/svelte/icons/loader-circle";
  import FileCogIcon from "@lucide/svelte/icons/file-cog";
  import { toast } from "svelte-sonner";
  import { onMount } from "svelte";
  import Segmented from "$lib/components/Segmented.svelte";
  import Field from "$lib/components/Field.svelte";
  import Select, { type SelectGroup, type SelectOption } from "$lib/components/Select.svelte";
  import { player, socket } from "$lib/player.svelte";
  import { api, send } from "$lib/api";

  type VideoOutput = "HDMI" | "Composite";
  type VideoSetting = { videoOutput: VideoOutput; mode: string | null };
  type VideoSignal = { width: number; height: number; refresh: number; interlaced: boolean; displayDetected: boolean };
  type VideoSignalStatus = { off: boolean; signal: VideoSignal | null };

  const CONFIG_DOCS = "https://www.raspberrypi.com/documentation/computers/config_txt.html";

  const hdmiMode = (id: string, size: string, rate: string): SelectOption => ({ value: id, label: `${id} (${size}, ${rate})` });

  const RATES = ["60", "50", "30", "25", "24"];
  // Computer screens and projectors, with the names used in their specifications
  const computerSizes = [
    { width: 2560, height: 1440, name: "QHD" },
    { width: 1920, height: 1200, name: "WUXGA" },
    { width: 1600, height: 1200, name: "UXGA" },
    { width: 1280, height: 1024, name: "SXGA" },
    { width: 1280, height: 800, name: "WXGA" },
    { width: 1024, height: 768, name: "XGA" },
  ];
  // The Pi 3 can't output anything wider
  const PI3_MAX_WIDTH = 2048;

  // The same modes as in the server's boot_config.py
  const hdmiGroups = $derived<SelectGroup[]>([
    { label: null, options: [{ value: "auto", label: "Let the display decide" }] },
    ...(player.piModel === "pi3"
      ? []
      : [
          {
            label: "4K UHD",
            options: RATES.map((r) => hdmiMode(`2160p${r}`, "3840×2160", `${r} Hz`)),
          },
        ]),
    {
      label: "Full HD",
      options: [
        ...RATES.map((r) => hdmiMode(`1080p${r}`, "1920×1080", `${r} Hz`)),
        ...["60", "50"].map((r) => hdmiMode(`1080i${r}`, "1920×1080", `${r} fields/s`)),
      ],
    },
    { label: "HD", options: ["60", "50"].map((r) => hdmiMode(`720p${r}`, "1280×720", `${r} Hz`)) },
    {
      label: "SD",
      options: [
        hdmiMode("576p50", "720×576", "50 Hz"),
        hdmiMode("480p60", "720×480", "60 Hz"),
        hdmiMode("576i50", "720×576", "50 fields/s"),
        hdmiMode("480i60", "720×480", "60 fields/s"),
      ],
    },
    {
      label: "Computer screens and projectors",
      options: computerSizes
        .filter(({ width }) => player.piModel !== "pi3" || width <= PI3_MAX_WIDTH)
        .flatMap(({ width, height, name }) =>
          // HDMI can't carry 1024×768 at 24 Hz: its pixel clock is too low
          RATES.filter((r) => width !== 1024 || r !== "24").map((r) => ({
            value: `${width}x${height}p${r}`,
            label: `${width}×${height} (${name}, ${r} Hz)`,
          })),
        ),
    },
  ]);

  const compositeGroups: SelectGroup[] = [
    {
      label: null,
      options: [
        { value: "PAL", label: "PAL (Europe and most of the world, 576i 50 Hz)" },
        { value: "NTSC", label: "NTSC (North America, 480i 60 Hz)" },
      ],
    },
    {
      label: "Other standards",
      options: [
        { value: "SECAM", label: "SECAM (older French and Eastern European TVs, 576i 50 Hz)" },
        { value: "NTSC-J", label: "NTSC-J (Japan, 480i 60 Hz)" },
        { value: "PAL-M", label: "PAL-M (Brazil, 480i 60 Hz)" },
        { value: "PAL-N", label: "PAL-N (Argentina, Paraguay, Uruguay, 576i 50 Hz)" },
        { value: "PAL60", label: "PAL60 (PAL colour at 60 Hz, 480i)" },
      ],
    },
  ];

  // The Pi 5 has no composite support in HAL Media Player
  const outputs = $derived<{ value: VideoOutput; label: string }[]>([
    { value: "HDMI", label: "HDMI" },
    ...(player.isPi5 ? [] : [{ value: "Composite" as const, label: "Composite" }]),
  ]);

  // What config.txt and cmdline.txt hold now, and the choice being edited. Each output keeps its
  // own choice, so switching between HDMI and Composite doesn't lose it
  let current = $state<VideoSetting | null>(null);
  let output = $state<VideoOutput>("HDMI");
  let hdmi = $state("auto");
  let composite = $state("PAL");

  const mode = $derived(output === "HDMI" ? hdmi : composite);
  const changed = $derived(current !== null && (current.videoOutput !== output || current.mode !== mode));
  const detail = $derived(
    output === "Composite"
      ? "Composite output turns HDMI off."
      : hdmi === "auto"
        ? "Uses the display's preferred mode."
        : "Sent even when no display is detected, for example if the player starts before the screen. The display must support it.",
  );
  const selectedLabel = $derived.by(() => {
    if (!current) return "";
    if (current.mode === null) return `${current.videoOutput}, set by hand in cmdline.txt`;
    if (current.mode === "auto") return `${current.videoOutput}, let the display decide`;
    const groups = current.videoOutput === "HDMI" ? hdmiGroups : compositeGroups;
    const option = groups.flatMap((g) => g.options).find((o) => o.value === current!.mode);
    return `${current.videoOutput}, ${option?.label ?? current.mode}`;
  });

  // What the player really sends. Null until known
  let signalStatus = $state<VideoSignalStatus | null>(null);
  const signalLabel = $derived.by(() => {
    if (!signalStatus) return "";
    if (signalStatus.off) return "none, HDMI is turned off";
    const signal = signalStatus.signal;
    if (!signal) return "none, no display detected";
    const rate = `${signal.refresh} ${signal.interlaced ? "fields/s" : "Hz"}`;
    return `${signal.width}×${signal.height}, ${rate}${signal.displayDetected ? "" : " (no display detected)"}`;
  });

  let applying = $state(false);
  let editing = $state(false);
  let configTxt = $state("");
  let loadingConfig = $state(false);
  let saving = $state(false);

  async function load() {
    try {
      const res = await api.get<VideoSetting>("/getVideoOutput");
      current = res;
      output = res.videoOutput;
      if (res.mode !== null) {
        if (res.videoOutput === "HDMI") hdmi = res.mode;
        else composite = res.mode;
      }
    } catch {
      // The error is already shown
    }
  }

  async function apply() {
    applying = true;
    if (await send("/setVideoOutput", { body: { videoOutput: output, mode } })) {
      player.askForReboot();
      await load();
    }
    applying = false;
  }

  export async function loadSignal() {
    // Without it, only its line is missing: no need for an error
    signalStatus = await api.get<VideoSignalStatus>("/getVideoSignal", { silent: true }).catch(() => null);
  }

  onMount(() => {
    load();
    loadSignal();
    // The signal may be another one after a reboot
    socket.on("connect", loadSignal);
    return () => socket.off("connect", loadSignal);
  });

  async function openEditor() {
    configTxt = "";
    loadingConfig = true;
    editing = true;
    try {
      configTxt = (await api.get<{ txt: string }>("/getConfigTXT")).txt;
    } catch {
      editing = false;
    }
    loadingConfig = false;
  }

  async function saveConfig() {
    saving = true;
    if (await send("/sendConfigTXT", { body: { txt: configTxt } })) {
      editing = false;
      toast.success("config.txt saved");
      player.refreshHifiberry().catch(() => {});
      player.askForReboot();
    }
    saving = false;
  }
</script>

<Card.Root>
  <Card.Header>
    <Card.Title>Video output</Card.Title>
    <Card.Description>
      Applying only rewrites the HAL Media Player block of config.txt and its video values in cmdline.txt.
      The HiFiBerry board and manual edits are kept. Changes take effect after a reboot.
    </Card.Description>
  </Card.Header>
  <Card.Content class="space-y-4">
    {#if outputs.length > 1}
      <Segmented label="Video output" options={outputs} value={output} disabled={player.overlayActive} onchange={(v) => (output = v)} />
    {/if}
    <Field id="video-mode" label={output === "HDMI" ? "Signal" : "Standard"}>
      {#if output === "HDMI"}
        <Select id="video-mode" class="w-auto max-w-full" groups={hdmiGroups} value={hdmi} disabled={player.overlayActive} onchange={(v) => (hdmi = v)} />
      {:else}
        <Select id="video-mode" class="w-auto max-w-full" groups={compositeGroups} value={composite} disabled={player.overlayActive} onchange={(v) => (composite = v)} />
      {/if}
    </Field>
    <p class="text-xs text-muted-foreground">{detail}</p>
    {#if selectedLabel || signalLabel}
      <div class="space-y-1 text-sm">
        {#if selectedLabel}<p>Selected: <span class="font-medium">{selectedLabel}</span></p>{/if}
        {#if signalLabel}<p>Current signal out: <span class="font-medium">{signalLabel}</span></p>{/if}
      </div>
    {/if}
    <div class="flex flex-wrap gap-2">
      <Button disabled={player.overlayActive || applying || !changed} onclick={apply}>
        {#if applying}<LoaderIcon class="animate-spin" />{/if}Apply
      </Button>
    <Button variant="secondary" disabled={player.overlayActive} onclick={openEditor}>
      <FileCogIcon />Edit /boot/firmware/config.txt
    </Button>
    </div>
  </Card.Content>
</Card.Root>

<Dialog.Root bind:open={editing}>
  <Dialog.Content class="sm:max-w-2xl">
    <Dialog.Header>
      <Dialog.Title>/boot/firmware/config.txt</Dialog.Title>
    </Dialog.Header>
    <Alert.Root class="border-amber-500/40">
      <TriangleAlertIcon class="text-amber-600 dark:text-amber-400" />
      <Alert.Title>For advanced users</Alert.Title>
      <Alert.Description>
        <span>
          See the <a class="text-primary underline underline-offset-4" href={CONFIG_DOCS} target="_blank" rel="noopener">config.txt documentation</a>.
          The marked HAL Media Player block is rewritten when you choose a video mode. Video modes also set values in
          cmdline.txt, which isn't editable here: a bad edit there can make the player unbootable.
        </span>
      </Alert.Description>
    </Alert.Root>
    <Textarea bind:value={configTxt} disabled={loadingConfig} spellcheck={false} aria-label="config.txt content" class="h-80 max-h-[50dvh] resize-y font-mono text-xs [field-sizing:fixed]" />
    <Dialog.Footer>
      <Button variant="outline" onclick={() => (editing = false)}>Cancel</Button>
      <Button disabled={loadingConfig || saving || !configTxt} onclick={saveConfig}>
        {#if saving}<LoaderIcon class="animate-spin" />{/if}Save
      </Button>
    </Dialog.Footer>
  </Dialog.Content>
</Dialog.Root>
