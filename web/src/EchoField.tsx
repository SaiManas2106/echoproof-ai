// The circles share a tangent, like the three echoes in the wordmark.
export function EchoField() {
  return (
    <svg
      className="echo-field"
      viewBox="0 0 960 300"
      fill="none"
      aria-hidden="true"
    >
      <defs>
        <linearGradient id="wave-ink">
          <stop stopColor="#92dfbe" stopOpacity="0" />
          <stop offset=".48" stopColor="#9debc7" stopOpacity=".4" />
          <stop offset="1" stopColor="#82e6bc" stopOpacity=".05" />
        </linearGradient>
        <radialGradient id="wave-light">
          <stop stopColor="#a3fdd0" stopOpacity=".22" />
          <stop offset="1" stopColor="#60d9b0" stopOpacity="0" />
        </radialGradient>
      </defs>
      <g transform="translate(390 133) rotate(-17)">
        <circle r="160" fill="url(#wave-light)" />
        {Array.from({ length: 32 }, (_, i) => (
          <ellipse
            key={i}
            cx={i * 6}
            rx={20 + i * 14}
            ry={20 + i * 8}
            stroke="url(#wave-ink)"
            strokeWidth=".95"
          />
        ))}
        <g stroke="#98dbb7" opacity=".34" strokeDasharray="2 6">
          <circle r="76" />
          <circle r="122" />
          <path d="M-250 0H380M0 -220V220" />
        </g>
        <circle r="12" stroke="#aff7cc" opacity=".5" />
        <circle r="4" fill="#bef9cf" />
        <circle cx="-76" r="3" fill="#bef9cf" />
        <circle cx="76" r="3" fill="#bef9cf" />
        <circle cy="-122" r="2.5" fill="#bef9cf" />
        <circle cy="122" r="2.5" fill="#bef9cf" />
      </g>
    </svg>
  );
}
