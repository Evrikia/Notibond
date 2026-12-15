import { label as trLabel } from "./i18n";
import React, { useState, useEffect, useRef } from "react";
import { createRoot } from "react-dom/client";
import {
  Compass,
  UserRound,
  Sun,
  Moon,
  Search,
  Globe2,
  Shuffle,
  Clock3,
  Flame,
  RefreshCw,
  SlidersHorizontal,
  LayoutGrid,
  List,
  ChevronDown,
  ChevronRight,
  X,
  Bookmark,
  ArrowRight,
  Check,
  Copy,
  Share2,
  ChartNoAxesCombined,
  MapPin,
  Radio,
  LogIn,
  TrendingUp,
  LoaderCircle,
} from "lucide-react";
import "@fontsource-variable/inter/index.css";
import "@fontsource-variable/manrope/index.css";
import "flag-icons/css/flag-icons.min.css";
import "./style.css";
import {
  api,
  read,
  write,
  toggle,
  Modal,
  Card,
  CountryPicker,
  Detail,
  Filters,
  age,
} from "./common";
import World, { Flag } from "./World";
import Profile, { Auth, defaultPref } from "./Profile";
import Admin from "./Admin";
const clean = { categories: [], source: 0, language: "", from: "", to: "" };
const words = {
  en: [
    "Discover",
    "Profile",
    "Sign in",
    "Live coverage",
    "Global news feed",
    "All countries",
    "Random",
    "Latest",
    "Trending",
    "Filters",
    "Refresh",
    "Load more",
    "countries",
    "sources",
    "Published in",
    "Stories about",
  ],
  fr: [
    "Découvrir",
    "Profil",
    "Connexion",
    "En direct",
    "Actualités mondiales",
    "Tous les pays",
    "Aléatoire",
    "Récentes",
    "Tendances",
    "Filtres",
    "Actualiser",
    "Voir plus",
    "pays",
    "sources",
    "Publié en",
    "À propos de",
  ],
  es: [
    "Descubrir",
    "Perfil",
    "Acceder",
    "En vivo",
    "Noticias globales",
    "Todos los países",
    "Aleatorio",
    "Recientes",
    "Tendencias",
    "Filtros",
    "Actualizar",
    "Ver más",
    "países",
    "fuentes",
    "Publicado en",
    "Sobre",
  ],
};
function App() {
  const [path, route] = useState(location.pathname),
    [data, load] = useState(null),
    [user, login] = useState(null),
    [pref, prefs] = useState({ ...defaultPref, ...read("preferences", {}) }),
    [fatal, fail] = useState("");
  const [saved, book] = useState(read("saved", [])),
    [history, visited] = useState(read("history", [])),
    [modal, show] = useState(""),
    [toast, say] = useState(""),
    [focus, setFocus] = useState(null);
  const [countries, select] = useState(pref.countries),
    [about, scope] = useState(false),
    [filters, filter] = useState(clean),
    [mode, switchMode] = useState("random"),
    [query, search] = useState(""),
    [view, layout] = useState(read("view", "grid")),
    [rows, feed] = useState([]),
    [busy, spin] = useState(true),
    [error, err] = useState(""),
    [more, hasMore] = useState(true),
    [rev, refresh] = useState(0),
    [copied, copy] = useState(false);
  const cycle = useRef(0),
    timer = useRef(),
    seen = useRef(read("seen", []));
  document.documentElement.lang = pref.ui;
  const t = words[pref.ui];
  const [osDark, setDark] = useState(
    matchMedia("(prefers-color-scheme:dark)").matches,
  );
  useEffect(() => {
    const mq = matchMedia("(prefers-color-scheme:dark)");
    const sync = () => setDark(mq.matches);
    mq.addEventListener("change", sync);
    return () => mq.removeEventListener("change", sync);
  }, []);
  const dark = pref.theme === "dark" || (pref.theme === "system" && osDark);
  function navigate(to) {
    window.history.pushState({}, "", to);
    route(to);
    window.scrollTo(0, 0);
    show("");
  }
  function notify(text) {
    say(text);
    clearTimeout(timer.current);
    timer.current = setTimeout(() => say(""), 3200);
  }
  function account(u) {
    login(u);
    let opts = {
      ...defaultPref,
      ...(u ? u.settings : read("preferences", {})),
    };
    prefs(opts);
    select(opts.countries);
    scope(false);
    book(u ? u.saved : read("saved", []));
    visited(u ? u.history : read("history", []));
    seen.current = u ? [] : read("seen", []);
  }
  useEffect(() => {
    const back = () => route(location.pathname);
    window.addEventListener("popstate", back);
    Promise.all([api("coverage"), api("me")])
      .then(([d, u]) => {
        account(u);
        load(d);
      })
      .catch((e) => fail(e.message));
    let id = setInterval(
      () =>
        api("coverage")
          .then(load)
          .catch(() => {}),
      180000,
    );
    return () => {
      clearInterval(id);
      window.removeEventListener("popstate", back);
    };
  }, []);
  useEffect(() => {
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    document.documentElement.lang = pref.ui;
  }, [dark, pref.ui]);
  async function update(changes) {
    const next = { ...pref, ...changes };
    try {
      if (user) await api("settings", next, "PUT");
      else write("preferences", next);
      prefs(next);
      if (changes.countries) {
        select(changes.countries);
        scope(false);
      }
      if (!next.remember) {
        visited([]);
        seen.current = [];
        if (!user) {
          write("seen", []);
          write("history", []);
        }
      }
    } catch (e) {
      notify(e.message);
    }
  }
  async function record(action, ids = []) {
    if (user) await api("activity", { action, ids });
  }
  async function save(r) {
    const add = !saved.some((x) => x.id === r.id);
    const next = add ? [r, ...saved] : saved.filter((x) => x.id !== r.id);
    try {
      if (user) await record(add ? "save" : "unsave", [r.id]);
      else write("saved", next);
      book(next);
      notify(add ? "Article saved to your profile" : "Bookmark removed");
    } catch (e) {
      notify(e.message);
    }
  }
  function open(r) {
    if (!pref.remember) return;
    const next = [r, ...history.filter((x) => x.id !== r.id)].slice(0, 250);
    visited(next);
    if (user) record("opened", [r.id]).catch((e) => notify(e.message));
    else write("history", next);
  }
  function detail(r) {
    setFocus(r);
    show("detail");
    open(r);
  }
  function share(r) {
    copy(false);
    setFocus(r);
    show("share");
  }
  async function get(append = false) {
    const id = ++cycle.current;
    spin(true);
    err("");
    if (!append) {
      feed([]);
      hasMore(true);
    }
    const last = append && rows.at(-1);
    try {
      const result = await api("discover", {
        ...filters,
        countries,
        about,
        query,
        mode,
        ui: pref.ui,
        preferred: pref.categories,
        seen: seen.current,
        exclude:
          append && mode !== "latest" ? rows.map((r) => r.id).slice(-4999) : [],
        before: last?.published || 0,
        last_id: last?.id || 0,
        start: filters.from ? Date.parse(filters.from + "T00:00:00") / 1000 : 0,
        end: filters.to ? Date.parse(filters.to + "T23:59:59") / 1000 + 1 : 0,
      });
      if (cycle.current !== id) return;
      feed(append ? [...rows, ...result] : result);
      hasMore(result.length === 12);
      if (pref.remember) {
        const ids = result.map((r) => r.id);
        seen.current = [...new Set([...ids, ...seen.current])].slice(0, 500);
        if (user) record("seen", ids).catch(() => {});
        else write("seen", seen.current);
      }
    } catch (e) {
      if (id === cycle.current) err(e.message);
    } finally {
      if (id === cycle.current) spin(false);
    }
  }
  useEffect(() => {
    if (data && path === "/") get();
  }, [
    !!data,
    mode,
    about,
    countries,
    filters,
    query,
    rev,
    user?.id,
    pref.categories,
    pref.ui,
    path,
  ]);
  const close = () => show("");
  const ctx = {
    data,
    seen,
    user,
    login,
    pref,
    update,
    saved,
    history,
    visited,
    record,
    save,
    share,
    detail,
    open,
    report: (r) => {
      setFocus(r);
      show("report");
    },
    notify,
    show,
    close,
    navigate,
    account,
  };
  const reset = () => {
    filter(clean);
    select([]);
    scope(false);
    search("");
  };
  if (!data)
    return (
      <div className="starting">
        {fatal ? (
          <>
            <p>{fatal}</p>
            <button onClick={() => location.reload()}>Retry</button>
          </>
        ) : (
          <LoaderCircle className="spin" />
        )}
      </div>
    );
  const active = data.sources.filter((x) => x.active),
    count = new Set(active.map((x) => x.country)).size;
  const filterCount =
    filters.categories.length +
    !!filters.language +
    !!filters.source +
    !!(filters.from || filters.to);
  const display =
    countries.length === 1
      ? data.countries[countries[0]].name
      : countries.length
        ? countries.length + " " + t[12]
        : t[5];
  return (
    <>
      <header>
        <div className="container nav">
          <a
            href="/"
            className="brand"
            onClick={(e) => {
              e.preventDefault();
              navigate("/");
              reset();
            }}
          >
            <img src="/notibond.png" alt="" />
            <span>
              Noti<b>bond</b>
            </span>
          </a>
          <nav>
            {[
              ["/", Compass, t[0]],
              ["/profile", UserRound, t[1]],
            ].map(([url, Icon, title]) => (
              <a
                key={url}
                className={path === url ? "active" : ""}
                href={url}
                onClick={(e) => {
                  e.preventDefault();
                  navigate(url);
                }}
              >
                <Icon />
                {title}
              </a>
            ))}
          </nav>
          <div className="actions">
            <button
              className="icon"
              title={trLabel("Search news")}
              aria-label={trLabel("Search news")}
              onClick={() => show("search")}
            >
              <Search />
            </button>
            <button
              title="Switch theme"
              aria-label="Switch theme"
              className="icon theme"
              onClick={() => update({ theme: dark ? "light" : "dark" })}
            >
              {dark ? <Sun /> : <Moon />}
            </button>
            <span className="divider" />
            {user ? (
              <button className="avatar" onClick={() => navigate("/profile")}>
                {user.avatar ? (
                  <img src={user.avatar} />
                ) : (
                  user.name[0].toUpperCase()
                )}
              </button>
            ) : (
              <button className="primary signin" onClick={() => show("auth")}>
                {t[2]}
                <LogIn />
              </button>
            )}
          </div>
        </div>
      </header>
      <main className="container">
        {path === "/admin" ? (
          <Admin ctx={ctx} />
        ) : path === "/profile" ? (
          <Profile ctx={ctx} />
        ) : (
          <>
            <section className="hero">
              <World
                info={data.countries}
                countries={countries}
                select={(code) => {
                  select(toggle(countries, code));
                  scope(false);
                }}
              />
              <div className="lead">
                <button
                  className="live"
                  title="View source coverage"
                  onClick={() => show("coverage")}
                >
                  <i />
                  {active.length ? t[3] : "Coverage"}
                </button>
                <h1>{t[4]}</h1>
                <button className="numbers" onClick={() => show("coverage")}>
                  {count} {t[12]} <i /> {active.length} {t[13]} <ChevronRight />
                </button>
                <button className="selector" onClick={() => show("countries")}>
                  {countries.length === 1 ? (
                    <Flag code={countries[0]} />
                  ) : (
                    <Globe2 />
                  )}
                  <span>
                    {about ? t[15] + " · " : ""}
                    {display}
                  </span>
                  <ChevronDown />
                </button>
              </div>
            </section>
            <div className="toolbar">
              <div className="switch tabs">
                {[
                  ["random", Shuffle],
                  ["latest", Clock3],
                  ["trending", Flame],
                ].map(([key, Icon], i) => (
                  <button
                    key={key}
                    aria-pressed={mode === key}
                    onClick={() => switchMode(key)}
                    className={mode === key ? "on" : ""}
                  >
                    <Icon />
                    {t[i + 6]}
                  </button>
                ))}
              </div>
              <div className="tools">
                <button
                  title={t[10]}
                  className="icon outlined refresh"
                  aria-label="Refresh feed"
                  onClick={() => refresh(rev + 1)}
                >
                  <RefreshCw className={busy ? "spin" : ""} />
                </button>
                <button
                  className={"outlined filter " + (filterCount ? "on" : "")}
                  onClick={() => show("filters")}
                >
                  <SlidersHorizontal />
                  {t[9]}
                  {filterCount ? " · " + filterCount : ""}
                </button>
                <div className="switch views">
                  {[
                    ["grid", LayoutGrid],
                    ["list", List],
                  ].map(([key, Icon]) => (
                    <button
                      key={key}
                      className={view === key ? "on" : ""}
                      aria-label={key + " view"}
                      onClick={() => {
                        layout(key);
                        write("view", key);
                      }}
                    >
                      <Icon />
                    </button>
                  ))}
                </div>
              </div>
            </div>
            {(query || countries.length > 0 || about || filterCount > 0) && (
              <div className="chips activeFilters">
                {query && (
                  <button onClick={() => search("")}>
                    {query}
                    <X />
                  </button>
                )}
                {countries.slice(0, 6).map((k) => (
                  <button key={k} onClick={() => select(toggle(countries, k))}>
                    <Flag code={k} />
                    {data.countries[k].name}
                    <X />
                  </button>
                ))}
                {countries.length > 6 && (
                  <button onClick={() => show("countries")}>
                    +{countries.length - 6}
                  </button>
                )}
                {filters.categories.map((k) => (
                  <button
                    key={k}
                    onClick={() =>
                      filter({
                        ...filters,
                        categories: toggle(filters.categories, k),
                      })
                    }
                  >
                    {k}
                    <X />
                  </button>
                ))}
                {filters.language && (
                  <button onClick={() => filter({ ...filters, language: "" })}>
                    {data.languages[filters.language]}
                    <X />
                  </button>
                )}
                {!!filters.source && (
                  <button onClick={() => filter({ ...filters, source: 0 })}>
                    {data.sources.find((x) => x.id === filters.source)?.name}
                    <X />
                  </button>
                )}
                {(filters.from || filters.to) && (
                  <button onClick={() => show("filters")}>
                    {filters.from || "Any"} – {filters.to || "Today"}
                  </button>
                )}
                <button className="link" onClick={reset}>
                  {trLabel("Clear all")}
                </button>
              </div>
            )}
            <section className={"feed " + view} aria-busy={busy}>
              {rows.map((r) => (
                <Card key={r.id} r={r} ctx={ctx} />
              ))}
              {busy &&
                Array.from({ length: 3 }, (_, i) => (
                  <div className="skeleton" key={"s" + i} />
                ))}
            </section>
            {!busy &&
              (error ? (
                <div className="empty">
                  {error}
                  <button
                    className="primary"
                    onClick={() => get(!!rows.length)}
                  >
                    Retry
                  </button>
                </div>
              ) : !rows.length ? (
                <div className="empty">
                  <Globe2 />
                  <h2>No matching stories yet</h2>
                  <p>Try other filters or check current publisher coverage.</p>
                  <div className="row">
                    <button className="primary" onClick={reset}>
                      Clear filters
                    </button>
                    <button onClick={() => show("coverage")}>
                      View coverage
                    </button>
                  </div>
                </div>
              ) : (
                more && (
                  <button className="outlined more" onClick={() => get(true)}>
                    {t[11]}
                    <ChevronDown />
                  </button>
                )
              ))}
          </>
        )}
      </main>
      <footer className="container">
        <span>Notibond · Connecting the world through information</span>
        {data.bundle && (
          <a className="link" href="/project.zip" download>
            Download source code
          </a>
        )}
        <button onClick={() => show("coverage")}>
          {trLabel("Source coverage")}
        </button>
      </footer>
      {modal === "countries" && (
        <CountryPicker
          data={data.countries}
          initial={countries}
          apply={(v, a) => {
            select(v);
            scope(a);
          }}
          about={about}
          close={close}
        />
      )}
      {modal === "filters" && (
        <Filters
          data={data}
          current={filters}
          apply={(v) => filter(v || clean)}
          close={close}
        />
      )}
      {modal === "detail" && (
        <Detail key={focus.id} r={focus} ctx={ctx} close={close} />
      )}
      {modal === "auth" && <Auth ctx={ctx} />}
      {modal === "search" && (
        <Modal title={trLabel("Search news")} close={close}>
          <form
            className="form"
            onSubmit={(e) => {
              e.preventDefault();
              search(e.target.elements.q.value.trim());
              navigate("/");
            }}
          >
            <label className="search">
              <Search />
              <input
                name="q"
                defaultValue={query}
                maxLength="120"
                placeholder="Search headlines, topics or publishers"
                autoFocus
              />
            </label>
            <button className="primary">
              {trLabel("Search")}
              <ArrowRight />
            </button>
          </form>
        </Modal>
      )}
      {modal === "share" && (
        <Modal title={trLabel("Share article")} close={close}>
          <p>{focus.title}</p>
          <input
            value={focus.url}
            readOnly
            onFocus={(e) => e.target.select()}
          />
          <div className="row bottom">
            <button
              className="primary"
              onClick={async () => {
                try {
                  await navigator.clipboard.writeText(focus.url);
                  copy(true);
                } catch {
                  notify("Select the link above to copy it.");
                }
              }}
            >
              {copied ? <Check /> : <Copy />}
              {copied ? "Copied" : "Copy link"}
            </button>
            {navigator.share && (
              <button
                onClick={() =>
                  navigator
                    .share({ url: focus.url, title: focus.title })
                    .catch(() => {})
                }
              >
                <Share2 />
                Share
              </button>
            )}
            <a
              href={
                "mailto:?subject=" +
                encodeURIComponent(focus.title) +
                "&body=" +
                encodeURIComponent(focus.url)
              }
            >
              Email
            </a>
          </div>
        </Modal>
      )}
      {modal === "report" && (
        <Modal title="Report article" close={close}>
          <form
            className="form"
            onSubmit={async (e) => {
              e.preventDefault();
              try {
                await api("report/" + focus.id, {
                  reason: e.target.elements.reason.value,
                });
                close();
                notify("Report received");
              } catch (e) {
                notify(e.message);
              }
            }}
          >
            <label>
              Reason for reporting
              <textarea required minLength={3} maxLength={500} name="reason" />
            </label>
            <button className="primary">Submit report</button>
          </form>
        </Modal>
      )}
      {modal === "coverage" && (
        <Modal title={trLabel("Source coverage")} close={close} wide>
          <p>
            {active.length} active sources across {count} countries. Active
            sources have recent articles and a successful check in the last 48
            hours. Availability varies by publisher.
          </p>
          <div className="coverage">
            {data.sources
              .filter((r) => r.total)
              .sort((a, b) =>
                data.countries[a.country].name.localeCompare(
                  data.countries[b.country].name,
                ),
              )
              .map((r) => (
                <button
                  key={r.id}
                  onClick={() => {
                    reset();
                    filter({ ...clean, source: r.id });
                    navigate("/");
                  }}
                >
                  <Flag code={r.country} />
                  <div>
                    {r.name}
                    <small>
                      {data.countries[r.country].name} · {r.kind} ·{" "}
                      {data.languages[r.language]}
                    </small>
                  </div>
                  <small>
                    {r.total} articles
                    <br />
                    {r.active ? age(r.latest) : "Inactive"}
                  </small>
                </button>
              ))}
          </div>
        </Modal>
      )}
      {toast && (
        <div role="status" className="toast">
          {toast}
        </div>
      )}
    </>
  );
}
createRoot(document.getElementById("root")).render(<App />);
