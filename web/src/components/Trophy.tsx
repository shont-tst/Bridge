/** A small cup, drawn as a shape so it looks the same on every phone. It takes the text color and is 1em tall. */
export default function Trophy({ className = "" }: { className?: string }) {
  return (
    <svg className={`trophy ${className}`} viewBox="0 0 48 48" aria-hidden="true">
      <path d="M14 8h20v3h7v5c0 6-4.6 10.5-10.4 11A10.5 10.5 0 0 1 26 31.3V36h6v4H16v-4h6v-4.7A10.5 10.5 0 0 1 17.4 27C11.6 26.5 7 22 7 16v-5h7V8zm0 7h-3v1c0 3.5 2.3 6.3 5.5 6.9A10.4 10.4 0 0 1 14 17.5V15zm20 0v2.5c0 2-.6 3.8-1.5 5.4C35.7 22.3 38 19.5 38 16v-1h-3z" />
      <rect x="13" y="41" width="22" height="3" rx="1.5" />
    </svg>
  );
}
