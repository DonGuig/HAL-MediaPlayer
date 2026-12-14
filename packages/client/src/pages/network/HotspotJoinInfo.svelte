<script lang="ts">
  import { renderSVG } from "uqr";
  import { pageUrlAt, wifiQrText } from "./wifi";

  let { ssid, password, address }: { ssid: string; password: string; address: string } = $props();

  // Paths only, built from our own text: no markup from the outside
  const qrSvg = $derived(renderSVG(wifiQrText(ssid, password), { ecc: "M", border: 2 }));
</script>

<div class="flex flex-col items-center gap-4 sm:flex-row sm:items-start">
  <!-- White background in dark mode too, so phone cameras read it -->
  <div class="size-40 shrink-0 rounded-md bg-white p-1 [&_svg]:size-full" role="img" aria-label="QR code to join {ssid}">
    {@html qrSvg}
  </div>
  <dl class="grid min-w-0 grid-cols-[auto_1fr] gap-x-3 gap-y-1.5 text-sm">
    <dt class="text-muted-foreground">Network</dt>
    <dd class="font-medium break-all">{ssid}</dd>
    <dt class="text-muted-foreground">Password</dt>
    <dd class="font-mono break-all">{password}</dd>
    <dt class="text-muted-foreground">Then open</dt>
    <dd class="font-medium break-all">{pageUrlAt(address)}</dd>
  </dl>
</div>
<p class="text-xs text-muted-foreground">
  Scan the code with a phone camera to join. The phone may warn that the network has no internet: choose to stay connected.
</p>
