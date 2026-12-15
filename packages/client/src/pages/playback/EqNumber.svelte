<script lang="ts">
  import { Input } from "$lib/components/ui/input";
  import { clamp, round } from "$lib/eq";

  let {
    value,
    range,
    digits,
    unit,
    label,
    id,
    disabled = false,
    onchange,
  }: {
    value: number;
    range: readonly [number, number];
    digits: number;
    unit: string;
    label: string;
    id?: string;
    disabled?: boolean;
    onchange: (value: number) => void;
  } = $props();

  // What is being typed: null while empty, back to the value whenever it changes
  let draft = $derived<number | null>(round(value, digits));

  function commit() {
    const next = round(clamp(draft ?? value, range), digits);
    draft = next;
    onchange(next);
  }
</script>

<div class="relative">
  <Input
    {id}
    type="number"
    aria-label={label}
    min={range[0]}
    max={range[1]}
    step={10 ** -digits}
    {disabled}
    bind:value={draft}
    onchange={commit}
    class="[appearance:textfield] pr-8 tabular-nums [&::-webkit-inner-spin-button]:appearance-none"
  />
  <span class="pointer-events-none absolute inset-y-0 right-2.5 flex items-center text-sm text-muted-foreground">{unit}</span>
</div>
