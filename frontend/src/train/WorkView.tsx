import { api } from "../services/api";
import type { Work } from "../types";
import { duration } from "./text";
import { useFetched } from "./useFetched";

const EVERY_MS = 1000;

export const useWork = () => useFetched(api.work, EVERY_MS).data;

/** How far an evaluation or comparison is. */
export function WorkView({ work }: { work: Work }) {
  const { done, total, seconds } = work;
  const left = done > 3 ? (seconds / done) * (total - done) : null;
  return (
    <div className="work" role="status">
      <progress value={done} max={total || 1} />
      <p>
        {total === 0 ? "Starting" : `${done} of ${total} flights`}
        {left !== null && done < total && `, about ${duration(left)} left`}
        {total > 0 && done === total && ", writing the result"}
      </p>
    </div>
  );
}
