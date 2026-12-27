import { Link } from "react-router";

export function NotFound() {
  return (
    <main className="not-found">
      <h1>Page not found</h1>
      <p>There is no page at this address.</p>
      <Link className="button primary" to="/">
        Go to the start page
      </Link>
    </main>
  );
}
