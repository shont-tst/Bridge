import { Component, type ReactNode } from "react";
import { loadToken } from "../account";
import { loadSession, markAtTable, saveSession } from "../connection";
import { noteError } from "../diag";
import { autoReport } from "../report";
import { reloadLatest } from "../update";

/** When a screen fails to draw, React takes the whole app off the page. This shows a way back instead of an empty
 * page, and reports it (signed in only, as any automatic report). */
export default class Oops extends Component<{ children: ReactNode }, { failed: boolean; busy: boolean }> {
  state = { failed: false, busy: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch(error: unknown) {
    const what = String((error as Error)?.message || error).slice(0, 100);
    noteError("screen", what);
    autoReport(`a screen failed to draw (${what})`);
  }

  reload = () => {
    this.setState({ busy: true });
    void reloadLatest();
  };

  // For when the same table fails again after a reload: Your tables still leads back to it.
  home = () => {
    const s = loadSession();
    markAtTable(false);
    if (s && !loadToken() && !s.local && !s.replay) saveSession(null); // a guest would open at that table again
    location.replace("/");
  };

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <main className="oops" role="alert">
        <h2>Something went wrong</h2>
        <p>Reload to carry on where you were.</p>
        <button className="primary" disabled={this.state.busy} onClick={this.reload}>
          {this.state.busy ? "Reloading…" : "Reload"}
        </button>
        <button className="link" onClick={this.home}>
          Home screen
        </button>
      </main>
    );
  }
}
