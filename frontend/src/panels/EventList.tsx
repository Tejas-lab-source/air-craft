import { useEffect, useRef } from "react";
import { useLive } from "../store/live";
import { clock, describeEvent } from "./format";

export function EventList() {
  const events = useLive((state) => state.events);
  const hasRun = useLive((state) => state.scenario !== null);
  const list = useRef<HTMLOListElement>(null);
  useEffect(() => {
    if (list.current) list.current.scrollTop = list.current.scrollHeight;
  }, [events.length]);
  return (
    <section className="panel events" aria-label="Events">
      <h2>Events</h2>
      {events.length === 0 && (
        <p className="hint">{hasRun ? "Nothing has happened yet." : "No run yet."}</p>
      )}
      <ol ref={list}>
        {events.map((event, i) => {
          const { text, isWarning } = describeEvent(event);
          return (
            <li key={i} className={isWarning ? "warning-text" : ""}>
              <time>{clock(event.sim_time_s)}</time>
              {event.aircraft !== null && <b className={`of-${event.aircraft}`}>{event.aircraft}</b>}
              <span>{text}</span>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
