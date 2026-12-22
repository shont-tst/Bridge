import { BackIcon } from "./Icons";

/** The way back at the top left of a page or a pop-up: a drawn arrow and the name of the place it goes to. */
export default function BackLink({ to, onClick }: { to: string; onClick: () => void }) {
  return (
    <button className="back-link" onClick={onClick}>
      <BackIcon />
      {to}
    </button>
  );
}
