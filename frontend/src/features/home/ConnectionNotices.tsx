import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ApiError, apiFetch } from "@/api/client";
import type { components } from "@/api/schema";
import { useJobChoices } from "@/features/assistant/api";
import { prepareMikasa } from "@/features/assistant/prepared";
import { Button } from "@/components/ui/button";

type Notice = components["schemas"]["NoticeOut"];
type Connection = components["schemas"]["ConnectionOut"];
type Acceptance = components["schemas"]["AcceptanceOut"];

const KEY = ["connections", "notices"] as const;

function problem(error: unknown): string {
  return error instanceof ApiError
    ? error.message
    : "That did not work. Please try again.";
}

const forJob = (c: Connection) => `${c.job.title} at ${c.job.company}`;

/** What Mikasa is asked, in the person's words: only a draft comes back, never a sent message. */
function messageRequest(c: Connection): string {
  return `Write a LinkedIn message to ${c.contact_name} for ${forJob(c)}. They accepted my connection request.`;
}

function Unmatched({ acceptance, act }: { acceptance: Acceptance; act: Act }) {
  const jobs = useJobChoices(true);
  const [job, setJob] = useState("");
  return (
    <span className="flex flex-wrap items-center gap-2">
      <select
        aria-label={`Job for ${acceptance.name}`}
        className="rounded-lg border border-slate bg-background px-2 py-1 text-sm"
        value={job}
        onChange={(e) => setJob(e.target.value)}
      >
        <option value="">Pick a job</option>
        {(jobs.data ?? []).map((j) => (
          <option key={j.id} value={j.id}>
            {j.title} at {j.company_name}
          </option>
        ))}
      </select>
      <Button
        type="button"
        size="sm"
        variant="outline"
        disabled={job === ""}
        onClick={() =>
          act({
            path: `acceptances/${acceptance.id}/resolve`,
            json: { job_ref: `job:${job}` },
          })
        }
      >
        Record it
      </Button>
    </span>
  );
}

type Act = (call: { path: string; json?: unknown; then?: () => void }) => void;

/** Home notices for connection requests (005 FR-011, FR-014..FR-016): an accepted request asks to
 * send the message; one Pending more than 7 days asks whether to keep waiting; one Accepted more
 * than 7 days with no message asks once more; an acceptance email the check could not match asks
 * which request it was, or for which job. Names and headlines come from an email, so they are shown as plain text only. */
export function ConnectionNotices() {
  const client = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const notices = useQuery({
    queryKey: KEY,
    queryFn: () => apiFetch<Notice[]>("/connections/notices"),
    refetchOnWindowFocus: false,
  });
  const run = useMutation({
    mutationFn: ({
      path,
      json,
    }: {
      path: string;
      json?: unknown;
      then?: () => void;
    }) => apiFetch(`/connections/${path}`, { method: "POST", json }),
    onSuccess: (_, { then }) => {
      setError(null);
      then?.();
      void client.invalidateQueries({ queryKey: ["connections"] });
      void client.invalidateQueries({ queryKey: ["jobs"] });
    },
    onError: (e) => setError(problem(e)),
  });
  const act: Act = (call) => run.mutate(call);

  const items = notices.data ?? [];
  if (items.length === 0) return null;
  return (
    <section
      aria-label="Connection requests"
      className="space-y-2 rounded-lg bg-surface px-4 py-3 text-sm"
    >
      {error && (
        <p role="alert" className="text-danger">
          {error}
        </p>
      )}
      <ul className="space-y-3">
        {items.map((n) => {
          const c = n.connection;
          const a = n.acceptance;
          if (n.kind === "accepted" && c) {
            return (
              <li
                key={`accepted-${c.id}`}
                className="flex flex-wrap items-center gap-2"
              >
                <span>
                  {c.contact_name} accepted your connection request ({forJob(c)}
                  ): send your message?
                </span>
                <Button
                  type="button"
                  size="sm"
                  onClick={() =>
                    act({
                      path: `${c.id}/notice-answered`,
                      json: { kind: "accepted" },
                      then: () => prepareMikasa({ text: messageRequest(c) }),
                    })
                  }
                >
                  Write the message
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() =>
                    act({
                      path: `${c.id}/notice-answered`,
                      json: { kind: "accepted" },
                    })
                  }
                >
                  Not now
                </Button>
              </li>
            );
          }
          if (n.kind === "waiting" && c) {
            const status = (to: "accepted" | "gave_up") =>
              act({ path: `${c.id}/status`, json: { status: to } });
            return (
              <li
                key={`waiting-${c.id}`}
                className="flex flex-wrap items-center gap-2"
              >
                <span>
                  {c.contact_name} has not answered your connection request (
                  {forJob(c)}) for {c.days_since_change} days: still waiting?
                </span>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => act({ path: `${c.id}/keep-waiting` })}
                >
                  Keep waiting
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => status("accepted")}
                >
                  Accepted
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  onClick={() => status("gave_up")}
                >
                  Gave up
                </Button>
              </li>
            );
          }
          if (n.kind === "accepted_stale" && c) {
            return (
              <li
                key={`stale-${c.id}`}
                className="flex flex-wrap items-center gap-2"
              >
                <span>
                  {c.contact_name} accepted {c.days_since_change} days ago (
                  {forJob(c)}) and no message is recorded.
                </span>
                <Button
                  type="button"
                  size="sm"
                  onClick={() =>
                    act({
                      path: `${c.id}/notice-answered`,
                      json: { kind: "accepted_stale" },
                      then: () => prepareMikasa({ text: messageRequest(c) }),
                    })
                  }
                >
                  Write the message
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  onClick={() =>
                    act({ path: `${c.id}/status`, json: { status: "gave_up" } })
                  }
                >
                  Gave up
                </Button>
              </li>
            );
          }
          if (a === null) return null;
          return (
            <li key={`acceptance-${a.id}`} className="space-y-1">
              <p>
                {a.name} accepted your connection request
                {a.headline ? ` (${a.headline})` : ""}:{" "}
                {a.outcome === "ambiguous"
                  ? "which request was it?"
                  : "record it for a job?"}
              </p>
              <div className="flex flex-wrap items-center gap-2">
                {a.outcome === "ambiguous" ? (
                  a.candidates.map((cand) => (
                    <Button
                      key={cand.id}
                      type="button"
                      size="sm"
                      variant="outline"
                      onClick={() =>
                        act({
                          path: `acceptances/${a.id}/resolve`,
                          json: { connection_id: cand.id },
                        })
                      }
                    >
                      {forJob(cand)}
                    </Button>
                  ))
                ) : (
                  <Unmatched acceptance={a} act={act} />
                )}
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  onClick={() => act({ path: `acceptances/${a.id}/dismiss` })}
                >
                  Dismiss
                </Button>
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
