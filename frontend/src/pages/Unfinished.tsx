import { Link } from "react-router";

interface Props {
  title: string;
  text: string;
}

/** For pages that have an address already, but no content yet. */
export function Unfinished({ title, text }: Props) {
  return (
    <main className="unfinished">
      <h1>{title}</h1>
      <p>{text}</p>
      <Link className="button primary" to="/simulate">
        Go to Simulate
      </Link>
    </main>
  );
}
