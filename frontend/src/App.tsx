import { useEffect } from "react";
import { BrowserRouter, NavLink, Route, Routes } from "react-router";
import { Play } from "./pages/Play";
import { Simulate } from "./pages/Simulate";
import { Spectate } from "./pages/Spectate";
import { Unfinished } from "./pages/Unfinished";
import { useServer, watchServer } from "./store/server";

const SERVER_TEXT = {
  checking: "Looking for the server",
  online: "Server connected",
  offline: "Server not connected",
};

export function App() {
  const server = useServer((state) => state.state);
  useEffect(watchServer, []);
  return (
    <BrowserRouter>
      <header className="top">
        <NavLink to="/" className="brand" end>
          Air-Craft
        </NavLink>
        <nav>
          <NavLink to="/simulate">Simulate</NavLink>
          <NavLink to="/play">Play</NavLink>
          <NavLink to="/train">Train</NavLink>
        </nav>
        <span className={`server server-${server}`}>{SERVER_TEXT[server]}</span>
      </header>
      <Routes>
        <Route
          path="/"
          element={
            <Unfinished
              title="Air-Craft"
              text="Two F-16s race over the Bay of Bengal, with real flight physics. This start page is not finished yet. Simulate and Play work already."
            />
          }
        />
        <Route path="/simulate" element={<Simulate />} />
        <Route path="/play" element={<Play />} />
        <Route path="/spectate" element={<Spectate />} />
        <Route
          path="/train"
          element={
            <Unfinished
              title="Models and training"
              text="Train and compare AI pilots. This page is not finished yet. The command line can do it already."
            />
          }
        />
        <Route
          path="*"
          element={<Unfinished title="Page not found" text="There is no page at this address." />}
        />
      </Routes>
    </BrowserRouter>
  );
}
