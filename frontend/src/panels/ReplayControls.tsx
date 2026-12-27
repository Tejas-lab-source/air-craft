import { useMoment } from "../store/clock";
import { replayTime, useReplay, type ReplayState } from "../store/replay";
import { clock, describeEvent } from "./format";
import { Speeds } from "./RunControls";

const ARROW_S = 5;
const replayNow = (state: ReplayState) => Number(replayTime(state).toFixed(1));

export function ReplayControls() {
  const { recording, isPlaying, speed, play, pause, jump, setSpeed, close } = useReplay();
  useMoment(); // draws this again 10 times a second
  // Not the time of that moment, which is a little old: a second key press would start from it.
  const time = useReplay(replayNow);
  if (recording === null) return null;
  const { events, end_s } = recording;
  return (
    <>
      <button type="button" className="primary" onClick={isPlaying ? pause : play}>
        {isPlaying ? "Pause" : "Play"}
      </button>
      <output className="run-clock">{clock(time)}</output>
      <div className="timeline">
        <input
          type="range"
          aria-label="Time"
          aria-valuetext={clock(time)}
          min={0}
          max={end_s}
          step={0.1}
          value={Math.min(time, end_s)}
          onChange={(event) => jump(Number(event.target.value))}
          onKeyDown={(event) => {
            const side = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
            if (side === undefined) return;
            event.preventDefault();
            jump(time + side * ARROW_S);
          }}
        />
        <div className="event-marks">
          {events.map((event, i) => {
            const { text, isWarning } = describeEvent(event);
            const title = `${clock(event.sim_time_s)} ${event.aircraft ?? ""} ${text}`;
            return (
              <button
                key={i}
                type="button"
                title={title}
                aria-label={`Jump to ${title}`}
                className={`of-${event.aircraft ?? "none"} ${isWarning ? "mark-warning" : ""}`}
                style={{ left: `${(100 * event.sim_time_s) / end_s}%` }}
                onClick={() => jump(event.sim_time_s)}
              />
            );
          })}
        </div>
      </div>
      <span className="hint">{clock(end_s)}</span>
      <Speeds value={speed} onChoose={setSpeed} />
      <button type="button" onClick={close}>
        Close replay
      </button>
    </>
  );
}
