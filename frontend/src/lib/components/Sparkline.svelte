<script>
  let { values = [], width = 72, height = 22, color = 'currentColor' } = $props();

  let points = $derived.by(() => {
    const clean = values.filter((value) => value != null);
    if (clean.length < 2) return '';
    const min = Math.min(...clean);
    const max = Math.max(...clean);
    const span = max - min || 1;
    const step = width / (values.length - 1);
    return values
      .map((value, index) => {
        if (value == null) return null;
        const x = index * step;
        const y = height - ((value - min) / span) * height;
        return `${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .filter(Boolean)
      .join(' ');
  });
</script>

<svg
  class="sparkline"
  {width}
  {height}
  viewBox={`0 0 ${width} ${height}`}
  role="img"
  aria-hidden="true"
>
  <polyline
    {points}
    fill="none"
    stroke={color}
    stroke-width="1.5"
    stroke-linecap="round"
    stroke-linejoin="round"
  />
</svg>

<style>
  .sparkline {
    display: block;
    overflow: visible;
  }
</style>
