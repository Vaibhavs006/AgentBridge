const W = 1200;
const DECK = 178;
const LEFT = 330;
const RIGHT = 870;
const TOP = 26;
const LOW = 150;

/** Height of the main cable at x: a parabola between the towers, straight-ish runs outside them. */
function cable(x: number): number {
  if (x < LEFT) return TOP + (DECK - TOP) * Math.pow((LEFT - x) / LEFT, 0.8);
  if (x > RIGHT) return TOP + (DECK - TOP) * Math.pow((x - RIGHT) / (W - RIGHT), 0.8);
  const t = (x - 600) / 270;
  return LOW - (LOW - TOP) * t * t;
}

const HANGERS = Array.from({ length: 39 }, (_, i) => 30 + i * 30);
const f = (n: number) => n.toFixed(1);
const CABLE = Array.from({ length: 121 }, (_, i) => `${i ? "L" : "M"}${i * 10} ${f(cable(i * 10))}`).join("");

/**
 * The bridge. `lit` lists which of the 39 deck lights are on. It is a picture of the idea
 * (most lights stay dark), so it is hidden from screen readers.
 */
export function Bridge({ lit, className = "" }: { lit: number[]; className?: string }) {
  const on = new Set(lit);
  return (
    <svg viewBox={`0 0 ${W} 250`} preserveAspectRatio="xMidYMax slice" className={className} aria-hidden="true">
      <circle cx="960" cy="104" r="86" fill="var(--sun)" />
      <rect y={DECK + 16} width={W} height="60" fill="var(--water)" />
      <g stroke="var(--bridge-soft)" fill="none">
        {HANGERS.map((x) => (
          <line key={x} x1={x} x2={x} y1={f(cable(x))} y2={DECK} strokeWidth="1.2" />
        ))}
        <path d={CABLE} strokeWidth="3" stroke="var(--bridge)" />
      </g>
      {[LEFT, RIGHT].map((x) => (
        <g key={x} fill="var(--bridge)">
          <path
            d={`M${x - 11} ${DECK + 22}L${x - 7} ${TOP - 10}h4L${x - 3} ${DECK + 22}zM${x + 11} ${DECK + 22}L${x + 7} ${TOP - 10}h-4L${x + 3} ${DECK + 22}z`}
          />
          <rect x={x - 9} y={TOP + 26} width="18" height="4" />
          <rect x={x - 9} y={TOP + 78} width="18" height="4" />
        </g>
      ))}
      <rect y={DECK} width={W} height="6" fill="var(--bridge)" />
      {HANGERS.map((x, i) =>
        on.has(i) ? (
          <g key={x} className="signal" style={{ animationDelay: `${0.25 + (i % 13) * 0.07}s` }}>
            <circle cx={x} cy={DECK - 9} r="9" fill="#fff" />
            <circle cx={x} cy={DECK - 9} r="6" fill="#ffab1a" />
          </g>
        ) : (
          <circle key={x} cx={x} cy={DECK - 7} r="2.4" fill="#ffffff" />
        ),
      )}
    </svg>
  );
}
