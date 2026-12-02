import { useEffect, useState } from "react";

export default function App() {
  const [health, setHealth] = useState("Loading...");

  useEffect(() => {
    // A 503 still carries the health body, so read JSON whatever the status.
    fetch("/api/health")
      .then((response) => response.json())
      .then((body) => setHealth(JSON.stringify(body, null, 2)))
      .catch(() => setHealth("Backend unreachable"));
  }, []);

  return (
    <main>
      <h1>Smart Office Desks</h1>
      <pre>{health}</pre>
    </main>
  );
}
