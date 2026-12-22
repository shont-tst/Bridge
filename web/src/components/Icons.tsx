/** Small drawn icons. Font symbols such as ☰, ✕ and 💡 change from device to device, and some are hairlines on iPhone. */
const line = { fill: "none", stroke: "currentColor", strokeWidth: 2.4, strokeLinecap: "round", strokeLinejoin: "round" } as const;

export const MenuIcon = () => (
  <svg viewBox="0 0 24 24" width="24" height="24" {...line} aria-hidden="true">
    <path d="M4 6.5h16M4 12h16M4 17.5h16" />
  </svg>
);

export const CloseIcon = () => (
  <svg className="close-icon" viewBox="0 0 24 24" width="14" height="14" {...line} strokeWidth={3.4} aria-hidden="true">
    <path d="M5 5l14 14M19 5L5 19" />
  </svg>
);

export const BackIcon = ({ size = 18 }: { size?: number }) => (
  <svg viewBox="0 0 24 24" width={size} height={size} {...line} aria-hidden="true">
    <path d="M15 5l-7 7 7 7" />
  </svg>
);

/** The arrow at the right of a row that opens something. */
export const Chevron = ({ size = 18 }: { size?: number }) => (
  <svg className="chev" viewBox="0 0 24 24" width={size} height={size} {...line} aria-hidden="true">
    <path d="M9 5l7 7-7 7" />
  </svg>
);

export const BulbIcon = () => (
  <svg className="bulb" viewBox="0 0 24 24" fill="none" aria-hidden="true">
    <path d="M12 2.5a6.8 6.8 0 0 0-4 12.3c.7.6 1.1 1.3 1.1 2.2h5.8c0-.9.4-1.6 1.1-2.2a6.8 6.8 0 0 0-4-12.3z" fill="currentColor" />
    <path d="M9.6 19.4h4.8M10.6 21.8h2.8" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
  </svg>
);

export const Triangle = ({ down }: { down?: boolean }) => (
  <svg className="triangle" viewBox="0 0 10 8" aria-hidden="true">
    <path d={down ? "M0 .5h10L5 8z" : "M0 7.5h10L5 0z"} fill="currentColor" />
  </svg>
);
