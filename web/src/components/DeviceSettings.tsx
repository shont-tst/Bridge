import { useEffect, useState } from "react";
import { deviceName } from "../connection";
import { checkSpeedNow, offlineReady, offlineSupported, onOfflineProgress, onSpeedChecked, SLOWER, speedVsServer } from "../offline";
import { WhereItRunsInfo } from "./Explain";
import type { Prefs } from "../prefs";

/** Choices kept on this phone or tablet only: they change nothing for the other players. */
export default function DeviceSettings({ prefs, onPrefs }: { prefs: Prefs; onPrefs: (p: Partial<Prefs>) => void }) {
  return (
    <>
      <h3>On this device</h3>
      <label className="toggle">
        <input type="checkbox" checked={prefs.dealAnimation} onChange={(e) => onPrefs({ dealAnimation: e.target.checked })} />
        <span>
          <strong>Dealing animation</strong>
          <br />
          <span className="muted">Off when Reduce Motion is on.</span>
        </span>
      </label>
      <label className="toggle">
        <input type="checkbox" checked={prefs.largeText} onChange={(e) => onPrefs({ largeText: e.target.checked })} />
        <span>
          <strong>Larger text</strong>
          <br />
          <span className="muted">Bigger names, bids, hints and points.</span>
        </span>
      </label>
      <label className="toggle">
        <input type="checkbox" checked={prefs.fourColour} onChange={(e) => onPrefs({ fourColour: e.target.checked })} />
        <span>
          <strong>Four-color suits</strong>
          <br />
          <span className="muted">Spades black, hearts red, diamonds blue, clubs green.</span>
        </span>
      </label>
      <label className="toggle">
        <input type="checkbox" checked={prefs.reviewAll} onChange={(e) => onPrefs({ reviewAll: e.target.checked })} />
        <span>
          <strong>Close calls in review</strong>
          <br />
          <span className="muted">Also list close calls and unlucky cards, not just mistakes.</span>
        </span>
      </label>
      <WhereItRuns />
    </>
  );
}

/** "This iPhone thinks at 1.5× the server's speed.", from the latest speed check (offline.ts). Near the cutoff (1×) it
 * shows two decimals, so 0.97× never reads as 1× beside "The server plays the bots". */
export function speedLine(ratio: number, device: string): string {
  const r = Math.abs(ratio - 1 / SLOWER) < 0.1 ? Math.round(ratio * 100) / 100 : Math.round(ratio * 10) / 10;
  return r < 0.1 ? `This ${device} thinks at under 0.1× the server's speed.` : `This ${device} thinks at ${r}× the server's speed.`;
}

/** Where the bots, hints and review run, chosen by the app from the speed check (as the app opens, at a table an hour on, and when the charger goes in or out): shown, not a switch. */
function WhereItRuns() {
  const [ready, setReady] = useState(offlineReady);
  const [got, setGot] = useState(0);
  const [speed, setSpeed] = useState(speedVsServer);
  const [again, setAgain] = useState<"checking" | "failed" | null>(null);
  const device = deviceName() || "device";
  useEffect(() => onSpeedChecked(() => setSpeed(speedVsServer())), []);
  useEffect(() => {
    const off = onOfflineProgress((done) => {
      setGot(done);
      if (done >= 1) setReady(offlineReady());
    });
    return () => void off();
  }, []);
  if (!offlineSupported()) return null;
  const fast = speed != null && speed >= 1 / SLOWER;
  // Check again: a new speed check right away (one also runs as the app opens, at a table an hour on, and when the charger goes in or out)
  const recheck = () => {
    setAgain("checking");
    void checkSpeedNow().then((ok) => {
      setSpeed(speedVsServer());
      setAgain(ok ? null : "failed");
    });
  };
  return (
    <div className="where-runs">
      <strong>Bots and hints</strong> <WhereItRunsInfo device={device} />
      <br />
      <span className="muted">
        {speed == null
          ? `The server plays the bots until this ${device} checks its speed, a few seconds after the app opens.`
          : fast
            ? `${speedLine(speed, device)} It plays the bots, hints and review itself. With other people at the table, the server plays the bots.`
            : `${speedLine(speed, device)} The server plays the bots, hints and review while it has room.`}{" "}
        {again === "checking" ? (
          "Checking…"
        ) : (
          <>
            {again === "failed" && "Couldn't check. "}
            <button className="link" onClick={recheck}>
              {speed == null ? "Check now" : "Check again"}
            </button>
          </>
        )}
      </span>
      <br />
      <span className="muted">
        {ready ? "Ready to play without internet." : `Getting ready to play without internet… ${Math.round(got * 100)}%`}
      </span>
    </div>
  );
}
