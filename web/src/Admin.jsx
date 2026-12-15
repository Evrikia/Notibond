import React, { useState, useEffect } from "react";
import { api, Modal, age } from "./common";
const initial = {
  name: "",
  country: "US",
  language: "en",
  kind: "Independent",
  format: "feed",
  url: "",
  images: false,
  enabled: true,
  verified: false,
  interval: 1800,
  trust: 90,
};
export default function Admin({ ctx }) {
  const [data, load] = useState(null),
    [tab, set] = useState("Sources"),
    [src, edit] = useState(null),
    [filter, query] = useState(""),
    [msg, error] = useState("");
  async function refresh() {
    try {
      load(await api("admin"));
    } catch (e) {
      error(e.message);
    }
  }
  useEffect(() => {
    if (ctx.user?.admin) refresh();
  }, [ctx.user]);
  async function action(path, body = {}, verb = "POST") {
    try {
      await api("admin/" + path, body, verb);
      edit(null);
      error("");
      refresh();
    } catch (e) {
      error(e.message);
    }
  }
  if (!ctx.user?.admin)
    return (
      <div className="empty">
        Administrator access required.
        {!ctx.user && <button onClick={() => ctx.show("auth")}>Sign in</button>}
      </div>
    );
  if (!data) return <p>{msg || "Loading…"}</p>;
  const options = {
    country: Object.keys(ctx.data.countries),
    language: Object.keys(ctx.data.languages),
    kind: ["Government", "Public", "Independent", "Commercial"],
    format: ["feed", "json", "sitemap", "metadata"],
  };
  return (
    <section className="admin">
      <div className="between">
        <h2>Administration</h2>
        <button className="outlined" onClick={refresh}>
          Refresh
        </button>
      </div>
      <p>
        {(data.size / 1e6).toFixed(2)} MB · {data.new} articles added or updated
        today · {Number(data.runtime).toFixed(1)}s average job time ·{" "}
        {data.sources.filter((r) => r.failures).length} failing sources
      </p>
      <div className="profileTabs">
        {["Sources", "Jobs", "Coverage", "Candidates", "Reports"].map((k) => (
          <button
            className={tab === k ? "on" : ""}
            key={k}
            onClick={() => set(k)}
          >
            {k}
          </button>
        ))}
      </div>
      {msg}
      {tab === "Sources" && (
        <>
          <div className="row">
            <input
              placeholder="Filter by name, country code or error"
              onChange={(e) => query(e.target.value)}
              value={filter}
            />
            <button className="primary" onClick={() => edit(initial)}>
              Add source
            </button>
          </div>
          {data.sources
            .filter((r) =>
              (r.name + " " + r.country + " " + (r.error || ""))
                .toLowerCase()
                .includes(filter.toLowerCase()),
            )
            .sort((a, b) => b.failures - a.failures)
            .map((r) => (
              <div className="between" key={r.id}>
                <div>
                  {r.country} · {r.name} ·{" "}
                  {r.enabled
                    ? r.verified
                      ? "Verified"
                      : "Pending"
                    : "Disabled"}
                  <small>
                    {r.error || "Last success " + age(r.last_ok)} · {r.parsed}/
                    {r.received} parsed · {r.successes}/{r.attempts} checks
                  </small>
                </div>
                <button onClick={() => edit(r)}>Edit</button>
              </div>
            ))}
        </>
      )}
      {tab === "Jobs" &&
        data.jobs.map((r) => (
          <div className="between" key={r.id}>
            {r.name} · {r.status} · {r.added} new · {r.message}
            <small>{age(r.started)}</small>
          </div>
        ))}
      {tab === "Coverage" &&
        Object.values(ctx.data.countries)
          .sort((a, b) => a.active - b.active)
          .map((d) => (
            <div className="between" key={d.name}>
              {d.name} · {d.active}/{d.registered} active · {d.articles}{" "}
              articles · {d.languages.join(", ")}
              <small>
                {d.needs_sources ? "Needs sources · " : ""}
                {age(d.latest)}
              </small>
            </div>
          ))}
      {tab === "Candidates" && (
        <>
          {!data.candidates.length && <p>No candidates pending review.</p>}
          {data.candidates.map((r) => (
            <div className="between" key={r.id}>
              {r.country} · {r.name}
              <button
                onClick={() =>
                  edit({
                    ...initial,
                    name: r.name,
                    url: r.url,
                    country: r.country,
                  })
                }
              >
                Review
              </button>
              <button onClick={() => action("dismiss/" + r.id)}>Dismiss</button>
            </div>
          ))}
        </>
      )}
      {tab === "Reports" && (
        <>
          {!data.reports.length && <p>No open reports.</p>}
          {data.reports.map((r) => (
            <div className="between" key={r.id}>
              <a href={r.url} target="_blank" rel="noreferrer">
                {r.title}
              </a>
              {r.reason}
              <button onClick={() => action("hide/" + r.id)}>Hide</button>
              <button onClick={() => action("keep/" + r.id)}>Keep</button>
            </div>
          ))}
        </>
      )}
      {src && (
        <Modal title="Source settings" close={() => edit(null)}>
          <form
            className="form"
            onSubmit={(e) => {
              e.preventDefault();
              action("sources/" + (src.id || 0), src, "PUT");
            }}
          >
            {Object.keys(initial).map((k) => (
              <label key={k}>
                {k === "interval" ? "Polling interval (seconds)" : k}
                {options[k] ? (
                  <select
                    value={src[k]}
                    onChange={(e) => edit({ ...src, [k]: e.target.value })}
                  >
                    {options[k].map((v) => (
                      <option key={v} value={v}>
                        {k === "country"
                          ? ctx.data.countries[v].name
                          : k === "language"
                            ? ctx.data.languages[v]
                            : v}
                      </option>
                    ))}
                  </select>
                ) : typeof initial[k] === "boolean" ? (
                  <input
                    type="checkbox"
                    checked={!!src[k]}
                    onChange={(e) => edit({ ...src, [k]: e.target.checked })}
                  />
                ) : (
                  <input
                    required
                    value={src[k]}
                    type={typeof initial[k] === "number" ? "number" : "text"}
                    onChange={(e) => edit({ ...src, [k]: e.target.value })}
                  />
                )}
              </label>
            ))}
            {msg}
            <button className="primary">Save source</button>
          </form>
        </Modal>
      )}
    </section>
  );
}
