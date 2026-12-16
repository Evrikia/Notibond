import { label as trLabel } from "./i18n";
import React, { useState, useEffect, useRef } from "react";
import {
  X,
  Check,
  Search,
  Globe2,
  ChevronDown,
  ArrowUpRight,
  Bookmark,
  Share2,
  Ellipsis,
  Languages,
  ExternalLink,
  Flag as Report,
  Layers,
  Clock3,
  Radio,
  MapPin,
} from "lucide-react";
import { Flag } from "./World";
export const read = (k, def) => {
  try {
    return JSON.parse(localStorage.getItem("nb:" + k)) ?? def;
  } catch {
    return def;
  }
};
export const write = (k, val) =>
  localStorage.setItem("nb:" + k, JSON.stringify(val));
export async function api(path, data, method) {
  const res = await fetch("/api/" + path, {
    method: method || (data ? "POST" : "GET"),
    headers: { "Content-Type": "application/json", "X-Notibond": "1" },
    body: data ? JSON.stringify(data) : undefined,
  });
  const d = await res.json().catch(() => ({}));
  if (!res.ok)
    throw new Error(
      typeof d.detail === "string"
        ? d.detail
        : d.detail?.[0]?.msg || "Unable to complete request. Please retry.",
    );
  return d;
}
export function age(time) {
  if (!time) return "Never";
  const dt = Math.max(0, Date.now() / 1000 - time);
  return dt < 60
    ? "Just now"
    : dt < 3600
      ? Math.floor(dt / 60) + " min ago"
      : dt < 86400
        ? Math.floor(dt / 3600) + "h ago"
        : Math.floor(dt / 86400) + "d ago";
}
export const date = (t) =>
  new Date(t * 1000).toLocaleString(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  });
export const toggle = (list, item) =>
  list.includes(item) ? list.filter((v) => v !== item) : [...list, item];
export function Modal({ title, close, children, wide = false }) {
  const ref = useRef();
  useEffect(() => {
    const el = ref.current;
    el.showModal();
    return () => el.close();
  }, []);
  return (
    <dialog
      ref={ref}
      onCancel={close}
      onMouseDown={(e) => {
        if (e.target === ref.current) close();
      }}
      className={wide ? "wide" : ""}
      aria-label={title}
    >
      <div className="inside">
        <div className="modalHead">
          <h2>{title}</h2>
          <button className="icon" onClick={close} aria-label="Close">
            <X />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  );
}

function fold(input) {
  return input.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().trim();
}
const regionLabels = {};
function countryText(data, k) {
  const aliases = {
    GB: "Britain UK",
    US: "USA America",
    AE: "UAE",
    TR: "Turkey",
    KR: "Korea",
    CN: "PRC",
    AM: "Հայաստան",
    CZ: "Czech Republic",
    TW: "Taiwan",
    CD: "Democratic Republic of the Congo",
  };
  const lang = document.documentElement.lang || "en";
  if (!regionLabels[lang])
    regionLabels[lang] = new Intl.DisplayNames([lang], { type: "region" });
  const native = regionLabels[lang].of(k);
  return fold([data[k].name, native, aliases[k], k].join(" "));
}

export function Coverage({ data, close, onPick }) {
  const [q, setQ] = useState("");
  const [locale, setLocale] = useState("");
  const { countries, languages } = data;
  const available = data.sources.filter((r) => r.total);
  const countryKeys = Object.fromEntries(
    Object.keys(countries).map((k) => [k, countryText(countries, k)]),
  );
  const active = available.filter((r) => r.active);
  const languageKeys = [...new Set(available.flatMap((r) => r.languages))].sort(
    (a, b) => languages[a].localeCompare(languages[b]),
  );
  const words = fold(q).split(/\s+/);
  const rows = available
    .filter((r) => {
      if (locale && !r.languages.includes(locale)) return false;
      const key = fold(
        [
          r.name,
          countryKeys[r.country],
          ...r.languages.map((k) => languages[k]),
          r.kind,
        ].join(" "),
      );
      return words.every((w) => key.includes(w));
    })
    .sort(
      (a, b) =>
        countries[a.country].name.localeCompare(countries[b.country].name) ||
        b.active - a.active ||
        a.name.localeCompare(b.name),
    );
  return (
    <Modal title={trLabel("Source coverage")} close={close} wide>
      <p>
        {active.length} {trLabel("active feeds")} ·{" "}
        {new Set(active.map((r) => r.country)).size}{" "}
        {trLabel("countries and territories")} ·{" "}
        {new Set(active.flatMap((r) => r.languages)).size}{" "}
        {trLabel("languages")}
      </p>
      <div className="directoryControls">
        <label className="search">
          <Search />
          <input
            type="search"
            placeholder={trLabel("Find a country or publisher")}
            aria-label={trLabel("Find a country or publisher")}
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
        </label>
        <select
          value={locale}
          onChange={(e) => setLocale(e.target.value)}
          aria-label={trLabel("Original language")}
        >
          <option value="">{trLabel("All languages")}</option>
          {languageKeys.map((k) => (
            <option key={k} value={k}>
              {languages[k]}
            </option>
          ))}
        </select>
      </div>
      <small aria-live="polite">
        {rows.length} {trLabel("feeds with articles")}
      </small>
      <div className="coverage" key={q + locale}>
        {rows.length === 0 && <p>{trLabel("No matching feeds")}</p>}
        {rows.map((r) => (
          <button key={r.id} onClick={() => onPick(r.id, locale)}>
            <Flag code={r.country} lazy />
            <div>
              <span dir="auto">{r.name}</span>
              <small>
                {countries[r.country].name} · {r.kind} ·{" "}
                {r.languages.map((k) => languages[k]).join(", ")}
              </small>
            </div>
            <small>
              {r.total} {trLabel("articles")}
              <br />
              {r.active ? age(r.latest) : trLabel("Inactive")}
            </small>
          </button>
        ))}
      </div>
    </Modal>
  );
}

export function CountryPicker({
  data,
  initial,
  apply,
  close,
  about,
  showScope = true,
}) {
  const [q, query] = useState(""),
    [draft, set] = useState(initial),
    [scope, setScope] = useState(about);
  const keys = Object.keys(data)
    .filter((k) => countryText(data, k).includes(fold(q)))
    .sort(
      (a, b) =>
        +!!data[b].active - +!!data[a].active ||
        data[a].name.localeCompare(data[b].name),
    );
  return (
    <Modal title={trLabel("Select countries")} close={close} wide>
      {showScope && (
        <div className="switch full">
          <button
            className={!scope ? "on" : ""}
            onClick={() => setScope(false)}
          >
            {trLabel("Published in")}
          </button>
          <button className={scope ? "on" : ""} onClick={() => setScope(true)}>
            {trLabel("Stories about")}
          </button>
        </div>
      )}
      <label className="search">
        <Search />
        <input
          placeholder={trLabel("Search countries")}
          value={q}
          onChange={(e) => query(e.target.value)}
          autoFocus
        />
      </label>
      <div className="between">
        <button
          className="link"
          onClick={() =>
            set(q ? [...new Set([...draft, ...keys])] : Object.keys(data))
          }
        >
          Select all{q ? " matches" : ""}
        </button>
        <button onClick={() => set([])}>{trLabel("Clear selection")}</button>
      </div>
      <div className="countryList">
        {keys.map((k) => (
          <button
            className={draft.includes(k) ? "chosen" : ""}
            key={k}
            onClick={() => set(toggle(draft, k))}
          >
            <Flag code={k} lazy />
            <span>
              {data[k].name}
              {!scope && (
                <small>
                  {data[k].articles
                    ? data[k].active +
                      " " +
                      trLabel(
                        data[k].active === 1 ? "active feed" : "active feeds",
                      ) +
                      " · " +
                      data[k].articles.toLocaleString() +
                      " " +
                      trLabel("articles")
                    : trLabel("No stories yet")}
                </small>
              )}
            </span>
            <i>{draft.includes(k) && <Check />}</i>
          </button>
        ))}
        {!keys.length && <p>No countries found.</p>}
      </div>
      <div className="between bottom">
        <span>
          {draft.length && draft.length < Object.keys(data).length
            ? draft.length + " selected"
            : trLabel("All countries")}
        </span>
        <button
          className="primary"
          onClick={() => {
            apply(
              draft.length === Object.keys(data).length ? [] : draft,
              scope,
            );
            close();
          }}
        >
          {trLabel("Apply selection")}
        </button>
      </div>
    </Modal>
  );
}
export function Categories({ list, selected, change }) {
  return (
    <div className="chips">
      {list.map((x) => (
        <button
          key={x}
          className={selected.includes(x) ? "on" : ""}
          onClick={() => change(toggle(selected, x))}
        >
          {trLabel(x)}
        </button>
      ))}
    </div>
  );
}
export function Filters({ data, current, apply, close }) {
  const [f, set] = useState(current);
  const update = (key, value) => set({ ...f, [key]: value });
  const src = data.sources
    .filter((x) => x.total)
    .sort((a, b) => a.name.localeCompare(b.name));
  const langs = [...new Set(src.flatMap((x) => x.languages))].sort((a, b) =>
    data.languages[a].localeCompare(data.languages[b]),
  );
  return (
    <Modal title={trLabel("Filters")} close={close}>
      <div className="form">
        <label>{trLabel("Categories")}</label>
        <Categories
          list={data.categories}
          selected={f.categories}
          change={(v) => update("categories", v)}
        />
        <label>
          {trLabel("Publisher")}
          <select
            value={f.source}
            onChange={(e) => update("source", +e.target.value)}
          >
            <option value="0">{trLabel("All sources")}</option>
            {src.map((x) => (
              <option value={x.id} key={x.id}>
                {x.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          {trLabel("Original language")}
          <select
            value={f.language}
            onChange={(e) => update("language", e.target.value)}
          >
            <option value="">{trLabel("All languages")}</option>
            {langs.map((k) => (
              <option value={k} key={k}>
                {data.languages[k]}
              </option>
            ))}
          </select>
        </label>
        <div className="pair">
          {["from", "to"].map((k) => (
            <label key={k}>
              {trLabel(k === "from" ? "From" : "To")}
              <input
                type="date"
                value={f[k]}
                onChange={(e) => update(k, e.target.value)}
              />
            </label>
          ))}
        </div>
        {f.from && f.to && f.from > f.to && (
          <small>Choose an end date after the start date.</small>
        )}
        <div className="between bottom">
          <button
            onClick={() => {
              apply(null);
              close();
            }}
          >
            {trLabel("Reset filters")}
          </button>
          <button
            disabled={!!(f.from && f.to && f.from > f.to)}
            className="primary"
            onClick={() => {
              apply(f);
              close();
            }}
          >
            {trLabel("Apply filters")}
          </button>
        </div>
      </div>
    </Modal>
  );
}
const colors = {
  Business: "#49d7c5",
  Sports: "#f6aa55",
  Culture: "#e591fc",
  Technology: "#b49aff",
  Environment: "#54d3a0",
  Health: "#fa88a3",
  Science: "#69d0fb",
  Economics: "#45d6ba",
};
export function Photo({ r }) {
  const [bad, set] = useState(false);
  return r.photo && !bad ? (
    <img
      loading="lazy"
      src={"/photo/" + r.id}
      alt=""
      onError={() => set(true)}
    />
  ) : (
    <div className="fallback" style={{ "--hue": ((r.source * 31) % 115) - 45 }}>
      <Globe2 />
      <b>{r.publisher}</b>
    </div>
  );
}
export function Card({ r, ctx }) {
  const { data, saved, save, share, open, detail } = ctx;
  const marked = saved.some((x) => x.id === r.id);
  return (
    <article className="card">
      <div className="visual">
        <button
          className="imageButton"
          onClick={() => detail(r)}
          aria-label={"Details for " + r.title}
        >
          <Photo r={r} />
        </button>
        <span className="tag">
          <Flag code={r.country} />
          {data.countries[r.country].name}
        </span>
        <button
          title={trLabel(marked ? "Remove bookmark" : "Save article")}
          aria-label={trLabel(marked ? "Remove bookmark" : "Save article")}
          className={"bookmark icon " + (marked ? "marked" : "")}
          onClick={() => save(r)}
        >
          <Bookmark fill={marked ? "currentColor" : "none"} />
        </button>
      </div>
      <div className="copy">
        <div className="meta">
          <strong style={{ "--tone": colors[r.category] || "#66adff" }}>
            {trLabel(r.category)}
          </strong>
          <i />
          <time title={date(r.published)}>{age(r.published)}</time>
          <i />
          {data.languages[r.language]}
        </div>
        <h3 dir="auto">
          <button dir="auto" onClick={() => detail(r)}>
            {r.title}
          </button>
        </h3>
        {r.summary ? (
          <p dir="auto">{r.summary}</p>
        ) : (
          <p>Full story available from {r.publisher}.</p>
        )}
        <div className="cardFoot">
          <a
            title="Open original article"
            onClick={() => open(r)}
            href={r.url}
            target="_blank"
            rel="noopener noreferrer"
          >
            {r.publisher}
            <ArrowUpRight />
          </a>
          {r.related > 0 && (
            <button title="Related coverage" onClick={() => detail(r)}>
              <Layers />+{r.related}
            </button>
          )}
          <button
            aria-label={trLabel("Share article")}
            title="Share"
            className="icon"
            onClick={() => share(r)}
          >
            <Share2 />
          </button>
        </div>
      </div>
    </article>
  );
}
export function Detail({ r, ctx, close }) {
  const [related, set] = useState([]),
    [translation, tr] = useState(null),
    [busy, spin] = useState(false);
  const { data, pref, share, open, save, saved, notify, detail } = ctx;
  useEffect(() => {
    if (r.related)
      api("event/" + r.event)
        .then(set)
        .catch((e) => notify(e.message));
  }, [r.id]);
  async function translate() {
    if (translation) return tr(null);
    spin(true);
    try {
      tr(await api("translate/" + r.id + "/" + pref.translate, {}));
    } catch (e) {
      notify(e.message);
    } finally {
      spin(false);
    }
  }
  return (
    <Modal title={r.publisher} close={close} wide>
      <div className="story">
        <div className="inline">
          <Flag code={r.country} />
          {data.countries[r.country].name} · {r.kind} ·{" "}
          {data.languages[r.language]}
        </div>
        <h2 dir="auto">{translation?.title || r.title}</h2>
        <small>
          {date(r.published)} · {r.category}
        </small>
        {r.photo === 1 && <Photo r={r} />}
        {translation && (
          <strong>
            Machine translation · {data.languages[pref.translate]}
          </strong>
        )}
        <p dir="auto">{translation?.summary || r.summary}</p>
        {!!r.mentions.length && (
          <small>
            Places mentioned ·{" "}
            {r.mentions.map((k) => data.countries[k].name).join(", ")}
          </small>
        )}
        <div className="row">
          <a
            className="primary"
            href={r.url}
            target="_blank"
            rel="noopener noreferrer"
            onClick={() => open(r)}
          >
            {trLabel("Read original")} <ExternalLink />
          </a>
          <button
            className="icon"
            title={trLabel("Save article")}
            onClick={() => save(r)}
          >
            <Bookmark
              fill={saved.some((x) => x.id === r.id) ? "currentColor" : "none"}
            />
          </button>
          <button title="Share" className="icon" onClick={() => share(r)}>
            <Share2 />
          </button>
        </div>
        <div className="between">
          {r.language !== pref.translate &&
            (data.translation ? (
              <button onClick={translate} disabled={busy}>
                <Languages />
                {translation
                  ? "Original"
                  : busy
                    ? "Translating…"
                    : "Translate to " + data.languages[pref.translate]}
              </button>
            ) : (
              <a
                className="inline"
                target="_blank"
                rel="noreferrer"
                href={
                  "https://translate.google.com/translate?sl=auto&tl=" +
                  pref.translate +
                  "&u=" +
                  encodeURIComponent(r.url)
                }
              >
                <Languages />
                Google Translate <ArrowUpRight />
              </a>
            ))}
          <button onClick={() => ctx.report(r)}>
            <Report />
            {trLabel("Report")}
          </button>
        </div>
        {related.length > 1 && (
          <>
            <h3>More coverage</h3>
            {related
              .filter((x) => x.id !== r.id)
              .map((x) => (
                <button
                  className="related"
                  key={x.id}
                  onClick={() => detail(x)}
                >
                  {x.publisher} · {x.title}
                </button>
              ))}
          </>
        )}
      </div>
    </Modal>
  );
}
