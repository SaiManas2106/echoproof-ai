const paths = {
  guide:
    "M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0ZM16.4 7.6l-2.8 6-6 2.8 2.8-6z",
  book: "M12 6C9 4 5 4 2 5v14c3-1 7-1 10 1 3-2 7-2 10-1V5c-3-1-7-1-10 1zm0 0v14",
  cloud: "M6 19a5 5 0 0 1-1-9.9 7 7 0 0 1 13.6 1A4.5 4.5 0 1 1 18 19Z",
  code: "M7 6l-5 6 5 6m10-12 5 6-5 6M14 4l-4 16",
  pulse: "M2 12h5l3-9 4 18 3-9h5",
  remove: "M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0ZM7 12h10",
  left: "m15 6-6 6 6 6",
  up: "M12 21V3m-6 6 6-6 6 6",
  play: "M7 4v16l13-8-13-8Z",
  pause: "M8 5v14m8-14v14",
  replay: "M3 4v6h6M3.3 10a9 9 0 1 1 1 6",
  download: "M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5",
  down: "m6 9 6 6 6-6",
  right: "m9 6 6 6-6 6",
  next: "M5 6l10 6-10 6V6Zm13 0v12",
  ext: "M13 4h7v7m0-7L10 14m9 0v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1h5",
  arrow: "M3 12h18m-6-6 6 6-6 6",
  close: "M5 5l14 14m0-14L5 19",
  expand: "M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6",
  check: "m4 12 5 5L20 6",
  paper: "M5 3h10l4 4v14H5zM14 3v5h5M9 12h6m-6 4h4",
  trace: "M3 5h8M7 10h10m-5 5h9M4 20h12",
  compare: "M10 5H4v14h6zm10 0h-6v14h6z",
  graph:
    "M6 4h.1M6 12h.1M6 20h.1M18 12h.1M6 4a2 2 0 1 1-4 0 2 2 0 0 1 4 0Zm0 8a2 2 0 1 1-4 0 2 2 0 0 1 4 0Zm0 8a2 2 0 1 1-4 0 2 2 0 0 1 4 0Zm15-8a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0ZM6 4c7 0 4 8 10 8M6 20c7 0 4-8 10-8M6 12h10",
  archive: "M4 8h16v13H4zM3 3h18v5H3zM10 12h4",
  copy: "M9 9h11v12H9zM5 16H3V3h11v2",
  link: "m10 14 4-4M7 12l-2 2a4 4 0 1 0 5 5l2-2m0-10 2-2a4 4 0 1 1 5 5l-2 2",
  timer: "M20 14a8 8 0 1 1-16 0 8 8 0 1 1 16 0ZM10 2h4M12 6V2m0 12 3-3",
  model: "M12 2c1 6 4 9 10 10-6 1-9 4-10 10-1-6-4-9-10-10 6-1 9-4 10-10Z",
  tool: "M5 4v6a7 7 0 1 0 14 0V4m-7 13v5M3 4h4m10 0h4",
  decision: "m12 2 10 10-10 10L2 12Z",
  live: "M7 5a8.6 8.6 0 0 0 0 14m10-14a8.6 8.6 0 0 1 0 14M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6Z",
};
export type IconName = keyof typeof paths;
export function Icon({ name, size = 18 }: { name: IconName; size?: number }) {
  return (
    <svg
      aria-hidden="true"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill={name === "play" ? "currentColor" : "none"}
      stroke="currentColor"
      strokeWidth={name === "pause" ? 3 : 1.75}
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d={paths[name]} />
    </svg>
  );
}
export function Mark() {
  return (
    <svg
      aria-hidden="true"
      width="38"
      height="38"
      viewBox="0 0 36 36"
      stroke="currentColor"
      strokeWidth="2.4"
      fill="none"
    >
      <circle cx="18" cy="18" r="15" />
      <circle cx="22" cy="18" r="11" />
      <circle cx="26" cy="18" r="7" />
      <circle cx="30" cy="18" r="3" fill="currentColor" />
    </svg>
  );
}
