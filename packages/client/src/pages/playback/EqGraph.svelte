<script lang="ts">
  import { clamp, formatDb, formatFreq, fromDb, response, round, toDb, FREQ_RANGE, GAIN_RANGE, Q_RANGE, type Band } from "$lib/eq";

  let {
    bands,
    enabled,
    disabled = false,
    active = $bindable(null),
    onchange,
  }: {
    bands: Band[];
    enabled: boolean;
    disabled?: boolean;
    // Index of the band being looked at or changed
    active?: number | null;
    // save: false while the change is still being made
    onchange: (save: boolean) => void;
  } = $props();

  const HEIGHT = 260;
  const MARGIN = { top: 10, right: 12, bottom: 22, left: 34 };
  const FREQ_TICKS = [20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000];
  const DB_TICKS = [-18, -12, -6, 0, 6, 12, 18];
  const WHEEL_SAVE_DELAY_MS = 400;
  // Unique in the page, the dialog being the only place with a graph
  const CLIP_ID = "eq-plot";

  let width = $state(600);
  let svg = $state<SVGSVGElement>();
  let cursorX = $state<number | null>(null);
  let drag: { index: number; dx: number; dy: number; moved: boolean } | null = null;
  let wheelTimer: ReturnType<typeof setTimeout> | undefined;

  const plotWidth = $derived(Math.max(1, width - MARGIN.left - MARGIN.right));
  const plotHeight = HEIGHT - MARGIN.top - MARGIN.bottom;
  const decades = Math.log(FREQ_RANGE[1] / FREQ_RANGE[0]);

  const xOf = (freq: number) => MARGIN.left + (Math.log(freq / FREQ_RANGE[0]) / decades) * plotWidth;
  const freqAt = (x: number) => FREQ_RANGE[0] * Math.exp(((x - MARGIN.left) / plotWidth) * decades);
  const yOf = (db: number) => MARGIN.top + ((GAIN_RANGE[1] - db) / (GAIN_RANGE[1] - GAIN_RANGE[0])) * plotHeight;
  const dbAt = (y: number) => GAIN_RANGE[1] - ((y - MARGIN.top) / plotHeight) * (GAIN_RANGE[1] - GAIN_RANGE[0]);

  // A high or low pass has a gain of Q at its frequency: its point is on its own curve too
  const levelOf = (band: Band) => clamp(band.type === "bell" ? band.gain : toDb(band.q), GAIN_RANGE);

  const curve = $derived.by(() => {
    const points: string[] = [];
    for (let x = MARGIN.left; x <= MARGIN.left + plotWidth; x += 2) {
      // Kept near the plot: a high pass goes down to -infinity
      points.push(`${x.toFixed(1)},${yOf(clamp(response(bands, freqAt(x)), [-60, 120])).toFixed(1)}`);
    }
    return `M${points.join("L")}`;
  });

  const tickLabel = (freq: number) => (freq < 1000 ? `${freq}` : `${freq / 1000}k`);
  // On a narrow screen, only some of the labels fit
  const showTickLabel = (freq: number) => width > 420 || [20, 100, 1000, 10000].includes(freq);

  const describe = (band: Band) =>
    `${formatFreq(band.freq)}, ${band.type === "bell" ? `${formatDb(band.gain)}, ` : ""}Q ${round(band.q, 2)}`;

  function pointerPosition(event: PointerEvent) {
    const box = svg!.getBoundingClientRect();
    return { x: event.clientX - box.left, y: event.clientY - box.top };
  }

  function setFreq(band: Band, freq: number) {
    band.freq = Math.round(clamp(freq, FREQ_RANGE));
  }

  function setQ(band: Band, q: number) {
    band.q = round(clamp(q, Q_RANGE), 2);
  }

  function setLevel(band: Band, db: number) {
    if (band.type === "bell") band.gain = round(clamp(db, GAIN_RANGE), 1);
    else setQ(band, fromDb(db));
  }

  function startDrag(event: PointerEvent, index: number) {
    if (disabled || event.button !== 0) return;
    const { x, y } = pointerPosition(event);
    // Keeps the point under the same part of the pointer, instead of jumping to its center
    drag = { index, dx: xOf(bands[index].freq) - x, dy: yOf(levelOf(bands[index])) - y, moved: false };
    active = index;
    (event.currentTarget as Element).setPointerCapture(event.pointerId);
  }

  function moveDrag(event: PointerEvent) {
    if (!drag) return;
    const band = bands[drag.index];
    if (!band) return;
    const { x, y } = pointerPosition(event);
    drag.moved = true;
    setFreq(band, freqAt(x + drag.dx));
    setLevel(band, dbAt(clamp(y + drag.dy, [MARGIN.top, MARGIN.top + plotHeight])));
    onchange(false);
  }

  function endDrag() {
    if (drag?.moved) onchange(true);
    drag = null;
  }

  function changeQWithWheel(event: WheelEvent, index: number) {
    if (disabled) return;
    event.preventDefault();
    active = index;
    setQ(bands[index], bands[index].q * Math.exp(-clamp(event.deltaY, [-60, 60]) / 300));
    onchange(false);
    clearTimeout(wheelTimer);
    wheelTimer = setTimeout(() => onchange(true), WHEEL_SAVE_DELAY_MS);
  }

  function changeWithKeys(event: KeyboardEvent, index: number) {
    if (disabled) return;
    const band = bands[index];
    const direction = event.key === "ArrowRight" || event.key === "ArrowUp" ? 1 : -1;
    if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
      // A twelfth of an octave, and at least 1 Hz
      const next = band.freq * 2 ** (direction / 12);
      setFreq(band, direction * Math.max(1, Math.abs(next - band.freq)) + band.freq);
    } else if (event.key === "ArrowUp" || event.key === "ArrowDown") {
      setLevel(band, levelOf(band) + direction * 0.5);
    } else return;
    event.preventDefault();
    onchange(true);
  }
</script>

<div class="min-w-0" bind:clientWidth={width}>
  <!-- svelte-ignore a11y_no_static_element_interactions (the crosshair only repeats what the curve shows) -->
  <svg
    bind:this={svg}
    {width}
    height={HEIGHT}
    class="block text-[11px] select-none"
    onpointermove={(event) => (cursorX = clamp(pointerPosition(event).x, [MARGIN.left, MARGIN.left + plotWidth]))}
    onpointerleave={() => (cursorX = null)}
  >
    <defs>
      <clipPath id={CLIP_ID}><rect x={MARGIN.left} y={MARGIN.top} width={plotWidth} height={plotHeight} /></clipPath>
    </defs>
    {#each FREQ_TICKS as freq (freq)}
      <line x1={xOf(freq)} x2={xOf(freq)} y1={MARGIN.top} y2={MARGIN.top + plotHeight} class="stroke-border" />
      {#if showTickLabel(freq)}
        <text x={xOf(freq)} y={HEIGHT - 6} text-anchor="middle" class="fill-muted-foreground">{tickLabel(freq)}</text>
      {/if}
    {/each}
    {#each DB_TICKS as db (db)}
      <line
        x1={MARGIN.left}
        x2={MARGIN.left + plotWidth}
        y1={yOf(db)}
        y2={yOf(db)}
        class={db === 0 ? "stroke-muted-foreground/60" : "stroke-border"}
      />
      <text x={MARGIN.left - 6} y={yOf(db)} dy="0.35em" text-anchor="end" class="fill-muted-foreground tabular-nums">
        {db > 0 ? `+${db}` : `${db}`.replace("-", "−")}
      </text>
    {/each}

    {#if cursorX !== null}
      {@const freq = freqAt(cursorX)}
      {@const onRight = cursorX > MARGIN.left + plotWidth / 2}
      <line x1={cursorX} x2={cursorX} y1={MARGIN.top} y2={MARGIN.top + plotHeight} class="stroke-muted-foreground/50" />
      <text
        x={cursorX + (onRight ? -6 : 6)}
        y={MARGIN.top + 12}
        text-anchor={onRight ? "end" : "start"}
        class="fill-muted-foreground tabular-nums"
      >
        <tspan class="fill-foreground font-medium">{formatDb(response(bands, freq))}</tspan>
        {formatFreq(freq)}
      </text>
    {/if}

    <path
      d={curve}
      clip-path={`url(#${CLIP_ID})`}
      fill="none"
      stroke-width="2"
      stroke-linejoin="round"
      class={enabled && !disabled ? "stroke-primary" : "stroke-muted-foreground"}
    />

    {#each bands as band, index (index)}
      <!-- The invisible circle makes the point easy to catch, and touch-none keeps the window from scrolling -->
      <g
        role="slider"
        tabindex={disabled ? -1 : 0}
        aria-label={`Band ${index + 1}`}
        aria-disabled={disabled}
        aria-valuemin={FREQ_RANGE[0]}
        aria-valuemax={FREQ_RANGE[1]}
        aria-valuenow={band.freq}
        aria-valuetext={describe(band)}
        transform={`translate(${xOf(band.freq)} ${yOf(levelOf(band))})`}
        class={["group touch-none outline-none", disabled ? "opacity-50" : "cursor-grab active:cursor-grabbing"]}
        onpointerdown={(event) => startDrag(event, index)}
        onpointermove={moveDrag}
        onpointerup={endDrag}
        onpointercancel={endDrag}
        onpointerenter={() => !drag && (active = index)}
        onfocus={() => (active = index)}
        onwheel={(event) => changeQWithWheel(event, index)}
        onkeydown={(event) => changeWithKeys(event, index)}
      >
        <circle r="18" fill="transparent" />
        <circle
          r="10"
          stroke-width="2"
          class={[
            "group-focus-visible:stroke-ring",
            active === index ? "fill-primary stroke-primary" : "fill-popover stroke-primary",
          ]}
        />
        <text
          text-anchor="middle"
          dy="0.35em"
          class={["pointer-events-none font-medium", active === index ? "fill-primary-foreground" : "fill-foreground"]}
        >
          {index + 1}
        </text>
      </g>
    {/each}
  </svg>
</div>
