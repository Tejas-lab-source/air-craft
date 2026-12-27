import { useEffect, useRef } from "react";
import { useMoment } from "../store/clock";
import { useReplay } from "../store/replay";
import { useShown } from "../store/shown";
import { clock, describeEvent } from "./format";

export function EventList() {
  const { mode, events } = useShown();
  const time = useMoment()?.state.sim_time_s ?? 0;
  const jump = useReplay((state) => state.jump);
  const past = mode === "replay" ? events.filter((event) => event.sim_time_s <= time) : events;
  const list = useRef<HTMLOListElement>(null);
  useEffect(() => {
    // Keep the newest event in view. In a replay, the later ones stand below it.
    const newest = list.current?.children[past.length - 1] as HTMLElement | undefined;
    if (newest && list.current) {
      list.current.scrollTop = newest.offsetTop - list.current.clientHeight + newest.offsetHeight;
    }
  }, [past.length]);
  return (
    <section className="panel events" aria-label="Events">
      <h2>Events</h2>
      {events.length === 0 && (
        <p className="hint">{mode === "setup" ? "Events appear here when a race starts." : "Nothing has happened yet."}</p>
      )}
      <ol ref={list}>
        {events.map((event, i) => {
          const { text, isWarning } = describeEvent(event);
          const content = (
            <>
              <time>{clock(event.sim_time_s)}</time>
              {event.aircraft !== null && <b className={`of-${event.aircraft}`}>{event.aircraft}</b>}
              <span>{text}</span>
            </>
          );
          const style = `${isWarning ? "warning-text" : ""} ${i < past.length ? "" : "later"}`;
          return (
            <li key={i} className={style}>
              {mode === "replay" ? (
                <button type="button" title="Jump here" onClick={() => jump(event.sim_time_s)}>
                  {content}
                </button>
              ) : (
                content
              )}
            </li>
          );
        })}
      </ol>
    </section>
  );
}
