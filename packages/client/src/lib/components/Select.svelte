<script lang="ts" module>
  export type SelectOption = { value: string; label: string };
  // Options of a group without a label are listed on their own
  export type SelectGroup = { label: string | null; options: SelectOption[] };
</script>

<script lang="ts">
  import { cn } from "$lib/utils";

  let {
    id,
    groups,
    value,
    disabled = false,
    class: className,
    onchange,
  }: {
    id: string;
    groups: SelectGroup[];
    value: string;
    disabled?: boolean;
    class?: string;
    onchange: (value: string) => void;
  } = $props();
</script>

<select
  {id}
  {value}
  {disabled}
  onchange={(e) => onchange(e.currentTarget.value)}
  class={cn(
    "h-8 w-full min-w-0 rounded-lg border border-input bg-transparent px-2 text-base outline-none transition-colors focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 disabled:cursor-not-allowed disabled:opacity-50 md:text-sm dark:bg-input/30 [&_option]:bg-popover [&_option]:text-popover-foreground",
    className,
  )}
>
  {#each groups as group (group.label)}
    {#if group.label}
      <optgroup label={group.label}>
        {#each group.options as option (option.value)}<option value={option.value}>{option.label}</option>{/each}
      </optgroup>
    {:else}
      {#each group.options as option (option.value)}<option value={option.value}>{option.label}</option>{/each}
    {/if}
  {/each}
</select>
