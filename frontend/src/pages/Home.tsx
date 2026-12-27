import { useEffect } from "react";
import { Link, useNavigate } from "react-router";
import { Hero } from "../home/Hero";
import { RecordingButtons } from "../panels/ReplayPanel";
import { ServerBanner } from "../panels/ServerBanner";
import { api } from "../services/api";
import { useReplay } from "../store/replay";
import { useServer } from "../store/server";
import { day, judgement } from "../train/text";
import { useFetched } from "../train/useFetched";

const LATEST = 5;

const WAYS = [
  { to: "/simulate", name: "Simulate", text: "Set up a race and watch it" },
  { to: "/play", name: "Play", text: "Fly against a pilot yourself" },
  { to: "/train", name: "Train", text: "Teach a new pilot and test it" },
];

export function Home() {
  return (
    <main className="home">
      <ServerBanner />
      <section className="hero">
        <Hero />
        <div className="hero-text">
          <h1>Race two jets over the Bay of Bengal</h1>
          <p>
            Each jet flies its own course of waypoints, with physics calculated 120 times a second.
            The pilot is a set of rules, a network that learned to fly, or you.
          </p>
          <nav className="ways" aria-label="Start here">
            {WAYS.map(({ to, name, text }, i) => (
              <Link key={to} to={to} className={i === 0 ? "button primary" : "button"}>
                <b>{name}</b>
                <small>{text}</small>
              </Link>
            ))}
          </nav>
        </div>
      </section>
      <div className="home-lists">
        <LatestRecordings />
        <AcceptedModels />
      </div>
    </main>
  );
}

function LatestRecordings() {
  const { list, error, loadList } = useReplay();
  const server = useServer((state) => state.state);
  const navigate = useNavigate();
  useEffect(() => {
    if (server === "online") void loadList();
  }, [server, loadList]);
  return (
    <section className="panel" aria-label="Latest recordings">
      <h2>Latest recordings</h2>
      {error !== null && server !== "offline" && <p className="error-text">{error}</p>}
      {list === null && error === null && <Waiting what="recordings" />}
      {list?.length === 0 && (
        <p className="hint">No recordings yet. Every race is recorded, so start one first.</p>
      )}
      <RecordingButtons
        list={list?.slice(0, LATEST) ?? []}
        onOpened={() => void navigate("/simulate")}
      />
      {list !== null && list.length > LATEST && (
        <p className="hint">All {list.length} recordings are on Simulate, under Replays.</p>
      )}
    </section>
  );
}

function AcceptedModels() {
  const { data: models, error } = useFetched(api.models);
  const server = useServer((state) => state.state);
  const accepted = models
    ?.filter(({ card }) => card.status === "accepted")
    .sort((a, b) => b.date.localeCompare(a.date));
  return (
    <section className="panel" aria-label="Accepted models">
      <h2>Accepted models</h2>
      {error !== null && server !== "offline" && <p className="error-text">{error}</p>}
      {accepted === undefined && error === null && <Waiting what="models" />}
      {accepted?.length === 0 && (
        <p className="hint">
          No model has beaten the tuned rules pilot yet. <Link to="/train">See all models</Link>.
        </p>
      )}
      <ul className="accepted">
        {accepted?.slice(0, LATEST).map((model) => (
          <li key={model.card.model_id}>
            <Link to={`/train/models/${model.card.model_id}`}>{model.card.model_id}</Link>
            <span>
              {judgement(model) === null ? "Evaluate again" : `Score ${judgement(model)!.score.toFixed(1)}`}
            </span>
            <small>{day(model.date)}</small>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Waiting({ what }: { what: string }) {
  const isOffline = useServer((state) => state.state === "offline");
  return isOffline ? (
    <p className="hint">Waiting for the server.</p>
  ) : (
    <p className="hint loading">Loading {what}</p>
  );
}
