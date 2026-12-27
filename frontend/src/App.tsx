import { Component, lazy, Suspense, useEffect, type ReactNode } from "react";
import { BrowserRouter, NavLink, Route, Routes, useLocation } from "react-router";
import { Home } from "./pages/Home";
import { NotFound } from "./pages/NotFound";
import { useServer, watchServer } from "./store/server";

// The map and the 3D view are large, so the start page does not wait for them.
const Simulate = lazy(() => import("./pages/Simulate").then((page) => ({ default: page.Simulate })));
const Play = lazy(() => import("./pages/Play").then((page) => ({ default: page.Play })));
const Spectate = lazy(() => import("./pages/Spectate").then((page) => ({ default: page.Spectate })));
const Train = lazy(() => import("./pages/Train").then((page) => ({ default: page.Train })));

const SERVER_TEXT = {
  checking: "Looking for the server",
  online: "Server connected",
  offline: "Server not connected",
};

const TITLES: Record<string, string> = {
  simulate: "Simulate",
  play: "Play",
  spectate: "Map",
  train: "Train",
};

/** Where the present work can be seen: "training x", "evaluation x" or "comparison x". */
function placeOf(busy: string): string {
  const [kind, name] = busy.split(" ");
  if (kind === "evaluation") return `/train/models/${name}`;
  return kind === "comparison" ? "/train/compare" : `/train/trainings/${name}`;
}

export function App() {
  useEffect(watchServer, []);
  return (
    <BrowserRouter>
      <TopBar />
      <PageGuard>
        <Suspense fallback={<p className="page-loading hint loading">Loading the page</p>}>
          <Routes>
            <Route path="/" element={<Home />} />
            <Route path="/simulate" element={<Simulate />} />
            <Route path="/play" element={<Play />} />
            <Route path="/spectate" element={<Spectate />} />
            <Route path="/train/*" element={<Train />} />
            <Route path="*" element={<NotFound />} />
          </Routes>
        </Suspense>
      </PageGuard>
    </BrowserRouter>
  );
}

function TopBar() {
  const server = useServer((state) => state.state);
  const busy = useServer((state) => state.busy);
  const { pathname } = useLocation();
  useEffect(() => {
    const title = TITLES[pathname.split("/")[1] ?? ""];
    document.title = title === undefined ? "Air-Craft" : `${title} | Air-Craft`;
  }, [pathname]);
  return (
    <header className="top">
      <NavLink to="/" className="brand" end>
        Air-Craft
      </NavLink>
      <nav aria-label="Pages">
        <NavLink to="/simulate">Simulate</NavLink>
        <NavLink to="/play">Play</NavLink>
        <NavLink to="/train">Train</NavLink>
      </nav>
      {busy !== null && (
        <NavLink to={placeOf(busy)} className="busy" title="Live flying can be slower now">
          Working: {busy}
        </NavLink>
      )}
      <span className={`server server-${server}`} role="status">
        {SERVER_TEXT[server]}
      </span>
    </header>
  );
}

/** An error in one page must not leave an empty window. */
class PageGuard extends Component<{ children: ReactNode }, { error: string | null }> {
  override state = { error: null as string | null };

  static getDerivedStateFromError(error: unknown) {
    return { error: String(error) };
  }

  override render() {
    if (this.state.error === null) return this.props.children;
    return (
      <main className="not-found">
        <h1>This page stopped working</h1>
        <p>Load it again. The server is not affected.</p>
        <p className="hint">{this.state.error}</p>
        <button type="button" className="primary" onClick={() => location.reload()}>
          Load again
        </button>
      </main>
    );
  }
}
