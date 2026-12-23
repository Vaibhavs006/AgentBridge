const MAX = 2600;
const CELL = 10;

/** One dot per function (or per few, on huge projects); the picked ones stand out. */
export function Lights({ total, lit, label }: { total: number; lit: number; label: string }) {
  if (!total) return null;
  const per = Math.ceil(total / MAX);
  const n = Math.max(1, Math.round(total / per));
  const on = lit ? Math.min(n, Math.max(1, Math.round(lit / per))) : 0;
  const cols = Math.max(1, Math.min(n, Math.ceil(Math.sqrt(n * 3.4))));
  const rows = Math.ceil(n / cols);
  const at = (i: number) => ({ x: (i % cols) * CELL + CELL / 2, y: Math.floor(i / cols) * CELL + CELL / 2 });
  // Spread the picked ones with a fixed scatter: where they sit carries no meaning.
  const scatter = (i: number) => Math.abs(Math.sin((i + 1) * 78.233) * 43758.5453) % 1;
  const step = n / Math.max(on, 1);
  const picked = Array.from({ length: on }, (_, i) => Math.min(n - 1, Math.floor((i + scatter(i)) * step)));
  const dark = (from: number, count: number) => <rect x="0" y={from * CELL} width={count * CELL} height={CELL} fill="url(#unlit)" />;
  return (
    <figure>
      <svg
        viewBox={`-6 -6 ${cols * CELL + 12} ${rows * CELL + 12}`}
        role="img"
        aria-label={label}
        className="w-full"
        style={{ maxHeight: 260 }}
      >
        <defs>
          <pattern id="unlit" width={CELL} height={CELL} patternUnits="userSpaceOnUse">
            <circle cx={CELL / 2} cy={CELL / 2} r="1.7" fill="var(--sky-dot)" />
          </pattern>
          <radialGradient id="halo">
            <stop offset="0" stopColor="var(--signal)" stopOpacity=".35" />
            <stop offset="1" stopColor="var(--signal)" stopOpacity="0" />
          </radialGradient>
        </defs>
        {rows > 1 && <rect width={cols * CELL} height={(rows - 1) * CELL} fill="url(#unlit)" />}
        {dark(rows - 1, n - (rows - 1) * cols)}
        {picked.map((i, k) => {
          const { x, y } = at(i);
          return (
            <g key={i} className="signal" style={{ animationDelay: `${0.2 + Math.min(k, 24) * 0.04}s` }}>
              <circle cx={x} cy={y} r={n > 200 ? 9 : 5.5} fill="url(#halo)" />
              <circle cx={x} cy={y} r="3" fill="var(--signal)" />
            </g>
          );
        })}
      </svg>
      <figcaption className="mt-3 text-sm text-sky-muted">
        {per === 1 ? "Each dot is one function." : `Each dot is about ${per} functions.`} {label}
      </figcaption>
    </figure>
  );
}
