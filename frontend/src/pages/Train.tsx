import { NavLink, Route, Routes } from "react-router";
import { useServer } from "../store/server";
import { Compare } from "../train/Compare";
import { ModelDetails } from "../train/ModelDetails";
import { ModelList } from "../train/ModelList";
import { NewTraining } from "../train/NewTraining";
import { TrainingDetails, Trainings } from "../train/Trainings";

export function Train() {
  const server = useServer((state) => state.state);
  return (
    <main className="train">
      <nav className="train-nav" aria-label="Models and training">
        <NavLink to="/train" end>
          Models
        </NavLink>
        <NavLink to="/train/compare">Compare</NavLink>
        <NavLink to="/train/trainings">Trainings</NavLink>
        <NavLink to="/train/new" className="button">
          New training
        </NavLink>
      </nav>
      {server === "offline" && (
        <p className="banner" role="alert">
          The server does not answer. Start it with start.cmd. This page connects by itself.
        </p>
      )}
      <Routes>
        <Route index element={<ModelList />} />
        <Route path="models/:id" element={<ModelDetails />} />
        <Route path="compare" element={<Compare />} />
        <Route path="new" element={<NewTraining />} />
        <Route path="trainings" element={<Trainings />} />
        <Route path="trainings/:id" element={<TrainingDetails />} />
        <Route path="*" element={<p className="hint">There is no page at this address.</p>} />
      </Routes>
    </main>
  );
}
