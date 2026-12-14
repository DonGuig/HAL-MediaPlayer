<script lang="ts">
  import { onMount } from "svelte";
  import * as Card from "$lib/components/ui/card";
  import * as Alert from "$lib/components/ui/alert";
  import TriangleAlertIcon from "@lucide/svelte/icons/triangle-alert";
  import Segmented from "$lib/components/Segmented.svelte";
  import { player } from "$lib/player.svelte";
  import { api, send } from "$lib/api";

  type AudioOutput = "jack" | "HDMI" | "USB" | "Hifiberry";

  let output = $state<AudioOutput>("HDMI");

  // The Pi 5 has no headphone jack
  const options = $derived<{ value: AudioOutput; label: string }[]>([
    ...(player.isPi5 ? [] : [{ value: "jack" as const, label: "Headphone jack" }]),
    { value: "HDMI", label: "HDMI" },
    { value: "USB", label: "USB audio" },
    { value: "Hifiberry", label: "HiFiBerry" },
  ]);

  function load() {
    api.get<{ audioOutput: AudioOutput }>("/getAudioOutput").then((res) => (output = res.audioOutput), () => {});
  }

  async function change(value: AudioOutput) {
    output = value;
    await send("/setAudioOutput", { body: { audioOutput: value } });
    // Also puts the selection back if that failed
    setTimeout(load, 500);
  }

  onMount(() => {
    load();
    player.refreshHifiberryOverlay().catch(() => {});
  });
</script>

<Card.Root>
  <Card.Header>
    <Card.Title>Audio output</Card.Title>
    <Card.Description>HiFiBerry also needs its overlay: in /boot/firmware/config.txt, uncomment the line for your board in the HiFiBerry section (editor below), then reboot.</Card.Description>
  </Card.Header>
  <Card.Content>
    <Segmented label="Audio output" {options} value={output} disabled={player.overlayActive} onchange={change} />
    {#if output === "Hifiberry" && player.hifiberryOverlay === false}
      <Alert.Root class="mt-4 border-amber-500/40">
        <TriangleAlertIcon class="text-amber-600 dark:text-amber-400" />
        <Alert.Title>No HiFiBerry overlay configured</Alert.Title>
        <Alert.Description>
          You need to configure an overlay in /boot/firmware/config.txt for HiFiBerry to work. You also need to reboot after doing so.
        </Alert.Description>
      </Alert.Root>
    {/if}
  </Card.Content>
</Card.Root>
